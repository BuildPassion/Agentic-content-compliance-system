"""Orchestrator agent configuration. Lightweight — delegates all heavy work to sub-agents."""

import os
from strands import Agent
from strands.models import BedrockModel
from strands.agent.conversation_manager import SlidingWindowConversationManager
from strands.session.file_session_manager import FileSessionManager
from botocore.config import Config as BotocoreConfig
from tools.adapters import write_file, read_file

from tools.adapters import (
    save_progress, load_progress,
    extract_asset_text, extract_pages_vision,
    search_reference, read_reference_page, list_available_references,
    resolve_references, exhaustive_reference_scan,
    check_approved_assets, assemble_final_results,
    create_validation_batches,
)
from agents.sub_agents import (
    run_extraction_agent,
    run_decomposition_agent,
    run_preapproval_agent,
    run_validation_agent,
    run_cross_dependency_agent,
    run_assembly_agent,
)
from agents.hooks import ToolRetryHook, ModelRetryHook, ObservabilityHook, SelfHealingHook
from agents.logging_handlers import orchestrator_callback_handler
from config import (
    ORCHESTRATOR_MODEL_ID, THINKING_CONFIG, max_output_for,
    AWS_REGION, ORCHESTRATOR_WINDOW_SIZE,
    BEDROCK_READ_TIMEOUT, BEDROCK_CONNECT_TIMEOUT,
)


def create_orchestrator(job_id: str, region: str = None) -> Agent:
    """Create the lightweight orchestrator agent."""
    region = region or AWS_REGION

    model = BedrockModel(
        model_id=ORCHESTRATOR_MODEL_ID,
        region_name=region,
        max_tokens=max_output_for(ORCHESTRATOR_MODEL_ID),
        additional_request_fields=THINKING_CONFIG,
        boto_client_config=BotocoreConfig(
            read_timeout=BEDROCK_READ_TIMEOUT,
            connect_timeout=BEDROCK_CONNECT_TIMEOUT,
            retries={"max_attempts": 3, "mode": "adaptive"},
        ),
    )

    conversation_manager = SlidingWindowConversationManager(
        window_size=ORCHESTRATOR_WINDOW_SIZE,
        should_truncate_results=True,
    )

    session_manager = FileSessionManager(
        session_id=f"mlr-{job_id}",
        storage_dir=os.path.abspath("./data/sessions"),
    )

    prompt_path = os.path.abspath("./prompts/orchestrator_system.md")
    with open(prompt_path, "r") as f:
        system_prompt = f.read()

    tools = [
        run_extraction_agent,
        run_decomposition_agent,
        run_preapproval_agent,
        run_validation_agent,
        run_cross_dependency_agent,
        run_assembly_agent,
        extract_asset_text,
        extract_pages_vision,
        search_reference,
        read_reference_page,
        list_available_references,
        resolve_references,
        exhaustive_reference_scan,
        check_approved_assets,
        assemble_final_results,
        create_validation_batches,
        save_progress,
        load_progress,
        read_file,
        write_file,
    ]

    agent = Agent(
        model=model,
        system_prompt=system_prompt,
        tools=tools,
        conversation_manager=conversation_manager,
        session_manager=session_manager,
        callback_handler=orchestrator_callback_handler,
        agent_id=f"orchestrator-{job_id}",
        hooks=[
            ToolRetryHook(),
            ModelRetryHook(),
            ObservabilityHook(),
            SelfHealingHook(),
        ],
    )

    return agent
