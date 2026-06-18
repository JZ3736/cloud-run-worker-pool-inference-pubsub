import os
import sys
import time
import json
import base64
import urllib.request
import torch

def get_metadata_token():
    """Fetches the runtime service account identity token from GCP internal metadata."""
    try:
        url = 'http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token'
        req = urllib.request.Request(url, headers={'Metadata-Flavor': 'Google'})
        with urllib.request.urlopen(req) as response:
            return json.loads(response.read().decode())['access_token']
    except Exception as e:
        print(f"Warning: Could not fetch internal metadata token ({e}). Operating unauthenticated.", flush=True)
        return ""

def main():
    # Detect and initialize the L4 GPU hardware
    if not torch.cuda.is_available():
        print("CRITICAL ERROR: No compatible NVIDIA GPU driver found. Exiting.", flush=True)
        sys.exit(1)
        
    device = torch.device('cuda')
    model = torch.nn.Linear(10, 1).to(device)
    print(f"⚡ L4 GPU ONLINE: {torch.cuda.get_device_name(0)} ready for inference tasks.", flush=True)

    # Resolve platform environment variables
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT", "jz-amigo-1")
    sub_name = os.environ.get("PUBSUB_SUBSCRIPTION", "inference-tasks-sub")
    
    poll_url = f"https://pubsub.googleapis.com/v1/projects/{project_id}/subscriptions/{sub_name}:pull"
    ack_url = f"https://pubsub.googleapis.com/v1/projects/{project_id}/subscriptions/{sub_name}:acknowledge"
    
    token = get_metadata_token()
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}
    request_payload = json.dumps({'maxMessages': 1}).encode()

    while True:
        try:
            req = urllib.request.Request(poll_url, data=request_payload, headers=headers)
            with urllib.request.urlopen(req) as response:
                res = json.loads(response.read().decode())
                
            if 'receivedMessages' not in res:
                print("Queue empty... listening for tasks", flush=True)
                time.sleep(4)
                continue
                
            msg = res['receivedMessages'][0]
            ack_id = msg['ackId']

            def acknowledge_message():
                try:
                    ack_req = urllib.request.Request(ack_url, data=json.dumps({'ackIds': [ack_id]}).encode(), headers=headers)
                    urllib.request.urlopen(ack_req)
                except Exception as ex:
                    print(f"Failed to acknowledge message: {ex}", flush=True)

            # Extract message base64 payload
            raw_data = base64.b64decode(msg['message']['data']).decode()
            payload = json.loads(raw_data)

            # Data format guardrail check
            if 'input_vector' not in payload:
                print("Skipping and dropping malformed payload missing 'input_vector'...", flush=True)
                acknowledge_message()
                continue

            # Load tensor parameters to GPU VRAM and execute model computation
            input_tensor = torch.tensor(payload['input_vector'], dtype=torch.float32).to(device)
            output = model(input_tensor).item()
            
            print(f"⚡ INFERENCE SUCCESS! Output scalar value: {output}", flush=True)
            acknowledge_message()

        except Exception as e:
            print(f"Runtime Processing Exception: {e}", flush=True)
            time.sleep(4)

if __name__ == '__main__':
    main()
