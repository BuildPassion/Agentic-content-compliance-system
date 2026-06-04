"""Save and load progress checkpoints for crash recovery."""

import json
import os
from datetime import datetime
from config import SESSIONS_DIR


def save_progress_impl(job_id: str, stage: str, data: dict) -> str:
    """Save a progress checkpoint."""
    os.makedirs(SESSIONS_DIR, exist_ok=True)
    checkpoint = {
        "job_id": job_id,
        "stage": stage,
        "timestamp": datetime.now().isoformat(),
        "data": data,
    }
    path = os.path.join(SESSIONS_DIR, f"{job_id}_checkpoint.json")
    with open(path, "w") as f:
        json.dump(checkpoint, f, indent=2, default=str)
    return path


def load_progress_impl(job_id: str) -> dict | None:
    """Load the latest checkpoint for a job. Returns None if no checkpoint exists."""
    path = os.path.join(SESSIONS_DIR, f"{job_id}_checkpoint.json")
    if not os.path.exists(path):
        return None
    with open(path, "r") as f:
        return json.load(f)
