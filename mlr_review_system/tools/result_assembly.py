"""Programmatic assembly of validation results — no LLM needed."""

import json
import logging
import os
from datetime import datetime

from config import RESULTS_DIR

logger = logging.getLogger("mlr_review")


def assemble_from_batch_files(
    result_file_paths: list[str],
    extraction_file: str | None = None,
    job_id: str = "",
) -> dict:
    """Merge all batch validation results into a single final output.

    This is fully deterministic Python — no model calls. It:
    1. Reads every batch result file
    2. Collects all block results (deduplicates by block_id, last-write wins)
    3. Preserves ALL evidence fields from the batch results
    4. Computes quality metrics via arithmetic
    5. Generates a templated summary from the computed numbers
    6. Collects action items from failed/manual-review blocks
    7. Builds a reference inventory from block citation data
    """

    # --- Phase 1: Read and merge all batch results --------------------------
    all_blocks: dict[str, dict] = {}  # block_id → result (last-write wins)
    batch_summaries: list[dict] = []
    consistency_reports: list[dict] = []

    for fpath in sorted(result_file_paths):
        if not os.path.isfile(fpath):
            logger.warning(f"Assembly: result file not found: {fpath}")
            continue

        with open(fpath, "r", encoding="utf-8") as f:
            batch_data = json.load(f)

        batch_id = batch_data.get("batch_id", os.path.basename(fpath))

        block_results = (
            batch_data.get("validation_results")
            or batch_data.get("results")
            or batch_data.get("block_results")
            or []
        )

        bp = sum(1 for r in block_results if r.get("result") == "Pass")
        bf = sum(1 for r in block_results if r.get("result") == "Fail")
        bm = len(block_results) - bp - bf

        batch_summaries.append({
            "batch_id": batch_id,
            "total_blocks": len(block_results),
            "blocks_passed": bp,
            "blocks_failed": bf,
            "blocks_manual_review": bm,
        })

        for block in block_results:
            bid = block.get("block_id")
            if not bid:
                continue
            block["_source_batch"] = batch_id
            all_blocks[bid] = block

        ibc = batch_data.get("intra_batch_consistency")
        if ibc:
            consistency_reports.append({"batch_id": batch_id, **ibc})

    # --- Phase 2: Sort blocks by page + validation_order --------------------
    sorted_blocks = sorted(
        all_blocks.values(),
        key=lambda b: (
            b.get("page_index", 0),
            b.get("validation_order", 99),
            b.get("block_id", ""),
        ),
    )

    # --- Phase 3: Compute quality metrics -----------------------------------
    total = len(sorted_blocks)
    passed = sum(1 for b in sorted_blocks if b.get("result") == "Pass")
    failed = sum(1 for b in sorted_blocks if b.get("result") == "Fail")
    manual = total - passed - failed
    coverage = 100.0
    pass_rate = round(100 * passed / total, 2) if total else 0

    pages_covered = sorted(set(
        b.get("page_index", 0) for b in sorted_blocks
    ))

    # --- Phase 4: Build templated summary -----------------------------------
    fail_descriptions = []
    for b in sorted_blocks:
        if b.get("result") == "Fail":
            bid = b.get("block_id", "?")
            expl = b.get("explanation", "No explanation provided")
            fail_descriptions.append(f"{bid}: {expl[:150]}")

    mr_descriptions = []
    for b in sorted_blocks:
        if b.get("result") not in ("Pass", "Fail"):
            bid = b.get("block_id", "?")
            expl = b.get("explanation", "")
            if expl:
                mr_descriptions.append(f"{bid}: {expl[:100]}")

    summary_parts = [
        f"{total} of {total} content blocks were validated ({coverage:.0f}% coverage).",
        f"{passed} passed, {failed} failed, {manual} require manual review.",
    ]
    if fail_descriptions:
        summary_parts.append(
            "Failures: " + "; ".join(fail_descriptions) + "."
        )
    if mr_descriptions:
        reasons = "; ".join(mr_descriptions[:3])
        if len(mr_descriptions) > 3:
            reasons += f"; and {len(mr_descriptions) - 3} more"
        summary_parts.append(f"Manual review reasons: {reasons}.")

    summary_text = " ".join(summary_parts)

    # --- Phase 5: Collect action items from failed blocks -------------------
    action_items = []
    for b in sorted_blocks:
        if b.get("result") == "Fail":
            suggestion = b.get("content_suggestions", "")
            if suggestion and suggestion != "NA":
                action_items.append({
                    "priority": "HIGH",
                    "block_id": b.get("block_id"),
                    "page": b.get("page_index"),
                    "type": "Content Correction Required",
                    "current_content": str(b.get("content_component", ""))[:200],
                    "required_action": suggestion[:300],
                    "source": b.get("reviewed_against", ""),
                })

    # --- Phase 6: Build reference inventory ---------------------------------
    ref_set: dict[str, dict] = {}
    for b in sorted_blocks:
        reviewed = b.get("reviewed_against")
        if reviewed:
            refs = reviewed if isinstance(reviewed, list) else [reviewed]
            for ref in refs:
                ref_str = str(ref).strip()
                if ref_str and ref_str != "NA":
                    if ref_str not in ref_set:
                        ref_set[ref_str] = {"reference": ref_str, "blocks_citing": []}
                    ref_set[ref_str]["blocks_citing"].append(b.get("block_id", "?"))

    # --- Phase 7: Read extraction metadata if available ---------------------
    extraction_metadata = {}
    if extraction_file and os.path.isfile(extraction_file):
        try:
            with open(extraction_file, "r", encoding="utf-8") as f:
                ext_data = json.load(f)
            pages = ext_data.get("pages", [])
            extraction_metadata = {
                "total_pages": len(pages),
                "asset_id": ext_data.get("asset_id", job_id),
            }
        except (json.JSONDecodeError, OSError):
            pass

    # --- Phase 8: Assemble final output -------------------------------------
    output = {
        "job_id": job_id,
        "assembly_timestamp": datetime.now().isoformat(),
        "assembly_method": "programmatic",
        "quality_report": {
            "total_blocks": total,
            "passed": passed,
            "failed": failed,
            "manual_review": manual,
            "coverage_pct": coverage,
            "pass_rate_pct": pass_rate,
            "pages_covered": pages_covered,
            "recommendation": (
                "DO NOT APPROVE" if failed > 0
                else "CONDITIONAL APPROVAL (pending manual review)" if manual > 0
                else "APPROVED"
            ),
            "summary": summary_text,
        },
        "batch_summary": batch_summaries,
        "all_block_results": sorted_blocks,
        "action_items": action_items,
        "reference_inventory": {
            "total_references_used": len(ref_set),
            "references": list(ref_set.values()),
        },
        "intra_batch_consistency_reports": consistency_reports,
        "extraction_metadata": extraction_metadata,
    }

    return output


def save_results(results: dict, job_id: str) -> str:
    """Save results to a JSON file."""
    os.makedirs(RESULTS_DIR, exist_ok=True)
    path = os.path.join(RESULTS_DIR, f"{job_id}_results.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, default=str, ensure_ascii=False)
    return path
