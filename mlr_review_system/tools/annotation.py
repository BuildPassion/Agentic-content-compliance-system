"""Annotate a PDF asset with review results as drop-in comment annotations.

Reads the already-produced review results JSON and the original asset PDF,
then generates an annotated copy with comment icons placed at each
content block's location.

Each comment contains the review verdict, evidence, and finding details.
Blocks that cannot be precisely located (e.g. visuals whose content is a
description rather than renderable text) are placed at the top of their
page as fallback annotations so no findings are lost.
"""

import fitz
import json
import os
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime
from tools.page_structure import analyze_page, validate_locations, BlockLocation

logger = logging.getLogger("mlr_review")

VERDICT_COLORS = {
    "PASS": (0.18, 0.60, 0.18),         # green
    "FAIL": (0.85, 0.15, 0.15),         # red
    "MANUAL_REVIEW": (0.85, 0.60, 0.10), # amber
}

VERDICT_ICONS = {
    "PASS": "Check",
    "FAIL": "CrossHairs",
    "MANUAL_REVIEW": "Help",
}


def _format_comment_text(result: dict) -> str:
    """Format a validation result into readable comment text."""
    block_id = result.get("block_id", "?")
    verdict = result.get("verdict") or result.get("result") or "UNKNOWN"
    content_component = result.get("content_component") or result.get("content_summary") or ""
    notes = result.get("notes") or ""

    lines = []
    lines.append(f"[{verdict.upper()}] {block_id}")
    if content_component:
        lines.append(f"Content: {content_component[:200]}")
    lines.append("")

    if notes:
        lines.append(f"Finding: {notes[:500]}")

    reviewed_against = result.get("reviewed_against")
    if reviewed_against:
        refs = ", ".join(str(r) for r in reviewed_against)
        lines.append(f"Reviewed against: {refs[:300]}")

    failure_detail = result.get("failure_detail")
    if isinstance(failure_detail, dict):
        lines.append("")
        claim = failure_detail.get("claim") or failure_detail.get("claim_in_asset") or ""
        if claim:
            lines.append(f"Claim: {claim[:200]}")
        correct = failure_detail.get("correct_value") or ""
        if correct:
            lines.append(f"Correct value: {correct}")
        calc = failure_detail.get("calculation") or ""
        if calc:
            lines.append(f"Calculation: {calc[:200]}")
        source = failure_detail.get("source_evidence") or ""
        if source:
            lines.append(f"Source evidence: {source[:400]}")
        correction = failure_detail.get("correction_required") or ""
        if correction:
            lines.append(f"Correction required: {correction[:300]}")

    key_data = result.get("key_data_points")
    if isinstance(key_data, dict):
        lines.append("")
        for point, status in key_data.items():
            lines.append(f"  {point}: {status}")

    footnote_results = result.get("footnote_results")
    if isinstance(footnote_results, dict):
        lines.append("")
        for fn, status in footnote_results.items():
            lines.append(f"  {fn}: {status[:150]}")

    panel_results = result.get("panel_results")
    if isinstance(panel_results, dict):
        lines.append("")
        for panel, status in panel_results.items():
            lines.append(f"  {panel}: {status[:150]}")

    return "\n".join(lines)


def _normalize_verdict(verdict_str: str) -> str:
    """Normalize verdict strings to standard keys."""
    v = verdict_str.upper().replace(" ", "_")
    if v in VERDICT_COLORS:
        return v
    if "PASS" in v:
        return "PASS"
    if "FAIL" in v:
        return "FAIL"
    return "MANUAL_REVIEW"


@dataclass
class AnnotationManifest:
    """Complete audit trail of what was annotated and what was missed."""
    asset_path: str
    output_path: str
    total_blocks: int = 0
    annotated: int = 0
    fallback_placed: list[str] = field(default_factory=list)
    skipped_unlocated: list[str] = field(default_factory=list)
    skipped_no_result: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    block_placements: list[dict] = field(default_factory=list)

    @property
    def is_complete(self) -> bool:
        return (not self.skipped_unlocated
                and not self.skipped_no_result
                and not self.warnings)


def annotate_pdf(
    asset_path: str,
    results_path: str,
    content_blocks_path: str,
    output_path: str | None = None,
) -> AnnotationManifest:
    """Generate an annotated PDF with review result comments.
    
    Args:
        asset_path: Path to the original asset PDF
        results_path: Path to the review results JSON (e.g. <job_id>_results.json)
        content_blocks_path: Path to content_blocks.json (for block locations)
        output_path: Where to save the annotated PDF. Defaults to
                     {asset_name}_annotated.pdf in the results directory.
    
    Returns:
        AnnotationManifest with full audit trail of placements and gaps.
    """
    with open(results_path, "r", encoding="utf-8") as f:
        results_data = json.load(f)

    with open(content_blocks_path, "r", encoding="utf-8") as f:
        blocks_data = json.load(f)

    results_list = (
        results_data.get("results")
        or results_data.get("block_results")
        or results_data.get("all_block_results")
        or []
    )
    content_blocks = blocks_data.get("blocks", [])

    # Normalise block fields so analyze_page (which expects "page" and "content") works
    for block in content_blocks:
        if "page" not in block and "page_index" in block:
            block["page"] = block["page_index"]
        if "content" not in block and "content_verbatim" in block:
            block["content"] = block["content_verbatim"]
        if "type" not in block and "block_type" in block:
            block["type"] = block["block_type"]

    results_by_id = {r["block_id"]: r for r in results_list if "block_id" in r}

    pages_needed = set()
    for block in content_blocks:
        pages_needed.add(block.get("page", 1))

    page_structures = {}
    for page_num in pages_needed:
        page_structures[page_num] = analyze_page(
            asset_path, content_blocks, page_num
        )

    if not output_path:
        results_dir = os.path.dirname(results_path)
        asset_stem = os.path.splitext(os.path.basename(asset_path))[0]
        output_path = os.path.join(results_dir, f"{asset_stem}_annotated.pdf")

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    manifest = AnnotationManifest(
        asset_path=asset_path,
        output_path=output_path,
        total_blocks=len(content_blocks),
    )

    # Run placement validation
    for page_num, structure in page_structures.items():
        placement_warnings = validate_locations(structure)
        manifest.warnings.extend(placement_warnings)

    doc = fitz.open(asset_path)

    # Annotation icon height in PDF points. When multiple annotations
    # target the same area, each subsequent one is nudged down by this
    # amount so they don't stack on top of each other.
    ICON_STEP = 20

    FALLBACK_TOP_MARGIN = 15
    FALLBACK_RIGHT_INSET = 30

    for page_num, structure in page_structures.items():
        page = doc[page_num - 1]
        page_width = page.rect.width

        placed: list[tuple[float, float]] = []
        fallback_offset = 0

        for loc in structure.block_locations:
            result = results_by_id.get(loc.block_id)
            if not result:
                manifest.skipped_no_result.append(loc.block_id)
                logger.warning(f"NO RESULT: {loc.block_id} — no review data found")
                continue

            verdict = _normalize_verdict(
                result.get("verdict") or result.get("result") or ""
            )
            color = VERDICT_COLORS.get(verdict, (0.5, 0.5, 0.5))
            comment_text = _format_comment_text(result)

            is_fallback = loc.method == "unlocated"

            if is_fallback:
                margin_x = page_width - FALLBACK_RIGHT_INSET
                anchor_y = FALLBACK_TOP_MARGIN + (fallback_offset * ICON_STEP)
                fallback_offset += 1
                icon = "Note"
                comment_text = f"[PAGE-LEVEL — exact location not determined]\n\n{comment_text}"
                logger.info(
                    f"FALLBACK: {loc.block_id} placed at page top (page {page_num})"
                )
            else:
                margin_x = min(loc.x1 + 8, page_width - 25)
                anchor_y = loc.y0
                icon = VERDICT_ICONS.get(verdict, "Note")

            for px, py in placed:
                if abs(margin_x - px) < 30 and abs(anchor_y - py) < ICON_STEP:
                    anchor_y = py + ICON_STEP

            point = fitz.Point(margin_x, anchor_y)
            placed.append((margin_x, anchor_y))

            annot = page.add_text_annot(point, comment_text)
            annot.set_colors(stroke=color)
            annot.set_info(
                title=f"{loc.block_id} [{verdict}]",
                subject=result.get("content_summary", ""),
                creationDate=datetime.now().strftime("D:%Y%m%d%H%M%S"),
            )
            annot.set_name(icon)
            annot.update()

            manifest.annotated += 1
            search_method = "page_top_fallback" if is_fallback else loc.method
            manifest.block_placements.append({
                "block_id": loc.block_id,
                "verdict": verdict,
                "page": loc.page_num,
                "x": round(margin_x, 1),
                "y": round(anchor_y, 1),
                "search_method": search_method,
            })
            if is_fallback:
                manifest.fallback_placed.append(loc.block_id)

    doc.save(output_path)
    doc.close()

    # Write the manifest JSON alongside the annotated PDF
    manifest_path = output_path.replace(".pdf", "_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(asdict(manifest), f, indent=2)

    logger.info(
        f"Annotated PDF saved: {output_path} "
        f"({manifest.annotated} annotations, "
        f"{len(manifest.fallback_placed)} fallback-placed, "
        f"{len(manifest.skipped_no_result)} missing results)"
    )

    return manifest
