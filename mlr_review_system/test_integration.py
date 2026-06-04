"""Integration test: Run extraction + reference search through Strands agents."""
import sys, os, json
from dotenv import load_dotenv
sys.path.insert(0, '.')

# Credentials come from a local .env file (see .env.example). Never hardcode secrets.
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
load_dotenv()
os.environ.setdefault("AWS_REGION", "us-east-1")

from strands import Agent
from strands.models import BedrockModel
from tools.adapters import extract_asset_text, search_reference, list_available_references, resolve_references

ASSET_PATH = './data/assets/sample_asset.pdf'

print("=" * 60)
print("INTEGRATION TEST: Strands Agent with MLR Tools")
print("=" * 60)

model = BedrockModel(
    model_id='us.anthropic.claude-sonnet-4-6',
    region_name='us-east-1',
    max_tokens=4000,
)

agent = Agent(
    model=model,
    system_prompt="""You are a pharma asset extraction assistant. Use the provided tools to:
1. Extract text from the asset
2. List available references
3. Search a reference for key terms

Be concise in your responses. Report what you find.""",
    tools=[extract_asset_text, search_reference, list_available_references, resolve_references],
    callback_handler=None,
)

prompt = f"""Do the following steps:
1. Use extract_asset_text to extract content from '{ASSET_PATH}'
2. Use list_available_references to see what references are available
3. Search one of the references for 'weight reduction efficacy' using search_reference
4. Summarize what you found in each step."""

print(f"\nSending prompt to Strands agent...")
result = agent(prompt)

print(f"\n{'=' * 60}")
print("AGENT RESPONSE:")
print("=" * 60)
if result.message and result.message.get('content'):
    for block in result.message['content']:
        if 'text' in block:
            print(block['text'])
print(f"\nStop reason: {result.stop_reason}")
print("INTEGRATION TEST: PASSED")
