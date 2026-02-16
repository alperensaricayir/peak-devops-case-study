import requests
import json
import time

URL = "http://localhost:5003"

def test_endpoint(name, method, endpoint, payload=None):
    print(f"\n--- Testing {name} ---")
    try:
        start_time = time.time()
        if method == "GET":
            response = requests.get(f"{URL}{endpoint}", timeout=10)
        else:
            # Increased timeout for LLM inference (10 minutes)
            response = requests.post(f"{URL}{endpoint}", json=payload, timeout=600)
        
        duration = time.time() - start_time
        print(f"Status: {response.status_code}")
        print(f"Time: {duration:.2f}s")
        
        try:
            print("Response:", json.dumps(response.json(), indent=2))
        except:
            print("Response:", response.text)
            
    except Exception as e:
        print(f"Error: {str(e)}")

if __name__ == "__main__":
    print("Starting tests...")
    
    # 1. Health check
    test_endpoint("Health Check", "GET", "/health")
    
    # 2. Set Memory
    test_endpoint("Set Memory", "POST", "/message", {
        "input": "set tournament service memory to 1024mb"
    })
    
    # 3. Lower CPU
    test_endpoint("Lower CPU", "POST", "/message", {
        "input": "lower cpu limit of chat service to 80%"
    })

    # 4. Set Env Var
    test_endpoint("Set Env Var", "POST", "/message", {
        "input": "set GAME_NAME env to toyblast for matchmaking service"
    })
