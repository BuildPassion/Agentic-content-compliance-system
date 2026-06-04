"""Thin Strands @tool adapter layer. Wraps pure Python implementations."""

import json
import logging
import os
from strands import tool
from config import REFERENCES_DIR

logger = logging.getLogger("mlr_review")


@tool
def write_file(file_path: str, content: str) -> str:
    """Write content to a file. Creates parent directories if needed.
    
    Args:
        file_path: Path to the file to write
        content: Content to write to the file
    """
    os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content)
    return json.dumps({"status": "success", "path": file_path, "bytes_written": len(content)})


@tool
def read_file(file_path: str) -> str:
    """Read content from a file. If the path is a directory, returns a listing of its contents instead.
    
    Args:
        file_path: Path to the file to read
    """
    if not os.path.exists(file_path):
        return json.dumps({"error": f"File not found: {file_path}"})
    if os.path.isdir(file_path):
        entries = []
        for entry in sorted(os.listdir(file_path)):
            full = os.path.join(file_path, entry)
            kind = "dir" if os.path.isdir(full) else "file"
            entries.append({"name": entry, "type": kind, "path": full})
        return json.dumps({
            "note": "Path is a directory, not a file. Listing contents instead.",
            "directory": file_path,
            "entries": entries,
            "count": len(entries),
        }, indent=2)
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()
    return content


@tool
def extract_asset_text(asset_path: str) -> str:
    """Extract text and OCR data from a pharma asset file using pdfplumber.
    For simple pages this gives usable text. Complex pages are flagged for vision extraction.
    
    Args:
        asset_path: Path to the asset file (PDF, PPTX, image)
    """
    from tools.extraction import extract_asset
    result = extract_asset(asset_path)

    complex_pages = [p.page_index for p in result.pages
                     if p.extraction_strategy == "pending_vision"]

    summary = {
        "asset_id": result.metadata.asset_id,
        "total_pages": result.metadata.total_pages,
        "simple_pages_extracted": len([p for p in result.pages
                                       if p.extraction_strategy == "text_only_pdfplumber"]),
        "complex_pages_needing_vision": complex_pages,
        "errors": result.errors,
        "extraction_data": result.model_dump(),
    }
    return json.dumps(summary, indent=2, default=str)


@tool
def extract_pages_vision(asset_path: str, page_numbers: str) -> dict:
    """Extract content from specific asset pages using vision (Claude sees the
    rendered page image).  Use for complex pages with tables, figures,
    superscripts, or mixed layouts.

    Args:
        asset_path: Path to the asset file
        page_numbers: Comma-separated page numbers, e.g. '3,5,7'
    """
    from tools.extraction import (
        render_page_to_image,
        build_vision_extraction_prompt,
        prepare_image_for_model,
        tile_tall_image,
    )

    page_list: list[int] = []
    for part in page_numbers.split(","):
        part = part.strip()
        if "-" in part:
            start, end = part.split("-")
            page_list.extend(range(int(start), int(end) + 1))
        else:
            page_list.append(int(part))

    content_blocks: list[dict] = []
    errors: list[str] = []

    for page_num in page_list:
        try:
            img_path = render_page_to_image(asset_path, page_num)
            tiles = tile_tall_image(img_path)
            prompt = build_vision_extraction_prompt(page_num)

            if len(tiles) == 1:
                content_blocks.append({
                    "image": {
                        "format": "png",
                        "source": {"bytes": tiles[0]},
                    }
                })
                content_blocks.append({"text": prompt})
            else:
                for idx, tile_bytes in enumerate(tiles, 1):
                    content_blocks.append({
                        "image": {
                            "format": "png",
                            "source": {"bytes": tile_bytes},
                        }
                    })
                    content_blocks.append({
                        "text": (
                            f"[Page {page_num}, tile {idx}/{len(tiles)}] "
                            "This is a vertical section of a tall page. "
                            "Extract all content visible in this tile.\n\n"
                            + (prompt if idx == 1 else
                               "Continue extracting content from this section of the same page. "
                               "Merge with content from previous tiles — do NOT duplicate.")
                        ),
                    })
        except Exception as e:
            errors.append(f"Page {page_num}: {e}")

    if not content_blocks:
        return json.dumps({
            "status": "error",
            "pages_failed": len(errors),
            "errors": errors,
        })

    if errors:
        content_blocks.append({
            "text": f"[WARNING] Some pages failed to render: {'; '.join(errors)}"
        })

    return {
        "status": "success",
        "content": content_blocks,
    }


@tool
def search_reference(reference_file: str, search_terms: str) -> str:
    """Search a reference document for specific terms using full-text search.
    
    Args:
        reference_file: Exact file name of the reference document
        search_terms: Comma-separated search terms, e.g. 'response rate, ORR, efficacy, 77%'
    """
    from tools.reference_search import search_reference_impl
    terms = [t.strip() for t in search_terms.split(",") if t.strip()]
    result = search_reference_impl(reference_file, terms)
    return result.model_dump_json(indent=2)


@tool
def read_reference_page(reference_file: str, page_number: int, query: str) -> dict:
    """Read a specific page of a reference document using vision (the model sees
    the rendered page image).  Use for deep reading of tables, figures, and
    data that text search cannot reliably capture.

    Args:
        reference_file: Exact file name of the reference document
        page_number: Page number to read (1-indexed)
        query: What specific information to look for on this page
    """
    from tools.reference_reader import read_reference_page_impl
    result = read_reference_page_impl(reference_file, page_number, query)
    if "error" in result:
        return json.dumps(result)

    return {
        "status": "success",
        "content": [
            {
                "image": {
                    "format": "png",
                    "source": {"bytes": result["image_bytes"]},
                }
            },
            {
                "text": (
                    f"[Reference: {result['reference_file']}, page {result['page_number']}]\n\n"
                    f"{result['prompt']}"
                ),
            },
        ],
    }


@tool
def list_available_references() -> str:
    """List all available reference documents in the repository."""
    from tools.reference_resolver import list_reference_files
    files = list_reference_files()
    return json.dumps({"reference_files": files, "count": len(files)}, indent=2)


@tool
def resolve_references(citations: str) -> str:
    """Resolve reference citations from the asset to actual file names in the repository.
    
    Args:
        citations: JSON string of citation texts, e.g. '["Smith 2024.pdf", "ref_1.pdf"]'
    """
    from tools.reference_resolver import resolve_reference_impl, list_reference_files
    citation_list = json.loads(citations)
    available = list_reference_files()
    results = []
    for citation in citation_list:
        resolved = resolve_reference_impl(citation, available)
        results.append(resolved.model_dump())
    return json.dumps(results, indent=2)


@tool
def exhaustive_reference_scan(reference_file: str, query: str, already_checked_pages: str) -> str:
    """Scan ALL unchecked pages of a reference document for information.
    Use when targeted search didn't find sufficient evidence.
    
    Args:
        reference_file: Exact file name of the reference document
        query: What information to look for
        already_checked_pages: Comma-separated page numbers already checked
    """
    import pdfplumber

    checked = set()
    for p in already_checked_pages.split(","):
        p = p.strip()
        if p:
            checked.add(int(p))

    ref_path = os.path.join(REFERENCES_DIR, reference_file)
    if not os.path.exists(ref_path):
        return json.dumps({"error": f"File not found: {reference_file}"})

    with pdfplumber.open(ref_path) as pdf:
        total_pages = len(pdf.pages)
        unchecked_pages = [i + 1 for i in range(total_pages) if (i + 1) not in checked]

    return json.dumps({
        "reference_file": reference_file,
        "total_pages": total_pages,
        "already_checked": sorted(checked),
        "unchecked_pages": unchecked_pages,
        "unchecked_count": len(unchecked_pages),
    }, indent=2)


@tool
def check_approved_assets(content_text: str) -> str:
    """Check if content has been previously approved in other assets.
    
    Args:
        content_text: The verbatim content to search for in approved assets
    """
    from tools.approved_assets import check_approved_impl
    result = check_approved_impl(content_text)
    return json.dumps(result, indent=2)


@tool
def save_progress(job_id: str, stage: str, data: str) -> str:
    """Save a progress checkpoint so the review can be resumed if interrupted.
    
    Args:
        job_id: The review job identifier
        stage: Current stage name
        data: JSON string of the data to checkpoint
    """
    from tools.progress import save_progress_impl
    data_dict = json.loads(data)
    path = save_progress_impl(job_id, stage, data_dict)
    return json.dumps({"saved": True, "path": path})


@tool
def load_progress(job_id: str) -> str:
    """Load the latest progress checkpoint for a review job.
    
    Args:
        job_id: The review job identifier
    """
    from tools.progress import load_progress_impl
    result = load_progress_impl(job_id)
    if result is None:
        return json.dumps({"found": False})
    return json.dumps({"found": True, "checkpoint": result}, indent=2)


@tool
def assemble_final_results(validation_results_json: str, job_id: str) -> str:
    """Assemble all validation results into the final output format.
    
    Args:
        validation_results_json: JSON string of all validation result objects
        job_id: The review job identifier for saving results
    """
    from tools.result_assembly import save_results

    results = json.loads(validation_results_json)
    output = {
        "results": results,
        "job_id": job_id,
        "status": "assembled",
    }

    path = save_results(output, job_id)
    return json.dumps({"saved_to": path, "total_results": len(results)}, indent=2)


# ---------------------------------------------------------------------------
# Dependency-aware validation batching
# ---------------------------------------------------------------------------

@tool
def create_validation_batches(blocks_file: str, job_id: str) -> str:
    """Read content blocks with dependency metadata and create optimally-grouped
    validation batch files.  Blocks that depend on each other are placed in the
    same batch, ordered so dependencies are validated first.

    Args:
        blocks_file: Path to content_blocks.json or blocks_with_approval.json
        job_id: Review job ID for naming batch files
    """
    abs_blocks = os.path.abspath(blocks_file)
    batches_dir = os.path.abspath(f"./data/sessions/{job_id}/batches")
    os.makedirs(batches_dir, exist_ok=True)

    with open(abs_blocks, "r", encoding="utf-8") as f:
        data = json.load(f)
    blocks = data.get("blocks", [])
    reference_map = data.get("reference_map", {})

    # --- Phase 1: group by validation_group ---------------------------------
    groups: dict[str, list[dict]] = {}
    for b in blocks:
        group = b.get("validation_group", f"page{b.get('page_index', 0)}_content")
        groups.setdefault(group, []).append(b)

    # --- Phase 2: merge tiny groups, split oversized groups -----------------
    MAX_BATCH = 10
    MIN_BATCH = 2

    merged_batches: list[list[dict]] = []
    small_pool: list[dict] = []

    for group_name in sorted(groups.keys()):
        group_blocks = groups[group_name]

        if len(group_blocks) > MAX_BATCH:
            # Split but never break a depends_on pair
            dep_ids = set()
            for b in group_blocks:
                dep_ids.update(b.get("depends_on", []))
                dep_ids.update(b.get("depended_on_by", []))

            if dep_ids:
                merged_batches.append(group_blocks)
            else:
                for i in range(0, len(group_blocks), MAX_BATCH):
                    merged_batches.append(group_blocks[i:i + MAX_BATCH])
        elif len(group_blocks) < MIN_BATCH:
            small_pool.extend(group_blocks)
        else:
            merged_batches.append(group_blocks)

    if small_pool:
        for i in range(0, len(small_pool), MAX_BATCH):
            merged_batches.append(small_pool[i:i + MAX_BATCH])

    # --- Phase 3: sort within each batch by validation_order ----------------
    for batch in merged_batches:
        batch.sort(key=lambda b: b.get("validation_order", 2))

    # --- Phase 4: write batch files -----------------------------------------
    batch_paths: list[str] = []
    batch_summary: list[dict] = []

    for idx, batch_blocks in enumerate(merged_batches):
        batch_id = f"batch_{idx}"
        batch_file = os.path.join(batches_dir, f"{batch_id}.json")

        block_types = {b.get("block_type", "text") for b in batch_blocks}
        has_deps = any(b.get("depends_on") or b.get("depended_on_by") for b in batch_blocks)

        batch_data = {
            "batch_id": batch_id,
            "validation_instructions": {
                "validate_in_order": has_deps,
                "order_rationale": (
                    "Blocks are ordered by validation_order — footnotes/definitions "
                    "first, then data, then summaries. Validate sequentially and use "
                    "earlier results to inform later judgments."
                    if has_deps else
                    "No intra-batch dependencies. Blocks may be validated in any order."
                ),
                "intra_batch_consistency_check": True,
            },
            "blocks": batch_blocks,
            "reference_map": reference_map,
        }

        with open(batch_file, "w", encoding="utf-8") as f:
            json.dump(batch_data, f, indent=2, ensure_ascii=False)

        batch_paths.append(os.path.abspath(batch_file))
        batch_summary.append({
            "batch_id": batch_id,
            "path": os.path.abspath(batch_file),
            "block_count": len(batch_blocks),
            "block_ids": [b["block_id"] for b in batch_blocks],
            "block_types": sorted(block_types),
            "has_dependencies": has_deps,
        })
        logger.info(
            f"Batch {batch_id}: {len(batch_blocks)} blocks, "
            f"types={sorted(block_types)}, deps={has_deps}"
        )

    return json.dumps({
        "status": "success",
        "total_batches": len(merged_batches),
        "total_blocks_batched": sum(len(b) for b in merged_batches),
        "batches": batch_summary,
    }, indent=2)
