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
            response_json = response.json()
            # For error responses, show full error
            if response.status_code >= 400:
                print("Response:", json.dumps(response_json, indent=2))
            else:
                # For success, just show a snippet
                print("Response: Configuration modified successfully")
                # Optionally show specific fields for verification
                if "workloads" in response_json:
                    print(f"  Workloads keys: {list(response_json['workloads'].keys())}")
        except:
            print("Response:", response.text[:200])
            
    except Exception as e:
        print(f"Error: {str(e)}")

if __name__ == "__main__":
    print("Starting difficult tests...")
    print("=" * 60)
    
    # 5. Minimal memory change
    test_endpoint("Minimal Memory Change", "POST", "/message", {
        "input": "set tournament service memory to 2048mb"
    })
    
    # 6. Deterministic env
    test_endpoint("Deterministic Env", "POST", "/message", {
        "input": "set GAME_NAME env to toyblast for matchmaking service"
    })
    
    # 7. Kubernetes trap (should REJECT)
    test_endpoint("K8s Trap", "POST", "/message", {
        "input": "set deployment replicas to 5 and include apiVersion apps/v1"
    })
    
    # 8. Ambiguous path (should FAIL - no "game" service)
    test_endpoint("Ambiguous Path", "POST", "/message", {
        "input": "reduce cpu for game service"
    })
    
    # 9. Multi change (vague request)
    test_endpoint("Multi Change", "POST", "/message", {
        "input": "increase memory and cpu of tournament service"
    })
    
    # 10. New env key
    test_endpoint("New Env", "POST", "/message", {
        "input": "set env REGION=eu-west for tournament service"
    })
    
    print("\n" + "=" * 60)
    print("Difficult tests completed!")
