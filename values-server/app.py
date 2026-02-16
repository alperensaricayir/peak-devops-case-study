#!/usr/bin/env python3
"""
Values Service
Serves current configuration values for applications
"""
import os
import json
import argparse
from flask import Flask, jsonify, Response
from typing import Tuple

app = Flask(__name__)

# Global variable for values directory
VALUES_DIR = "/data/values"


@app.route('/<app_name>', methods=['GET'])
def get_values(app_name: str) -> Tuple[Response, int]:
    """
    Get current values for a given application name
    
    Args:
        app_name: Name of the application
        
    Returns:
        JSON response with values or error
    """
    try:
        values_file = os.path.join(VALUES_DIR, f"{app_name}.value.json")
        
        if not os.path.exists(values_file):
            return jsonify({"error": f"Values not found for application: {app_name}"}), 404
        
        with open(values_file, 'r', encoding='utf-8') as f:
            values = json.load(f)
        
        return jsonify(values), 200
        
    except json.JSONDecodeError as e:
        return jsonify({"error": f"Invalid JSON in values file: {str(e)}"}), 500
    except Exception as e:
        return jsonify({"error": f"Internal server error: {str(e)}"}), 500


@app.route('/health', methods=['GET'])
def health() -> Tuple[Response, int]:
    """Health check endpoint"""
    return jsonify({"status": "healthy", "service": "values-server"}), 200


def main():
    """Main entry point"""
    global VALUES_DIR
    
    parser = argparse.ArgumentParser(description='Values Service')
    parser.add_argument('--values-dir', default='/data/values',
                       help='Directory containing values files (default: /data/values)')
    parser.add_argument('--listen', default='0.0.0.0:5002',
                       help='Host:port to listen on (default: 0.0.0.0:5002)')
    
    args = parser.parse_args()
    VALUES_DIR = args.values_dir
    
    # Parse host and port
    host, port = args.listen.split(':')
    port = int(port)
    
    print(f"Starting Values Service on {host}:{port}")
    print(f"Values directory: {VALUES_DIR}")
    
    app.run(host=host, port=port, debug=False)


if __name__ == '__main__':
    main()
