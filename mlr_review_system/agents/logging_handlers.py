"""Logging callback handlers for real-time observability."""

import io
import logging
import sys
from datetime import datetime

logger = logging.getLogger("mlr_review")

if sys.platform == "win32" and not isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
elif sys.platform == "win32":
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass


def create_subagent_callback(agent_role: str):
    """Create a callback handler for a sub-agent with role-based prefixing."""
    tool_use_ids = []

    def callback_handler(**kwargs):
        timestamp = datetime.now().strftime("%H:%M:%S")

        if "data" in kwargs:
            text = kwargs["data"]
            _safe_print(f"  [{timestamp}][{agent_role}] {text}", end="", flush=True)
            if text.strip():
                logger.info(f"[{agent_role}] {text.strip()[:200]}")

        elif "current_tool_use" in kwargs:
            tool = kwargs["current_tool_use"]
            tool_id = tool.get("toolUseId", "")
            if tool_id and tool_id not in tool_use_ids:
                tool_name = tool.get("name", "?")
                tool_input = str(tool.get("input", {}))[:300]
                _safe_print(f"\n  [{timestamp}][{agent_role}] Tool: {tool_name} | Input: {tool_input}", flush=True)
                logger.info(f"[{agent_role}] TOOL_CALL: {tool_name} | Input: {tool_input}")
                tool_use_ids.append(tool_id)

    return callback_handler


def _safe_print(*args, **kwargs):
    """Print with fallback encoding to handle emojis on Windows."""
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        text = str(args[0]) if args else ""
        print(text.encode("ascii", errors="replace").decode("ascii"), **{k: v for k, v in kwargs.items() if k != "end"}, end=kwargs.get("end", "\n"))


def orchestrator_callback_handler(**kwargs):
    """Real-time console output for the orchestrator."""
    timestamp = datetime.now().strftime("%H:%M:%S")

    if "data" in kwargs:
        _safe_print(kwargs["data"], end="", flush=True)
    elif "current_tool_use" in kwargs:
        tool = kwargs["current_tool_use"]
        if tool.get("name"):
            _safe_print(f"\n[{timestamp}][ORCHESTRATOR] Tool: {tool.get('name', '?')}", flush=True)
