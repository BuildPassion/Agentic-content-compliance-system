"""Test Haiku speed for error classification."""
import os, time
from dotenv import load_dotenv

# Credentials come from a local .env file (see .env.example). Never hardcode secrets.
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
load_dotenv()

import boto3
client = boto3.client('bedrock-runtime', region_name='us-east-1')

errors = [
    "FileNotFoundError: Reference file not found: ./data/references/Smith_2024.pdf",
    "ReadTimeoutError: AWSHTTPSConnectionPool(host='bedrock-runtime.us-east-1.amazonaws.com', port=443): Read timed out.",
    "NoConsoleScreenBufferError: No Windows console found. Are you running cmd.exe?",
    "ThrottlingException: Rate exceeded for model us.anthropic.claude-sonnet-4-6",
]

for error in errors:
    start = time.time()
    resp = client.converse(
        modelId='us.anthropic.claude-haiku-4-5-20251001-v1:0',
        messages=[{
            'role': 'user',
            'content': [{
                'text': f"""Classify this tool error. Respond with ONLY a JSON object, nothing else.
{{"retry": true/false, "reason": "one sentence"}}

Tool error: {error}"""
            }]
        }],
        inferenceConfig={'maxTokens': 80, 'temperature': 0}
    )
    elapsed = time.time() - start
    text = resp['output']['message']['content'][0]['text']
    latency = resp['metrics']['latencyMs']
    print(f"[{elapsed:.1f}s / {latency}ms API] {error[:60]}...")
    print(f"  -> {text}")
    print()
