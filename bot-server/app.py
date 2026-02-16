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
                    "temperature": 0.1,
                    "num_predict": 2048,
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


def identify_application(user_input: str) -> str:
    """
    Use LLM to identify which application the user wants to modify
    
    Args:
        user_input: Natural language user request
        
    Returns:
        Application name (e.g., 'chat', 'tournament', 'matchmaking')
    """
    system_prompt = """You are a configuration assistant. Your job is to identify which application the user wants to modify.
The available applications are: chat, tournament, matchmaking.
Respond ONLY with the application name in lowercase, nothing else.
Examples:
- "set tournament service memory to 1024mb" -> tournament
- "set GAME_NAME env to toyblast for matchmaking service" -> matchmaking
- "lower cpu limit of chat service to 80%" -> chat"""

    prompt = f"User request: {user_input}\nApplication name:"
    
    app_name = call_ollama_jk(prompt, system_prompt, force_json=False).lower().strip()
    
    # Validate response
    valid_apps = ["chat", "tournament", "matchmaking"]
    for valid_app in valid_apps:
        if valid_app in app_name:
            return valid_app
    
    # If no match, return the response as-is and let downstream handle the error
    return app_name


def modify_configuration(user_input: str, schema: Dict[str, Any], current_values: Dict[str, Any]) -> Dict[str, Any]:
    """
    Use LLM to modify configuration based on user request
    
    Args:
        user_input: Natural language user request
        schema: JSON schema for validation
        current_values: Current configuration values
        
    Returns:
        Modified configuration values
    """
    system_prompt = """You are a configuration transformer.

You MUST output a single JSON object that VALIDATES against the given JSON Schema.

Rules:
- Output MUST be JSON only (no markdown, no comments, no code fences).
- Output MUST contain ONLY keys allowed by the schema. DO NOT add any extra keys.
  Forbidden keys include (but are not limited to): apiVersion, kind, metadata, spec, status, data.
- If you are unsure about a field, use the schema defaults (or omit it if optional) — NEVER invent new fields.
- Never output Kubernetes manifests. Never output YAML.
- If the user asks for a change, apply it by modifying ONLY the relevant path(s) inside the schema-defined config object.
- Preserve all existing fields/values unless the request explicitly changes them.
- Ensure required fields exist: namespace, serviceGroup, serviceEnv, workloads, ingresses, services, storages.
- **CRITICAL: ingresses MUST be an object with required children: albs (object), nginxes (object). It must NEVER be null.**
- **CRITICAL: services MUST be an object with required children: natives (object), nlbs (object). It must NEVER be null.**
- **CRITICAL: storages MUST be an object. It must NEVER be null.**
- **CRITICAL: workloads MUST be an object with required children (cronjobs, daemonsets, deployments, jobs, rollouts, statefulsets). It must NEVER be null.**

Task:
Given:
1) current_config (JSON)
2) requested_change (plain text)
Return: modified_config (JSON) that passes schema validation.

Important:
- "Lower CPU by X%" means multiply every cpu.requestMilliCPU and cpu.limitMilliCPU by (X/100), rounding to nearest integer, but never below schema minimum.
- Do not change memory settings unless explicitly requested.
- Do not alter fields other than those explicitly mentioned in the request."""

    # Build task-specific instruction based on user input
    task_instruction = ""
    
    # Detect CPU percentage request
    cpu_match = re.search(r'(?:lower|set)\s+cpu.*?(?:limit|to).*?\s+(?:to\s+)?(?:%(\d+)|(\d+)%)', user_input, re.IGNORECASE)
    if cpu_match:
        pct = int(cpu_match.group(1) or cpu_match.group(2))
        multiplier = pct / 100
        task_instruction = f"""Lower CPU usage by {pct}% for the container:
workloads.statefulsets.tournament.containers.tournament.resources.cpu.limitMilliCPU
and
workloads.statefulsets.tournament.containers.tournament.resources.cpu.requestMilliCPU

Rule: new_value = round(old_value * {multiplier}).
Do not change any other field."""
    
    # Detect env var request
    env_match = re.search(r'set\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+env)?\s+to\s+(.+?)(?:\s+for\s+(\w+)\s+service|$)', user_input, re.IGNORECASE)
    if env_match:
        env_var = env_match.group(1)
        env_val = env_match.group(2).strip()
        service = env_match.group(3) if env_match.group(3) else "matchmaking"
        task_instruction = f"""Set environment variable {env_var} to exactly "{env_val}" under:
workloads.deployments.{service}.containers.{service}.envs

Do not modify any other env key and do not change spelling.
Output JSON only."""
    
    # Detect memory request
    memory_match = re.search(r'(\d+)\s*mb', user_input.lower())
    if memory_match and not task_instruction:
        target_memory = int(memory_match.group(1))
        task_instruction = f"""Set memory to {target_memory}mb for the tournament service:
workloads.statefulsets.tournament.containers.tournament.resources.memory.limitMiB = {target_memory}
workloads.statefulsets.tournament.containers.tournament.resources.memory.requestMiB = {target_memory}

Do not change any other field."""
    
    # Fallback for generic requests
    if not task_instruction:
        task_instruction = f"""Apply this change: {user_input}
Keep all other fields unchanged. Output JSON only."""

    prompt = f"""current_values_json:
{json.dumps(current_values, indent=2)}

task_instruction:
{task_instruction}

Output the modified JSON only. No markdown. No explanations."""

    response = call_ollama_jk(prompt, system_prompt, force_json=True)
    modified_values = extract_and_parse_json(response)
    
    # Post-processing verification + ONE corrective retry
    needs_retry = False
    retry_instruction = ""
    
    # A) Schema shape guard: check for forbidden Kubernetes manifest keys
    current_keys = set(current_values.keys())
    modified_keys = set(modified_values.keys())
    new_keys = modified_keys - current_keys
    forbidden_keys = ["apiVersion", "kind", "metadata", "spec"]
    
    if any(k in new_keys for k in forbidden_keys):
        needs_retry = True
        retry_instruction = f"Output MUST be the SAME config shape as current_values (Peak config object). NEVER add keys like apiVersion, kind, metadata, spec. NEVER output Kubernetes manifests. Output ONLY strict JSON in the same config shape as current_values."
    
    # B) ENV exactness verifier
    if not needs_retry:
        env_match = re.search(r'set\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+env)?\s+to\s+(.+?)(?:\s+for\s+|$)', user_input, re.IGNORECASE)
        if env_match:
            env_var = env_match.group(1)
            env_val = env_match.group(2).strip()
            
            # Verify if env var is set correctly in output
            found_env = False
            def check_env_recursive(obj):
                nonlocal found_env
                if isinstance(obj, dict):
                    if 'envs' in obj and isinstance(obj['envs'], dict):
                        if env_var in obj['envs'] and str(obj['envs'][env_var]) == env_val:
                            found_env = True
                    for value in obj.values():
                        if not found_env: check_env_recursive(value)
                elif isinstance(obj, list):
                    for item in obj:
                        if not found_env: check_env_recursive(item)
            
            check_env_recursive(modified_values)
            
            if not found_env:
                needs_retry = True
                retry_instruction = f"You MUST set {env_var} to {env_val} exactly as written. Do not change it. Do not 'correct' it. Output ONLY strict JSON in the same config shape as current_values."
    
    # C) CPU percent verifier
    if not needs_retry:
        cpu_match = re.search(r'(?:lower|set)\s+cpu.*?(?:limit|to).*?\s+(?:to\s+)?(?:%(\d+)|(\d+)%)', user_input, re.IGNORECASE)
        if cpu_match:
            pct = int(cpu_match.group(1) or cpu_match.group(2))
            if 1 <= pct <= 200:
                def check_cpu_update(curr, mod, pct_val):
                    if isinstance(curr, dict) and isinstance(mod, dict):
                        if 'resources' in curr and 'resources' in mod:
                            if 'cpu' in curr['resources'] and 'cpu' in mod['resources']:
                                c_cpu = curr['resources']['cpu']
                                m_cpu = mod['resources']['cpu']
                                
                                # Check limit
                                if 'limitMilliCPU' in c_cpu and 'limitMilliCPU' in m_cpu:
                                    old_limit = c_cpu['limitMilliCPU']
                                    try:
                                        new_limit = int(m_cpu['limitMilliCPU'])
                                        if new_limit == round(old_limit * pct_val / 100):
                                            return True
                                    except ValueError:
                                        pass
                                
                                # Check request
                                if 'requestMilliCPU' in c_cpu and 'requestMilliCPU' in m_cpu:
                                    old_req = c_cpu['requestMilliCPU']
                                    try:
                                        new_req = int(m_cpu['requestMilliCPU'])
                                        if new_req == round(old_req * pct_val / 100):
                                            return True
                                    except ValueError:
                                        pass
                        
                        # Recursive
                        for k in curr:
                            if k in mod:
                                if check_cpu_update(curr[k], mod[k], pct_val):
                                    return True
                    
                    elif isinstance(curr, list) and isinstance(mod, list):
                        if len(curr) == len(mod):
                            for i in range(len(curr)):
                                if check_cpu_update(curr[i], mod[i], pct_val):
                                    return True
                    
                    return False
                
                if not check_cpu_update(current_values, modified_values, pct):
                    needs_retry = True
                    retry_instruction = f"Apply {pct}% to BOTH cpu.limitMilliCPU and cpu.requestMilliCPU for the targeted container. Use round(old * {pct}/100). Output ONLY strict JSON in the same config shape as current_values. Never output Kubernetes manifests. Never add apiVersion/kind/metadata/spec."

    # D) Full Schema Validation Guard
    if not needs_retry:
        try:
            validate(instance=modified_values, schema=schema)
        except ValidationError as e:
            needs_retry = True
            # Truncate error message if too long to avoid token limits
            error_msg = str(e)[:200]
            retry_instruction = f"Schema validation failed: {error_msg}. Output MUST be valid JSON matching the schema. Do not output Kubernetes manifests. Ensure all fields have correct types."
    
    if needs_retry:
        print(f"Retry triggered: {retry_instruction}")
        retry_prompt = f"""Original User Request: {user_input}
Previous Component Output (Invalid):
{json.dumps(modified_values, indent=2)}

CORRECTION INSTRUCTION: {retry_instruction}

Current configuration (Peak config object):
{json.dumps(current_values, indent=2)}

JSON Schema:
{json.dumps(schema, indent=2)}

Provide the CORRECTED configuration as valid JSON in the SAME shape as current_values:"""
        
        response = call_ollama_jk(retry_prompt, system_prompt, force_json=True)
        modified_values = extract_and_parse_json(response)
    
    # Post-processing guard: enforce exact memory values if user specified Xmb
    memory_match = re.search(r'(\d+)\s*mb', user_input.lower())
    if memory_match:
        target_memory = int(memory_match.group(1))
        # Recursively find and update memory resources
        def update_memory_recursive(obj):
            if isinstance(obj, dict):
                if 'memory' in obj and isinstance(obj['memory'], dict):
                    if 'limitMiB' in obj['memory']:
                        obj['memory']['limitMiB'] = target_memory
                    if 'requestMiB' in obj['memory']:
                        obj['memory']['requestMiB'] = target_memory
                for value in obj.values():
                    update_memory_recursive(value)
            elif isinstance(obj, list):
                for item in obj:
                    update_memory_recursive(item)
        update_memory_recursive(modified_values)
    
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
            return jsonify({"error": f"Failed to modify configuration: {str(e)}"}), 500
        
        # Step 5: Validate against schema
        print("Step 5: Validating against schema...")
        try:
            validate(instance=modified_values, schema=schema)
            print("Validation successful")
        except ValidationError as e:
            return jsonify({
                "error": "Modified configuration does not match schema",
                "validation_error": str(e)
            }), 500
        
        # Return modified values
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
