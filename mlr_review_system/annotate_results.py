"""Standalone script to annotate a reviewed asset PDF with review results.

Completely independent of the agentic pipeline — runs after the review
is complete, reading the already-produced artifacts.

Usage:
    python annotate_results.py --job-id EXAMPLE001

    # Or with explicit paths:
    python annotate_results.py \
        --asset data/assets/asset.pdf \
        --results data/results/EXAMPLE001_results.json \
        --blocks data/sessions/EXAMPLE001/content_blocks.json \
        --output data/results/EXAMPLE001_annotated.pdf
"""

import argparse
import os
import sys
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("mlr_review")


def find_asset_pdf(assets_dir: str) -> str | None:
    """Find the first PDF in the assets directory."""
    if not os.path.exists(assets_dir):
        return None
    for f in os.listdir(assets_dir):
        if f.lower().endswith(".pdf"):
            return os.path.join(assets_dir, f)
    return None


def main():
    parser = argparse.ArgumentParser(
        description="Annotate a reviewed asset PDF with review results"
    )
    parser.add_argument("--job-id", help="Job ID to look up files automatically")
    parser.add_argument("--asset", help="Path to the original asset PDF")
    parser.add_argument("--results", help="Path to the review results JSON")
    parser.add_argument("--blocks", help="Path to the content blocks JSON")
    parser.add_argument("--output", help="Output path for annotated PDF")
    args = parser.parse_args()

    if args.job_id:
        job_id = args.job_id
        asset_path = args.asset or find_asset_pdf("data/assets")
        results_path = args.results or f"data/results/{job_id}_results.json"
        blocks_path = args.blocks or f"data/sessions/{job_id}/content_blocks.json"
        output_path = args.output
    elif args.asset and args.results and args.blocks:
        asset_path = args.asset
        results_path = args.results
        blocks_path = args.blocks
        output_path = args.output
    else:
        parser.error("Provide either --job-id or all of --asset, --results, --blocks")
        return

    for label, path in [("Asset", asset_path), ("Results", results_path), ("Blocks", blocks_path)]:
        if not path or not os.path.exists(path):
            logger.error(f"{label} file not found: {path}")
            sys.exit(1)

    logger.info(f"Asset:   {asset_path}")
    logger.info(f"Results: {results_path}")
    logger.info(f"Blocks:  {blocks_path}")

    from tools.annotation import annotate_pdf

    manifest = annotate_pdf(
        asset_path=asset_path,
        results_path=results_path,
        content_blocks_path=blocks_path,
        output_path=output_path,
    )

    print(f"\n{'=' * 60}")
    print(f"ANNOTATION REPORT")
    print(f"{'=' * 60}")
    print(f"Annotated PDF: {manifest.output_path}")
    print(f"Total blocks:  {manifest.total_blocks}")
    print(f"Annotated:     {manifest.annotated}")

    if manifest.fallback_placed:
        print(f"\nFALLBACK-PLACED BLOCKS ({len(manifest.fallback_placed)}):")
        for bid in manifest.fallback_placed:
            print(f"  - {bid}: placed at page top (exact location not determined)")

    if manifest.skipped_no_result:
        print(f"\nMISSING RESULTS ({len(manifest.skipped_no_result)}):")
        for bid in manifest.skipped_no_result:
            print(f"  - {bid}: no review result found in results file")

    if manifest.warnings:
        print(f"\nWARNINGS ({len(manifest.warnings)}):")
        for w in manifest.warnings:
            print(f"  - {w}")

    if manifest.is_complete:
        print(f"\nSTATUS: COMPLETE — all {manifest.total_blocks} blocks annotated, no issues detected")
    else:
        total_gaps = len(manifest.skipped_no_result)
        parts = []
        if total_gaps:
            parts.append(f"{total_gaps} blocks NOT annotated")
        if manifest.fallback_placed:
            parts.append(f"{len(manifest.fallback_placed)} placed at page top (fallback)")
        if manifest.warnings:
            parts.append(f"{len(manifest.warnings)} warnings")
        print(f"\nSTATUS: {'COMPLETE' if not total_gaps else 'INCOMPLETE'} — {', '.join(parts)}")
        if total_gaps or manifest.warnings:
            print(f"Review the manifest: {manifest.output_path.replace('.pdf', '_manifest.json')}")

    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
