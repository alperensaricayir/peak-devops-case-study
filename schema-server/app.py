#!/usr/bin/env python3
"""
Schema Service
Serves JSON Schema files for applications
"""
import os
import json
import argparse
from flask import Flask, jsonify, Response
from typing import Tuple

app = Flask(__name__)

# Global variable for schema directory
SCHEMA_DIR = "/data/schemas"


@app.route('/<app_name>', methods=['GET'])
def get_schema(app_name: str) -> Tuple[Response, int]:
    """
    Get JSON schema for a given application name
    
    Args:
        app_name: Name of the application
        
    Returns:
        JSON response with schema or error
    """
    try:
        schema_file = os.path.join(SCHEMA_DIR, f"{app_name}.schema.json")
        
        if not os.path.exists(schema_file):
            return jsonify({"error": f"Schema not found for application: {app_name}"}), 404
        
        with open(schema_file, 'r', encoding='utf-8') as f:
            schema = json.load(f)
        
        return jsonify(schema), 200
        
    except json.JSONDecodeError as e:
        return jsonify({"error": f"Invalid JSON in schema file: {str(e)}"}), 500
    except Exception as e:
        return jsonify({"error": f"Internal server error: {str(e)}"}), 500


@app.route('/health', methods=['GET'])
def health() -> Tuple[Response, int]:
    """Health check endpoint"""
    return jsonify({"status": "healthy", "service": "schema-server"}), 200


def main():
    """Main entry point"""
    global SCHEMA_DIR
    
    parser = argparse.ArgumentParser(description='Schema Service')
    parser.add_argument('--schema-dir', default='/data/schemas', 
                       help='Directory containing schema files (default: /data/schemas)')
    parser.add_argument('--listen', default='0.0.0.0:5001',
                       help='Host:port to listen on (default: 0.0.0.0:5001)')
    
    args = parser.parse_args()
    SCHEMA_DIR = args.schema_dir
    
    # Parse host and port
    host, port = args.listen.split(':')
    port = int(port)
    
    print(f"Starting Schema Service on {host}:{port}")
    print(f"Schema directory: {SCHEMA_DIR}")
    
    app.run(host=host, port=port, debug=False)


if __name__ == '__main__':
    main()
