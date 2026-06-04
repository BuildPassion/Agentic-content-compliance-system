"""Strands hooks for error handling, retry logic, observability, and self-healing."""

import json
import time
import asyncio
import logging
import boto3
from strands.hooks import (
    HookProvider,
    HookRegistry,
    BeforeInvocationEvent,
    AfterInvocationEvent,
    BeforeToolCallEvent,
    AfterToolCallEvent,
    BeforeModelCallEvent,
    AfterModelCallEvent,
)
from config import TOOL_RETRY_MAX, MODEL_RETRY_MAX, AWS_REGION, HAIKU_MODEL_ID

logger = logging.getLogger("mlr_review")

_haiku_client = None
_classification_cache: dict[str, tuple[bool, str]] = {}


def _get_haiku_client():
    global _haiku_client
    if _haiku_client is None:
        _haiku_client = boto3.client('bedrock-runtime', region_name=AWS_REGION)
    return _haiku_client


def _classify_error_with_haiku(error_detail: str, tool_name: str) -> tuple[bool, str]:
    """Use Haiku to classify whether an error is retryable.
    Returns (should_retry: bool, reason: str).
    Caches results by error signature to avoid repeated calls for the same error type.
    """
    cache_key = f"{tool_name}:{error_detail[:150]}"
    if cache_key in _classification_cache:
        return _classification_cache[cache_key]

    try:
        client = _get_haiku_client()
        resp = client.converse(
            modelId=HAIKU_MODEL_ID,
            messages=[{
                'role': 'user',
                'content': [{
                    'text': (
                        f"A tool called '{tool_name}' failed with this error:\n"
                        f"{error_detail[:400]}\n\n"
                        "Is this error transient (worth retrying) or permanent (not worth retrying)?\n"
                        'Respond with ONLY a JSON object: {"retry": true/false, "reason": "one sentence"}'
                    )
                }]
            }],
            inferenceConfig={'maxTokens': 80, 'temperature': 0}
        )
        text = resp['output']['message']['content'][0]['text']
        text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        parsed = json.loads(text)
        result = (bool(parsed.get("retry", True)), str(parsed.get("reason", "")))
    except Exception as e:
        logger.debug(f"Haiku classification failed ({e}), defaulting to retryable")
        result = (True, "classification unavailable, defaulting to retry")

    _classification_cache[cache_key] = result
    return result


class ToolRetryHook(HookProvider):
    """LLM-powered tool retry — uses Haiku to classify errors before deciding to retry."""

    def __init__(self, max_retries: int = None):
        self.max_retries = max_retries or TOOL_RETRY_MAX
        self._attempt_counts: dict[str, int] = {}

    def register_hooks(self, registry: HookRegistry) -> None:
        registry.add_callback(AfterToolCallEvent, self.handle_retry)

    def handle_retry(self, event: AfterToolCallEvent) -> None:
        tool_use_id = str(event.tool_use.get("toolUseId", ""))
        tool_name = event.tool_use.get("name", "unknown")

        is_error = False
        error_detail = ""
        if isinstance(event.result, dict):
            is_error = event.result.get("status") == "error"
            error_detail = str(event.result.get("content", ""))[:500]
        elif event.exception:
            is_error = True
            error_detail = str(event.exception)[:500]

        if not is_error:
            self._attempt_counts.pop(tool_use_id, None)
            return

        attempt = self._attempt_counts.get(tool_use_id, 0) + 1
        self._attempt_counts[tool_use_id] = attempt

        should_retry, reason = _classify_error_with_haiku(error_detail, tool_name)

        if should_retry and attempt <= self.max_retries:
            wait_time = min(2 ** attempt, 10)
            logger.warning(
                f"Tool '{tool_name}' failed (attempt {attempt}/{self.max_retries}), "
                f"Haiku says retryable: {reason}. Retrying in {wait_time}s."
            )
            time.sleep(wait_time)
            event.retry = True
        else:
            if not should_retry:
                logger.error(
                    f"Tool '{tool_name}' failed (Haiku: non-retryable — {reason}). "
                    f"Error: {error_detail[:300]}"
                )
            else:
                logger.error(
                    f"Tool '{tool_name}' failed after {self.max_retries} retries. "
                    f"Last error: {error_detail[:300]}"
                )
            self._attempt_counts.pop(tool_use_id, None)


class ModelRetryHook(HookProvider):
    """Retry model calls on transient Bedrock errors with exponential backoff."""

    def __init__(self, max_retries: int = None):
        self.max_retries = max_retries or MODEL_RETRY_MAX
        self.retry_count = 0

    def register_hooks(self, registry: HookRegistry) -> None:
        registry.add_callback(BeforeInvocationEvent, self.reset_counts)
        registry.add_callback(AfterModelCallEvent, self.handle_retry)

    def reset_counts(self, event: BeforeInvocationEvent) -> None:
        self.retry_count = 0

    async def handle_retry(self, event: AfterModelCallEvent) -> None:
        if not event.exception:
            self.retry_count = 0
            return

        error_str = str(event.exception)
        transient_errors = [
            "ThrottlingException",
            "ServiceUnavailableException",
            "InternalServerException",
            "ModelTimeoutException",
            "TooManyRequestsException",
        ]

        if any(err in error_str for err in transient_errors):
            if self.retry_count < self.max_retries:
                self.retry_count += 1
                wait_time = min(2 ** self.retry_count + 1, 30)
                logger.warning(
                    f"Model call failed with transient error (attempt {self.retry_count}/{self.max_retries}). "
                    f"Retrying in {wait_time}s. Error: {error_str[:200]}"
                )
                await asyncio.sleep(wait_time)
                event.retry = True
            else:
                logger.error(f"Model call failed after {self.max_retries} retries: {error_str[:200]}")


class ObservabilityHook(HookProvider):
    """Log tool and model calls for observability."""

    def register_hooks(self, registry: HookRegistry) -> None:
        registry.add_callback(BeforeToolCallEvent, self.log_tool_call)
        registry.add_callback(BeforeModelCallEvent, self.log_model_call)

    def log_tool_call(self, event: BeforeToolCallEvent) -> None:
        tool_name = event.tool_use.get("name", "unknown")
        tool_input = str(event.tool_use.get("input", {}))[:500]
        logger.info(f"Tool call: {tool_name} | Input: {tool_input}")

    def log_model_call(self, event: BeforeModelCallEvent) -> None:
        logger.info("Model call initiated")


class SelfHealingHook(HookProvider):
    """After the orchestrator completes, check for unresolved issues and trigger a follow-up."""

    def __init__(self):
        self._already_resumed = False

    def register_hooks(self, registry: HookRegistry) -> None:
        registry.add_callback(AfterInvocationEvent, self.check_for_issues)

    async def check_for_issues(self, event: AfterInvocationEvent) -> None:
        if self._already_resumed:
            return

        result_text = str(event.result) if event.result else ""

        unresolved_indicators = [
            "extraction failed",
            "reference not found",
            "could not validate",
            "tool error",
            "permission denied",
        ]

        has_issues = any(indicator.lower() in result_text.lower()
                        for indicator in unresolved_indicators)

        if has_issues:
            logger.info("Self-healing: Issues detected. Triggering follow-up invocation.")
            self._already_resumed = True
            event.resume = (
                "Review the results so far. Some blocks have issues. "
                "Try alternative strategies for any 'Manual Review' or failed blocks. "
                "Check if there are different search terms or reference pages that might help."
            )
