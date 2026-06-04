"""Test Bedrock connectivity and list available models."""
import os
from dotenv import load_dotenv

# Credentials come from a local .env file (see .env.example). Never hardcode secrets.
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
load_dotenv()
os.environ.setdefault("AWS_REGION", "us-east-1")

import boto3

client = boto3.client('bedrock', region_name='us-east-1')
models = client.list_foundation_models(byProvider='Anthropic')
print("Available Claude Sonnet/Opus models:")
for m in models['modelSummaries']:
    mid = m['modelId']
    name = m.get('modelName', '')
    if 'claude' in mid.lower() and ('sonnet' in mid.lower() or 'opus' in mid.lower()):
        print(f"  {mid}  =>  {name}")

# Also check inference profiles
print("\nInference profiles:")
try:
    profiles = client.list_inference_profiles()
    for p in profiles.get('inferenceProfileSummaries', []):
        pid = p.get('inferenceProfileId', '')
        pname = p.get('inferenceProfileName', '')
        if 'claude' in pid.lower() and ('sonnet' in pid.lower() or 'opus' in pid.lower()):
            print(f"  {pid}  =>  {pname}")
except Exception as e:
    print(f"  Could not list profiles: {e}")
