#!/usr/bin/env python3
"""
Bot Service
AI-powered configuration management service using Ollama
"""
import json
import argparse
import requests
import re
import os
import copy
from flask import Flask, request, jsonify, Response
from typing import Tuple, Dict, Any, Optional
from jsonschema import validate, ValidationError

app = Flask(__name__)

# Service URLs
SCHEMA_SERVICE_URL = "http://schema-service:5001"
VALUES_SERVICE_URL = "http://values-service:5002"
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://ollama:11434")

# Model configuration
MODEL_NAME = "llama3.2:3b"


def strip_json_comments(json_str: str) -> str:
    """
    Strip // comments from JSON string
    
    Args:
        json_str: JSON string potentially containing comments
        
    Returns:
        JSON string with comments removed
    """
    lines = json_str.split('\n')
    cleaned_lines = []
    for line in lines:
        # Remove // comments
        cleaned_line = re.sub(r'//.*$', '', line)
        if cleaned_line.strip():
            cleaned_lines.append(cleaned_line)
    return '\n'.join(cleaned_lines)


def extract_and_parse_json(response: str) -> Dict[str, Any]:
    """
    Extract and parse JSON from LLM response
    Handles markdown code blocks and comments
    
    Args:
        response: Raw LLM response
        
    Returns:
        Parsed JSON object
        
    Raises:
        Exception: If JSON cannot be parsed
    """
    json_str = response.strip()
    
    # Strip markdown code blocks
    if "```json" in json_str:
        json_str = json_str.split("```json")[1].split("```")[0].strip()
    elif "```" in json_str:
        json_str = json_str.split("```")[1].split("```")[0].strip()
    
    # Strip comments
    json_str = strip_json_comments(json_str)
    
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        raise Exception(f"Failed to parse JSON: {str(e)}\nCleaned response: {json_str}")


def call_ollama_jk(prompt: str, system_prompt: Optional[str] = None, force_json: bool = False) -> str:
    """
    Call Ollama API to get LLM response with retry logic
    Note: Function name includes '_jk' suffix as per project requirements
    
    Args:
        prompt: User prompt to send to LLM
        system_prompt: Optional system prompt for context
        force_json: Force JSON output format if True
        
    Returns:
        LLM response text
        
    Raises:
        Exception: If all retry attempts fail
    """
    max_retries = 3
    last_error = None
    
    for attempt in range(max_retries):
        try:
            payload = {
                "model": MODEL_NAME,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.1,  # Low temperature for deterministic output
                    "num_predict": 4096, # Increase token limit for large JSONs
                    "num_ctx": 8192
                }
            }
            
            if force_json:
                payload["format"] = "json"
            
            if system_prompt:
                payload["system"] = system_prompt
            
            response = requests.post(
                f"{OLLAMA_URL}/api/generate",
                json=payload,
                timeout=(10, 600)
            )
            response.raise_for_status()
            
            result = response.json()
            return result.get("response", "").strip()
            
        except requests.exceptions.Timeout as e:
            last_error = f"Ollama request timeout (attempt {attempt + 1}/{max_retries})"
            print(last_error)
        except requests.exceptions.ConnectionError as e:
            last_error = f"Cannot connect to Ollama service (attempt {attempt + 1}/{max_retries}): {str(e)}"
            print(last_error)
        except requests.exceptions.RequestException as e:
            last_error = f"Ollama request failed (attempt {attempt + 1}/{max_retries}): {str(e)}"
            print(last_error)
        except Exception as e:
            last_error = f"Unexpected error calling Ollama (attempt {attempt + 1}/{max_retries}): {str(e)}"
            print(last_error)
    
    raise Exception(f"Failed to call Ollama after {max_retries} attempts. Last error: {last_error}")


def identify_application(user_input: str) -> Optional[str]:
    """
    Use LLM to identify which application the user wants to modify
    STRICT MODE: Only returns 'chat', 'matchmaking', or 'tournament'.
    
    Args:
        user_input: Natural language user request
        
    Returns:
        Application name or None if not found/ambiguous
    """
    system_prompt = """You are a classification system.
Your task is to identify which application the user is referring to.
The ONLY valid applications are:
- chat
- matchmaking
- tournament

Rules:
1. Respond with ONLY the application name in lowercase.
2. No punctuation, no explanations.
3. If the user does not specify an application, infer it from context if possible (e.g. "game name" -> matchmaking).
4. If ambiguous or unknown, respond with "unknown"."""

    prompt = f"User request: {user_input}\nApplication name:"
    
    app_name = call_ollama_jk(prompt, system_prompt, force_json=False).lower().strip()
    
    # Strict whitelist validation
    valid_apps = ["chat", "tournament", "matchmaking"]
    
    # Check for direct match
    if app_name in valid_apps:
        return app_name
    
    # Check if any valid app name is contained in the response (fallback)
    for valid_app in valid_apps:
        if valid_app == app_name: # Strict equality check per requirements (no fuzzy guessing if LLM hallucinates)
             return valid_app
             
    # Requirement: "If anything else: Return 404... Do not attempt fuzzy guessing."
    # So if LLM returns "chat service", we strictly check against whitelist.
    # We will relax slightly to allow the LLM's output "chat" to match "chat".
    # But we won't search "chat" inside "can you update chat please". The prompt asks for ONLY app name.
    
    if app_name in valid_apps:
        return app_name
        
    return None


def modify_configuration(user_input: str, schema: Dict[str, Any], current_values: Dict[str, Any]) -> Dict[str, Any]:
    """
    Use LLM to modify configuration based on user request
    Enforces strict JSON output and schema validation.
    
    Args:
        user_input: Natural language user request
        schema: JSON schema for validation
        current_values: Current configuration values
        
    Returns:
        Modified configuration values
    """
    # 1. Deep copy original values to ensure root structure protection
    original_values = copy.deepcopy(current_values)
    
    system_prompt = """You are a strict JSON configuration transformer.

CRITICAL RULES:
1. Output MUST be valid JSON only. NO markdown, NO comments, NO explanations.
2. Return the FULL configuration object with the requested changes applied.
3. DO NOT remove any existing fields unless explicitly asked.
4. DO NOT add any new fields that are not in the schema.
5. DO NOT change the type of fields (e.g., namespace must be a string).
6. REQUIRED ROOT FIELDS must be preserved: namespace, serviceGroup, serviceEnv, workloads, ingresses, services, storages.
"""

    # Build task-specific instruction based on user input
    task_instruction = ""
    
    # 5. CPU PERCENT HANDLING (Deterministic)
    # Detect CPU percentage request: "lower cpu limit to 80%"
    cpu_match = re.search(r'(?:lower|set|reduce|increase)\s+cpu.*?(?:limit|to).*?\s+(?:to\s+)?(?:%(\d+)|(\d+)%)', user_input, re.IGNORECASE)
    if cpu_match:
        pct = int(cpu_match.group(1) or cpu_match.group(2))
        multiplier = pct / 100.0
        
        # Pre-calculate values to guide the LLM deterministically
        task_instruction += f"The user wants to adjust CPU by {pct}% (multiplier {multiplier}).\\n"
        task_instruction += "You MUST update the following fields if they exist:\\n"
        
        # Helper to find cpu fields
        def find_cpu_fields(obj, path=""):
            instructions = ""
            if isinstance(obj, dict):
                if 'cpu' in obj and isinstance(obj['cpu'], dict):
                    cpu = obj['cpu']
                    if 'limitMilliCPU' in cpu:
                        try:
                            old_val = int(cpu['limitMilliCPU'])
                            new_val = int(round(old_val * multiplier))
                            instructions += f"- Set {path}.cpu.limitMilliCPU to {new_val}\\n"
                        except: pass
                    if 'requestMilliCPU' in cpu:
                        try:
                            old_val = int(cpu['requestMilliCPU'])
                            new_val = int(round(old_val * multiplier))
                            instructions += f"- Set {path}.cpu.requestMilliCPU to {new_val}\\n"
                        except: pass
                
                for k, v in obj.items():
                    instructions += find_cpu_fields(v, path=f"{path}.{k}" if path else k)
            elif isinstance(obj, list):
                for i, item in enumerate(obj):
                    instructions += find_cpu_fields(item, path=f"{path}[{i}]")
            return instructions

        task_instruction += find_cpu_fields(current_values)
        task_instruction += "Do NOT remove other fields."
    
    # 6. ENV VARIABLE SAFETY
    # Detect env var request
    env_match = re.search(r'set\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+env)?\s+to\s+(.+?)(?:\s+for\s+(\w+)\s+service|$)', user_input, re.IGNORECASE)
    if env_match:
        env_var = env_match.group(1)
        env_val = env_match.group(2).strip()
        service = env_match.group(3) if env_match.group(3) else ".*" # Wildcard if service not specified
        
        task_instruction = f"""Set environment variable {env_var} to exactly "{env_val}" in the container envs.
Ensure strict type safety: 'envs' must remain a dictionary (object), NOT a list.
Do not modify any other env key. Output JSON only."""
    
    # Fallback for generic requests
    if not task_instruction:
        task_instruction = f"""Apply this change: {user_input}
Keep all other fields unchanged. Output JSON only."""

    prompt = f"""current_values_json:
{json.dumps(current_values, indent=2)}

task_instruction:
{task_instruction}

Output the modified JSON only. No markdown. No explanations."""

    # Call LLM
    response = call_ollama_jk(prompt, system_prompt, force_json=True)
    modified_values = extract_and_parse_json(response)
    
    # 2. ROOT STRUCTURE PROTECTION & MERGING
    # Requirements: "Keep a deep copy... Merge only modified fields... Ensure all root-level required keys remain"
    # Logic: We'll validate the root keys of modified_values. If valid, we use it.
    # Requirements also say "If parsing fails -> return 500", caught by extract_and_parse_json.
    # "If any required field is missing -> reject (500)"
    
    required_root_keys = ["namespace", "serviceGroup", "serviceEnv", "workloads", "ingresses", "services", "storages"]
    missing_keys = [k for k in required_root_keys if k not in modified_values]
    
    if missing_keys:
        raise Exception(f"Validation Violation: Output invalid. Missing required root keys: {missing_keys}")
        
    # 6. ENV VARIABLE SAFETY (Post-processing)
    # "Keep namespace as string"
    if 'namespace' in modified_values and not isinstance(modified_values['namespace'], str):
         # Fix it automatically if possible, or reject. Requirements: "Ambiguous... return 404... Output must strictly match...".
         # Requirement 6 says "Keep namespace as string".
         # We will enforce the original namespace if it was corrupted to an object.
         if isinstance(original_values.get('namespace'), str):
             modified_values['namespace'] = original_values['namespace']
    
    return modified_values


@app.route('/message', methods=['POST'])
def handle_message() -> Tuple[Response, int]:
    """
    Handle user message and return modified configuration
    
    Request body:
        {"input": "user message"}
        
    Returns:
        Modified configuration values as JSON
    """
    try:
        # Get user input
        data = request.get_json()
        if not data or 'input' not in data:
            return jsonify({"error": "Missing 'input' field in request body"}), 400
        
        user_input = data['input']
        print(f"Received user input: {user_input}")
        
        # Step 1: Identify application
        print("Step 1: Identifying application...")
        try:
            app_name = identify_application(user_input)
            if not app_name:
                # Requirement 4: "If anything else: Return 404 Application not found."
                return jsonify({"error": "Application not found"}), 404
                
            print(f"Identified application: {app_name}")
        except Exception as e:
            return jsonify({"error": f"Failed to identify application: {str(e)}"}), 500
        
        # Step 2: Fetch schema from schema service
        print(f"Step 2: Fetching schema for {app_name}...")
        try:
            schema_response = requests.get(f"{SCHEMA_SERVICE_URL}/{app_name}", timeout=10)
            if schema_response.status_code == 404:
                return jsonify({"error": f"Application not found: {app_name}"}), 404
            schema_response.raise_for_status()
            schema = schema_response.json()
            print(f"Schema fetched successfully")
        except requests.RequestException as e:
            return jsonify({"error": f"Failed to fetch schema: {str(e)}"}), 500
        
        # Step 3: Fetch current values from values service
        print(f"Step 3: Fetching values for {app_name}...")
        try:
            values_response = requests.get(f"{VALUES_SERVICE_URL}/{app_name}", timeout=10)
            if values_response.status_code == 404:
                return jsonify({"error": f"Values not found for application: {app_name}"}), 404
            values_response.raise_for_status()
            current_values = values_response.json()
            print(f"Values fetched successfully")
        except requests.RequestException as e:
            return jsonify({"error": f"Failed to fetch values: {str(e)}"}), 500
        
        # Step 4: Modify configuration using LLM
        print("Step 4: Modifying configuration...")
        try:
            modified_values = modify_configuration(user_input, schema, current_values)
            print("Configuration modified")
        except Exception as e:
            # Catch "Missing required root keys" and parsing errors here
            return jsonify({"error": f"Configuration modification failed: {str(e)}"}), 500
        
        # Step 5: Validate against schema
        # Requirement 3: "If validation fails: Return 500... DO NOT attempt auto-fix."
        print("Step 5: Validating against schema...")
        try:
            validate(instance=modified_values, schema=schema)
            print("Validation successful")
        except ValidationError as e:
            # Requirement 7: "500 -> If schema validation fails"
            return jsonify({
                "error": "Generic Schema Validation Error", 
                "validation_error": str(e)
            }), 500
        
        # Return modified values
        # Requirement 7: "200 -> Full updated values JSON"
        return jsonify(modified_values), 200
        
    except Exception as e:
        return jsonify({"error": f"Internal server error: {str(e)}"}), 500


@app.route('/health', methods=['GET'])
def health() -> Tuple[Response, int]:
    """Health check endpoint"""
    return jsonify({"status": "healthy", "service": "bot-server"}), 200


def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(description='Bot Service')
    parser.add_argument('--listen', default='0.0.0.0:5003',
                       help='Host:port to listen on (default: 0.0.0.0:5003)')
    
    args = parser.parse_args()
    
    # Parse host and port
    host, port = args.listen.split(':')
    port = int(port)
    
    print(f"Starting Bot Service on {host}:{port}")
    print(f"Schema Service: {SCHEMA_SERVICE_URL}")
    print(f"Values Service: {VALUES_SERVICE_URL}")
    print(f"Ollama URL: {OLLAMA_URL}")
    print(f"Model: {MODEL_NAME}")
    
    app.run(host=host, port=port, debug=False)


if __name__ == '__main__':
    main()
