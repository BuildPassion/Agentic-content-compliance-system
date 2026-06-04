"""Sub-agent factories. Each spawns a fresh Agent with its own context."""

import glob as _glob
import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from strands import Agent, tool
from strands.models import BedrockModel
from botocore.config import Config as BotocoreConfig
from tools.adapters import write_file, read_file

from tools.adapters import (
    extract_asset_text, extract_pages_vision,
    search_reference, read_reference_page, list_available_references,
    resolve_references, exhaustive_reference_scan,
    check_approved_assets,
)
from agents.hooks import ToolRetryHook, ModelRetryHook
from agents.logging_handlers import create_subagent_callback
from config import (
    EXTRACTION_MODEL_ID, DECOMPOSITION_MODEL_ID,
    VALIDATION_MODEL_ID, CROSS_DEPENDENCY_MODEL_ID,
    THINKING_CONFIG, max_output_for,
    AWS_REGION, BEDROCK_READ_TIMEOUT, BEDROCK_CONNECT_TIMEOUT,
    APPROVED_DIR,
)

logger = __import__("logging").getLogger("mlr_review")

STRATEGY_PREAMBLE = """## Operating Protocol
Before starting any task:
1. Assess the SIZE of your input files — use read_file on the first few lines to gauge total size
2. For large inputs (>50KB): process in chunks, never load everything into context at once
3. For outputs: write incrementally if the result will be large
4. Plan your approach BEFORE making tool calls — state your strategy briefly
5. All file paths you use MUST be absolute paths (starting with drive letter on Windows or / on Linux)

"""


def _abs_path(path: str) -> str:
    """Convert any path to absolute, resolving relative paths from cwd."""
    return os.path.abspath(path)


def _resolve_result_files(result_files_or_dir: str) -> list[str]:
    """Accept either comma-separated file paths OR a single directory path.

    If the input is a directory, auto-discovers *_results.json files inside it.
    This prevents the PermissionError that occurs when agents try to read_file
    on a directory path on Windows.
    """
    candidate = result_files_or_dir.strip()

    if os.path.isdir(candidate):
        logger.info(f"result_files is a directory — auto-discovering JSON files in {candidate}")
        found = sorted(_glob.glob(os.path.join(candidate, "*_results.json")))
        if not found:
            found = sorted(
                os.path.join(candidate, f)
                for f in os.listdir(candidate)
                if f.endswith(".json") and os.path.isfile(os.path.join(candidate, f))
            )
        return [os.path.abspath(f) for f in found]

    return [_abs_path(f.strip()) for f in candidate.split(",") if f.strip()]


def _base_tools():
    """Foundational tools available on all platforms."""
    return [read_file, write_file]


def _create_model(model_id: str) -> BedrockModel:
    return BedrockModel(
        model_id=model_id,
        region_name=AWS_REGION,
        max_tokens=max_output_for(model_id),
        additional_request_fields=THINKING_CONFIG,
        boto_client_config=BotocoreConfig(
            read_timeout=BEDROCK_READ_TIMEOUT,
            connect_timeout=BEDROCK_CONNECT_TIMEOUT,
            retries={"max_attempts": 3, "mode": "adaptive"},
        ),
    )


def _extract_single_page(asset_path: str, page_num: int, is_complex: bool,
                          output_path: str) -> dict:
    """Run one extraction sub-agent for a single page."""
    agent = Agent(
        model=_create_model(EXTRACTION_MODEL_ID),
        system_prompt=STRATEGY_PREAMBLE + f"""You are an extraction specialist for a SINGLE page.
Extract ALL content from page {page_num} of the asset.
{"Use extract_pages_vision for accurate structured content (this page has complex layout)." if is_complex else "Use the text extraction data provided. Only use vision if the text is garbled or missing content."}
Write ONLY this page's structured content to the output file as a JSON object with keys:
  page_number, content (array of elements), is_complex, extraction_method.
Keep the output focused — one page only.""",
        tools=[extract_asset_text, extract_pages_vision] + _base_tools(),
        callback_handler=create_subagent_callback(f"EXTRACTION-p{page_num}"),
        hooks=[ToolRetryHook(), ModelRetryHook()],
    )

    result = agent(
        f"Extract all content from page {page_num} of '{asset_path}'. "
        f"This page {'has complex layout (tables/figures/mixed)' if is_complex else 'is primarily text-based'}. "
        f"Write the structured result to '{output_path}'."
    )

    return {
        "page": page_num,
        "status": "complete",
        "output_file": output_path,
        "summary": str(result)[:500],
    }


@tool
def run_extraction_agent(asset_path: str, job_id: str) -> str:
    """Extract content from the asset using parallel per-page sub-agents.
    First runs a lightweight text pass to identify page count and complexity,
    then spawns one sub-agent per page in parallel, and merges the results.

    Args:
        asset_path: Path to the asset file
        job_id: Review job ID for file naming
    """
    output_dir = _abs_path(f"./data/sessions/{job_id}")
    os.makedirs(output_dir, exist_ok=True)
    output_path = _abs_path(f"./data/sessions/{job_id}/extraction_result.json")
    asset_path = _abs_path(asset_path)
    pages_dir = _abs_path(f"./data/sessions/{job_id}/extraction_pages")
    os.makedirs(pages_dir, exist_ok=True)

    # Phase 1: lightweight text scan to get page count and complexity flags
    scout = Agent(
        model=_create_model(EXTRACTION_MODEL_ID),
        system_prompt=STRATEGY_PREAMBLE + """You are an extraction scout. Your ONLY job is to:
1. Call extract_asset_text on the asset to get text content and page metadata.
2. Determine which pages are complex (tables, figures, mixed layouts, overlapping text).
3. Write a JSON file with {"total_pages": N, "complex_pages": [list of 1-indexed page numbers], "metadata": {...}}
Do NOT extract full content — just identify pages and complexity.""",
        tools=[extract_asset_text] + _base_tools(),
        callback_handler=create_subagent_callback("EXTRACTION-scout"),
        hooks=[ToolRetryHook(), ModelRetryHook()],
    )

    scout_output = _abs_path(f"./data/sessions/{job_id}/extraction_scout.json")
    scout(f"Scan '{asset_path}' and write page metadata to '{scout_output}'.")

    try:
        with open(scout_output, "r", encoding="utf-8") as f:
            scout_data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        logger.warning("Scout output missing or invalid, falling back to 6-page default")
        scout_data = {"total_pages": 6, "complex_pages": [2, 3, 4, 5, 6]}

    total_pages = scout_data.get("total_pages", 1)
    complex_pages = set(scout_data.get("complex_pages", []))

    # Phase 2: spawn one sub-agent per page in parallel
    page_outputs = {}
    futures = {}

    with ThreadPoolExecutor(max_workers=min(total_pages, 6)) as pool:
        for pg in range(1, total_pages + 1):
            pg_output = os.path.join(pages_dir, f"page_{pg}.json")
            future = pool.submit(
                _extract_single_page,
                asset_path, pg, pg in complex_pages, pg_output,
            )
            futures[future] = pg

        for future in as_completed(futures):
            pg = futures[future]
            try:
                page_outputs[pg] = future.result()
            except Exception as e:
                logger.error(f"Page {pg} extraction failed: {e}")
                page_outputs[pg] = {"page": pg, "status": "error", "error": str(e)}

    # Phase 3: merge per-page results into the final extraction file
    merged_pages = []
    for pg in sorted(page_outputs.keys()):
        pg_file = os.path.join(pages_dir, f"page_{pg}.json")
        try:
            with open(pg_file, "r", encoding="utf-8") as f:
                merged_pages.append(json.load(f))
        except (FileNotFoundError, json.JSONDecodeError):
            merged_pages.append({
                "page_number": pg,
                "content": [],
                "extraction_method": "failed",
                "error": page_outputs.get(pg, {}).get("error", "unknown"),
            })

    merged = {
        "asset_id": job_id,
        "metadata": scout_data.get("metadata", {}),
        "pages": merged_pages,
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)

    return json.dumps({
        "status": "complete",
        "output_file": output_path,
        "total_pages": total_pages,
        "complex_pages": list(complex_pages),
        "page_statuses": {
            str(pg): page_outputs[pg].get("status", "unknown")
            for pg in sorted(page_outputs)
        },
    })


@tool
def run_decomposition_agent(extraction_file: str, job_id: str) -> str:
    """Decompose extraction output into content blocks using a single agent that
    writes incrementally to avoid Bedrock stream timeouts.

    Decomposition CANNOT be parallelized because it requires cross-content visibility:
    superscripts in body text map to footnotes defined elsewhere, blocks reference
    other blocks ("see Table 2"), and citation numbering must be globally consistent.

    Instead, the agent is instructed to write blocks in batches of 5-8 via multiple
    write_file calls, keeping the full extraction context in its conversation but
    never needing to emit all blocks in a single model response.

    Args:
        extraction_file: Path to the extraction result JSON file
        job_id: Review job ID for file naming
    """
    output_path = _abs_path(f"./data/sessions/{job_id}/content_blocks.json")
    extraction_file = _abs_path(extraction_file)
    parts_dir = _abs_path(f"./data/sessions/{job_id}/decomposition_parts")
    os.makedirs(parts_dir, exist_ok=True)

    # Count sections so we can tell the agent how many parts to write
    try:
        with open(extraction_file, "r", encoding="utf-8") as f:
            extraction_data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        return json.dumps({"status": "error", "error": f"Cannot read extraction file: {e}"})

    sections = []
    pages = extraction_data.get("pages", [])
    if pages:
        for page in pages:
            if isinstance(page, dict):
                page_sections = page.get("sections", page.get("content", []))
                if isinstance(page_sections, list):
                    sections.extend(page_sections)
    if not sections:
        sections = extraction_data.get("sections", [])

    total_sections = len(sections)
    logger.info(f"Decomposition: {total_sections} sections found in extraction output")

    # For large assets, instruct the agent to write in parts
    if total_sections > 6:
        incremental_instruction = f"""
CRITICAL — INCREMENTAL WRITING PROTOCOL:
This asset has {total_sections} sections. Writing all blocks in one response WILL cause a timeout.
You MUST write blocks incrementally in batches:

1. First, read the ENTIRE extraction file to understand all cross-content relationships
   (footnotes, superscript mappings, cross-references between sections).
2. Build your complete mental model of ALL blocks, their dependencies, and citation mappings.
3. Then write blocks in batches of 5-8 to separate part files:
   - Part 1: write_file to '{parts_dir}/part_1.json' with {{"blocks": [first 5-8 blocks]}}
   - Part 2: write_file to '{parts_dir}/part_2.json' with {{"blocks": [next 5-8 blocks]}}
   - Continue until all blocks are written.
4. Finally, write the reference_map to '{parts_dir}/reference_map.json'.

Each part file must be valid JSON with a "blocks" array. Block IDs must be globally unique
across all parts. Superscript/footnote mappings must be consistent — if block B03 references
footnote † defined in section 11, that mapping must be correct even if they are in different
part files, because YOU have seen the full extraction before writing anything.

Do NOT write the final merged file — just write the parts and reference_map.
"""
    else:
        incremental_instruction = ""

    agent = Agent(
        model=_create_model(DECOMPOSITION_MODEL_ID),
        system_prompt=STRATEGY_PREAMBLE + f"""You are a content decomposition specialist. Read the extraction output,
identify every reviewable content block, map superscripts to references, and write results.
Ensure NO content is missed — every text paragraph, table, figure, footnote must be captured.

For each block, determine:
- block_id (page{{N}}_block{{M}} format)
- block_type (text, table, image, infographic, graph, km_plot)
- content_verbatim (exact text)
- page_index
- superscripts and their types (reference vs footnote vs symbol)
- cited_references (reference file names)
- has_numerical_data (true if contains numbers/percentages/statistics)
- sub_elements (for tables/visuals: list every header, cell, footnote, etc.)
- depends_on (list of block_ids — see Dependency Analysis below)
- depended_on_by (list of block_ids that depend on THIS block)
- validation_group (string — see Validation Groups below)
- validation_order (integer — see Validation Order below)

## Dependency Analysis (MANDATORY — second pass after identifying all blocks)

After identifying every block, perform a SECOND pass over the complete block list to
map dependencies. These dependency fields are critical for the validation pipeline to
batch co-dependent blocks together and validate them in the right order.

### Dependency Types to Identify:

1. **Footnote to Body**: A footnote block defines symbols, terms, or qualifiers used
   by body/data blocks on the same page. The footnote must be validated BEFORE the
   body block because if the footnote is wrong the body content is misleading.
   Example: footnote "a" defines dose adjustment criteria → the safety table using
   superscript "a" depends on that footnote.

2. **Shared Reference**: Multiple blocks cite the same reference document. Group them
   together so the validation agent reads the reference once and validates all
   dependent blocks consistently.

3. **Cascading Claims**: Block A makes a claim that Block B builds upon or summarises.
   Block B (the upstream data) must be validated first — if B is wrong, A is invalid.
   Example: a data table shows AE rates (Block B), and a text block characterises the
   safety profile based on those rates (Block A). A depends_on B.

4. **Data to Summary**: A chart/table block and a text block that interprets or
   summarises that data. The data block should be validated first.

5. **Definition to Usage**: An abbreviation block defines terms used by other blocks.
   The definition must be correct before usage blocks are validated.

### Validation Groups

Assign a `validation_group` string to each block. All blocks in the same group will
be sent to the SAME validation agent so cross-dependencies are checked within one
context. Rules:
- All blocks on the same page that share dependencies → same group
  (use format "page{{N}}_content" as a starting convention)
- Footnote blocks → same group as the body blocks they annotate
- Blocks sharing the same primary reference → same group when practical
- Abbreviation/reference list blocks → same group as the content they support
- Independent blocks with no dependencies (standalone headers, document codes,
  copyright lines) → group them together as "structural"

### Validation Order

Within each validation_group, assign `validation_order` (integer, 1 = validate first):
- 1: Footnotes, definitions, abbreviation lists (validate first — they define terms)
- 2: Data blocks — tables, charts, raw numerical content (validate before summaries)
- 3: Body text that references or interprets data blocks
- 4: Summary/characterisation claims that depend on other blocks being correct
- Blocks with no dependencies: any order (use 2 as default)
{incremental_instruction}""",
        tools=[list_available_references, resolve_references] + _base_tools(),
        callback_handler=create_subagent_callback("DECOMPOSITION"),
        hooks=[ToolRetryHook(), ModelRetryHook()],
    )

    if total_sections > 6:
        result = agent(
            f"Read the extraction results from '{extraction_file}'. "
            f"Identify all content blocks. Resolve references using list_available_references and resolve_references. "
            f"Write blocks incrementally in batches of 5-8 to part files in '{parts_dir}/' "
            f"(part_1.json, part_2.json, etc.), then write the reference_map to "
            f"'{parts_dir}/reference_map.json'."
        )

        # Merge all part files into the final content_blocks.json
        all_blocks = []
        part_idx = 1
        while True:
            part_file = os.path.join(parts_dir, f"part_{part_idx}.json")
            if not os.path.exists(part_file):
                break
            try:
                with open(part_file, "r", encoding="utf-8") as f:
                    part_data = json.load(f)
                blocks = part_data.get("blocks", [])
                if not blocks and isinstance(part_data, list):
                    blocks = part_data
                all_blocks.extend(blocks)
            except (FileNotFoundError, json.JSONDecodeError) as e:
                logger.error(f"Could not read {part_file}: {e}")
            part_idx += 1

        if not all_blocks:
            logger.warning("No part files found — agent may have written directly to output")
            if os.path.exists(output_path):
                return json.dumps({
                    "status": "complete",
                    "output_file": output_path,
                    "summary": str(result)[:2000],
                })

        reference_map = {}
        ref_map_file = os.path.join(parts_dir, "reference_map.json")
        if os.path.exists(ref_map_file):
            try:
                with open(ref_map_file, "r", encoding="utf-8") as f:
                    reference_map = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass

        merged = {
            "job_id": job_id,
            "total_blocks": len(all_blocks),
            "blocks": all_blocks,
        }
        if reference_map:
            merged["reference_map"] = reference_map

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2, ensure_ascii=False)

        return json.dumps({
            "status": "complete",
            "output_file": output_path,
            "total_blocks": len(all_blocks),
            "parts_written": part_idx - 1,
        })
    else:
        result = agent(f"Read the extraction results from '{extraction_file}'. "
                       f"Identify all content blocks and write them to '{output_path}'.")

        return json.dumps({
            "status": "complete",
            "output_file": output_path,
            "summary": str(result)[:2000],
        })


@tool
def run_preapproval_agent(blocks_file: str, job_id: str) -> str:
    """Spawn a sub-agent that checks each content block against approved assets.

    Args:
        blocks_file: Path to the content blocks JSON file
        job_id: Review job ID for file naming
    """
    output_path = _abs_path(f"./data/sessions/{job_id}/blocks_with_approval.json")
    blocks_file = _abs_path(blocks_file)
    abs_approved = _abs_path(APPROVED_DIR)

    approved_files = (
        [f for f in os.listdir(abs_approved)
         if os.path.isfile(os.path.join(abs_approved, f))]
        if os.path.exists(abs_approved) else []
    )
    if not approved_files:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        shutil.copy2(blocks_file, output_path)
        return json.dumps({
            "status": "complete",
            "output_file": output_path,
            "summary": "No approved assets found in repository. Skipped pre-approval check. All blocks unchanged.",
            "skipped": True,
            "reason": "approved_assets_directory_empty",
        })

    agent = Agent(
        model=_create_model(DECOMPOSITION_MODEL_ID),
        system_prompt=STRATEGY_PREAMBLE + "Check each content block against approved assets. Mark pre-approved blocks.",
        tools=[check_approved_assets] + _base_tools(),
        callback_handler=create_subagent_callback("PREAPPROVAL"),
        hooks=[ToolRetryHook()],
    )

    result = agent(f"Read blocks from '{blocks_file}'. Check each against approved assets. "
                   f"Write updated blocks to '{output_path}'.")

    return json.dumps({
        "status": "complete",
        "output_file": output_path,
        "summary": str(result)[:2000],
    })


def _load_filtered_skills(blocks_file: str) -> str:
    """Read validation skill files and return only those relevant to the batch.

    Selection is based on block_type and has_numerical_data metadata in the
    batch file.  The text-validation skill is always included.
    """
    skills_dir = _abs_path("./skills/")
    if not os.path.isdir(skills_dir):
        return ""

    # Read block metadata to determine which skills are needed
    visual_types = {"table", "infographic", "graph", "km_plot", "image"}
    needs_visual = False
    needs_numerical = False
    try:
        with open(blocks_file, "r", encoding="utf-8") as f:
            batch_data = json.load(f)
        for b in batch_data.get("blocks", []):
            if b.get("block_type", "text") in visual_types:
                needs_visual = True
            if b.get("has_numerical_data"):
                needs_numerical = True
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        needs_visual = True
        needs_numerical = True

    # Always include text validation
    skill_names = {"mlr-text-validation"}
    if needs_visual:
        skill_names.add("mlr-visual-validation")
    if needs_numerical:
        skill_names.add("mlr-numerical-validation")

    skills_content = ""
    for root, _dirs, files in os.walk(skills_dir):
        dir_name = os.path.basename(root)
        for fname in sorted(files):
            if not fname.endswith((".md", ".txt")):
                continue
            if dir_name in skill_names or not skill_names:
                fpath = os.path.join(root, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as sf:
                        skills_content += f"\n\n### Skill: {dir_name}\n{sf.read()}"
                except OSError:
                    pass

    return skills_content


@tool
def run_validation_agent(blocks_file: str, reference_map_file: str,
                         asset_path: str, job_id: str, batch_id: str = "batch_0") -> str:
    """Spawn a validation agent for a batch of content blocks.

    Args:
        blocks_file: Path to the content blocks JSON file for this batch
        reference_map_file: Path to the reference mapping JSON
        asset_path: Path to the asset file (for vision if needed)
        job_id: Review job ID
        batch_id: Batch identifier for logging
    """
    output_path = _abs_path(f"./data/sessions/{job_id}/validation_results/{batch_id}_results.json")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    blocks_file = _abs_path(blocks_file)
    reference_map_file = _abs_path(reference_map_file)
    asset_path = _abs_path(asset_path)

    skills_content = _load_filtered_skills(blocks_file)

    # Check if this batch has ordering/dependency instructions
    order_instruction = ""
    try:
        with open(blocks_file, "r", encoding="utf-8") as f:
            batch_meta = json.load(f)
        vi = batch_meta.get("validation_instructions", {})
        if vi.get("validate_in_order"):
            order_instruction = (
                "\n\n## Block Validation Order\n"
                "The blocks in this batch are ordered by dependency: earlier blocks are "
                "foundations (footnotes, definitions, data) that later blocks build upon. "
                "Validate them IN THE ORDER they appear. Use results from earlier blocks "
                "to inform your assessment of later blocks.\n"
            )
    except (FileNotFoundError, json.JSONDecodeError):
        pass

    agent = Agent(
        model=_create_model(VALIDATION_MODEL_ID),
        system_prompt=STRATEGY_PREAMBLE + f"""You are an MLR validation specialist. Validate pharmaceutical asset content against reference documents.

## Validation Protocols (pre-loaded — do NOT read external skill files)
{skills_content}
{order_instruction}

## Per-Block Validation

For EACH content block:
1. Apply the appropriate validation protocol above based on content type
2. Check ALL cited references using search_reference and read_reference_page
3. Follow the tiered reference search protocol:
   a. Search with broad terms (keyword search)
   b. Read candidate pages visually (deep reading)
   c. If not found, perform exhaustive_reference_scan
4. Write a structured validation result for EACH block

Output for each block:
- block_id, content_component (EXACT verbatim), content_type, page_index
- explanation, result (Pass/Fail/Manual Review)
- reviewed_against, information_from_source, citations_from_source
- content_suggestions (NA if Pass, corrected content if Fail)

Critical rules:
- EXACT numerical matches only — no rounding
- Check ALL cited references — none may be skipped
- For tables/visuals: build content map before validation
- Superscripts: process each marker character individually

## Intra-Batch Consistency Check (MANDATORY — after all blocks validated)

After validating every block individually, perform a cross-check WITHIN this batch:

1. **Dependency Chain Verification**: For blocks with `depends_on` relationships —
   if block A depends on block B and block B FAILED, reassess block A. A Pass on
   block A is only valid if all its dependencies also Pass.

2. **Shared Reference Consistency**: If multiple blocks cite the same reference,
   verify you got consistent data from that reference across all blocks. Flag any
   contradictory values found in the same source.

3. **Footnote Gate Check**: If a footnote block in this batch failed or is Manual
   Review, reassess all body blocks that use that footnote's symbols — the
   footnote's failure may invalidate the body block's interpretation.

4. **Data-vs-Characterisation Consistency**: If this batch contains both a data
   block (table, chart, numerical values) and a text block that summarises or
   characterises that data, verify the characterisation is a faithful representation
   of the data. If the data contradicts the characterisation, flag it.

Write the consistency check results as an `intra_batch_consistency` section at the
end of your output, listing any verdicts you changed and why.""",
        tools=[search_reference, read_reference_page, exhaustive_reference_scan,
               list_available_references, extract_pages_vision] + _base_tools(),
        callback_handler=create_subagent_callback(f"VALIDATION-{batch_id}"),
        hooks=[ToolRetryHook(), ModelRetryHook()],
    )

    result = agent(
        f"Read the content blocks from '{blocks_file}' and reference map from '{reference_map_file}'. "
        f"Asset file is at '{asset_path}'. "
        f"Validate each content block against its cited references. "
        f"After validating all blocks, perform the intra-batch consistency check. "
        f"Write validation results to '{output_path}'."
    )

    return json.dumps({
        "status": "complete",
        "output_file": output_path,
        "batch_id": batch_id,
        "summary": str(result)[:2000],
    })


@tool
def run_cross_dependency_agent(result_files: str, job_id: str) -> str:
    """Spawn a sub-agent that checks for cross-dependencies between validation results.

    Args:
        result_files: Comma-separated file paths OR a directory path containing result JSON files
        job_id: Review job ID
    """
    output_path = _abs_path(f"./data/sessions/{job_id}/revalidation_list.json")

    file_list = _resolve_result_files(result_files)
    if not file_list:
        return json.dumps({"status": "error", "error": f"No result files found from: {result_files}"})
    file_listing = "\n".join(f"  - {f}" for f in file_list)

    agent = Agent(
        model=_create_model(CROSS_DEPENDENCY_MODEL_ID),
        system_prompt=STRATEGY_PREAMBLE + """You are a quality gate agent. Each validation batch has ALREADY performed
its own intra-batch consistency check (dependency chains, footnote gates, shared
reference consistency, data-vs-characterisation checks). Your job is LIMITED to
**inter-batch** issues that no individual batch could detect:

1. **Cross-Batch Contradictions**: Did two different batches assess the same
   reference document differently? (e.g., one batch said it was unreadable while
   another successfully extracted data from it.)

2. **Cross-Batch Cascading Failures**: Did a block in batch A fail, and a related
   block in batch B pass without knowing about A's failure? This can happen when
   the decomposition placed related blocks in separate batches (e.g., blocks
   sharing the same citation but on different pages).

3. **Repository-Gap Ripple Effects**: If a reference is missing from the
   repository, enumerate ALL blocks across ALL batches that cite it — even if
   individual batches already flagged their own blocks. This provides a complete
   picture of the gap's impact.

Do NOT re-check intra-batch dependencies — those were already handled by each
validation agent's consistency check.

If you find ZERO inter-batch issues, write a revalidation list with
blocks_requiring_revalidation as an empty array and note "quality gate passed."

Read all validation results from the EXPLICIT file paths provided.
Do NOT attempt to list or scan directories.""",
        tools=_base_tools(),
        callback_handler=create_subagent_callback("CROSS-DEP"),
        hooks=[ToolRetryHook()],
    )

    result = agent(
        f"Read validation results from these files:\n{file_listing}\n\n"
        f"Check for INTER-BATCH issues only. Write the quality gate report "
        f"and any re-validation list to '{output_path}'."
    )

    return json.dumps({
        "status": "complete",
        "output_file": output_path,
        "summary": str(result)[:2000],
    })


@tool
def run_assembly_agent(result_files: str, extraction_file: str, job_id: str) -> str:
    """Assemble all validation results into the final output — fully programmatic,
    no LLM agent needed.  Merges batch results, computes quality metrics,
    generates a templated summary, and writes the final JSON.

    Args:
        result_files: Comma-separated file paths OR a directory path containing result JSON files
        extraction_file: Path to extraction result (for metadata)
        job_id: Review job ID
    """
    from tools.result_assembly import assemble_from_batch_files, save_results

    file_list = _resolve_result_files(result_files)
    if not file_list:
        return json.dumps({"status": "error", "error": f"No result files found from: {result_files}"})

    extraction_file = _abs_path(extraction_file)

    logger.info(f"Assembly: merging {len(file_list)} batch result files (programmatic)")

    output = assemble_from_batch_files(
        result_file_paths=file_list,
        extraction_file=extraction_file,
        job_id=job_id,
    )

    output_path = save_results(output, job_id)

    qr = output.get("quality_report", {})
    logger.info(
        f"Assembly complete: {qr.get('total_blocks')} blocks, "
        f"{qr.get('passed')} pass, {qr.get('failed')} fail, "
        f"{qr.get('manual_review')} manual review"
    )

    return json.dumps({
        "status": "complete",
        "output_file": output_path,
        "total_blocks": qr.get("total_blocks", 0),
        "passed": qr.get("passed", 0),
        "failed": qr.get("failed", 0),
        "manual_review": qr.get("manual_review", 0),
        "pass_rate_pct": qr.get("pass_rate_pct", 0),
        "recommendation": qr.get("recommendation", ""),
    })
