"""Central configuration for the MLR review system."""
import os

AWS_REGION = os.getenv("MLR_AWS_REGION", "us-east-1")

# Model IDs (Bedrock cross-region inference profiles)
SONNET_MODEL_ID = "us.anthropic.claude-sonnet-4-6"
OPUS_MODEL_ID = "us.anthropic.claude-opus-4-6-v1"

# Haiku for lightweight classification tasks (error triage, etc.)
HAIKU_MODEL_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"

# Model specs
OPUS_MAX_OUTPUT = 128000
SONNET_MAX_OUTPUT = 64000

# Per-role model assignment (start with Sonnet for dev, swap to Opus after testing)
ORCHESTRATOR_MODEL_ID = os.getenv("MLR_ORCHESTRATOR_MODEL", SONNET_MODEL_ID)
EXTRACTION_MODEL_ID = os.getenv("MLR_EXTRACTION_MODEL", SONNET_MODEL_ID)
DECOMPOSITION_MODEL_ID = os.getenv("MLR_DECOMPOSITION_MODEL", SONNET_MODEL_ID)
VALIDATION_MODEL_ID = os.getenv("MLR_VALIDATION_MODEL", SONNET_MODEL_ID)
CROSS_DEPENDENCY_MODEL_ID = os.getenv("MLR_CROSSDEP_MODEL", SONNET_MODEL_ID)
ASSEMBLY_MODEL_ID = os.getenv("MLR_ASSEMBLY_MODEL", SONNET_MODEL_ID)


def max_output_for(model_id: str) -> int:
    return OPUS_MAX_OUTPUT if "opus" in model_id else SONNET_MAX_OUTPUT


THINKING_CONFIG = {
    "thinking": {
        "type": "enabled",
        "budget_tokens": 10000,
    }
}

SELF_EXECUTE_MAX_PAGES = 3
SELF_EXECUTE_MAX_BLOCKS = 10

# Directory Paths
DATA_DIR = os.getenv("MLR_DATA_DIR", "./data")
ASSETS_DIR = os.path.join(DATA_DIR, "assets")
REFERENCES_DIR = os.path.join(DATA_DIR, "references")
APPROVED_DIR = os.path.join(DATA_DIR, "approved")
REVIEW_CHECKS_DIR = os.path.join(DATA_DIR, "review_checks")
RESULTS_DIR = os.path.join(DATA_DIR, "results")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")
INDEXES_DIR = os.path.join(DATA_DIR, "indexes")
TEMP_DIR = os.path.join(DATA_DIR, "temp")
LOGS_DIR = os.path.join(DATA_DIR, "logs")

IMAGE_DPI = 200
COMPLEXITY_THRESHOLD_FONT_SIZES = 3
COMPLEXITY_THRESHOLD_GARBLED_RATIO = 0.15

SEARCH_MAX_RESULTS = 20
FUZZY_MATCH_THRESHOLD = 0.8

VALIDATION_BATCH_SIZE = 5
MAX_CONCURRENT_VALIDATIONS = 20
TOOL_RETRY_MAX = 3
MODEL_RETRY_MAX = 5

ORCHESTRATOR_WINDOW_SIZE = 40

# Bedrock client timeout (seconds) — prevents premature timeouts on large model outputs
BEDROCK_READ_TIMEOUT = 600
BEDROCK_CONNECT_TIMEOUT = 10
