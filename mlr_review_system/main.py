"""
MLR Review System — Main Entry Point

Usage:
    python main.py --asset "path/to/asset.pdf" [--requirements "specific requirements"]

Example:
    python main.py --asset "./data/assets/promo_material.pdf" \
                   --requirements "Check against ABPI Code" \
                   --review-docs "ABPI_Code.pdf"
"""

import argparse
import io
import logging
import os
import sys
import uuid
from datetime import datetime
from dotenv import load_dotenv

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '.env'))
load_dotenv()  # also check cwd

from agents.orchestrator import create_orchestrator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("mlr_review")


def ensure_data_dirs():
    """Create all required data directories."""
    dirs = [
        "./data/assets",
        "./data/references",
        "./data/approved",
        "./data/review_checks",
        "./data/results",
        "./data/sessions",
        "./data/indexes",
        "./data/temp",
        "./data/logs",
    ]
    for d in dirs:
        os.makedirs(d, exist_ok=True)

    log_handler = logging.FileHandler("./data/logs/mlr_review.log")
    log_handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
    logging.getLogger("mlr_review").addHandler(log_handler)


def build_review_prompt(
    asset_file: str,
    review_docs: list[str] | None = None,
    requirements: str | None = None,
) -> str:
    """Build the initial prompt for the orchestrator."""
    parts = []
    parts.append(f"Review the pharmaceutical asset: '{asset_file}'")
    parts.append(f"\nAsset path: {asset_file}")

    ref_dir = "./data/references"
    ref_files = [f for f in os.listdir(ref_dir) if os.path.isfile(os.path.join(ref_dir, f))] if os.path.exists(ref_dir) else []
    if ref_files:
        parts.append(f"\nAvailable reference documents ({len(ref_files)} files):")
        for f in sorted(ref_files):
            parts.append(f"  - {f}")
    else:
        parts.append("\nNo reference documents found in ./data/references/")

    approved_dir = "./data/approved"
    approved_files = [f for f in os.listdir(approved_dir) if os.path.isfile(os.path.join(approved_dir, f))] if os.path.exists(approved_dir) else []
    if approved_files:
        parts.append(f"\nApproved assets ({len(approved_files)} files):")
        for f in sorted(approved_files):
            parts.append(f"  - {f}")

    if review_docs:
        parts.append("\nReview check documents to apply:")
        for doc in review_docs:
            parts.append(f"  - {doc}")

    if requirements:
        parts.append(f"\nSpecific requirements: {requirements}")

    parts.append("\nBegin the review. Follow your structured spine strategy.")
    parts.append("Start by extracting content from the asset.")

    return "\n".join(parts)


def _run_annotation(job_id: str, asset_path: str) -> str | None:
    """Annotate the asset PDF with review findings. Returns output path or None."""
    from tools.annotation import annotate_pdf

    results_path = f"./data/results/{job_id}_results.json"
    blocks_path = f"./data/sessions/{job_id}/content_blocks.json"

    if not os.path.isfile(results_path):
        logger.warning(f"Skipping annotation: results file not found at {results_path}")
        return None
    if not os.path.isfile(blocks_path):
        logger.warning(f"Skipping annotation: content blocks not found at {blocks_path}")
        return None
    if not os.path.isfile(asset_path):
        logger.warning(f"Skipping annotation: asset PDF not found at {asset_path}")
        return None

    try:
        manifest = annotate_pdf(
            asset_path=asset_path,
            results_path=results_path,
            content_blocks_path=blocks_path,
        )
        logger.info(
            f"Annotation complete: {manifest.annotated}/{manifest.total_blocks} blocks placed, "
            f"{len(manifest.skipped_unlocated)} unlocated, "
            f"{len(manifest.skipped_no_result)} missing results"
        )
        return manifest.output_path
    except Exception as e:
        logger.error(f"Annotation failed (review results are still valid): {e}", exc_info=True)
        return None


def main():
    parser = argparse.ArgumentParser(description="MLR Review System")
    parser.add_argument("--asset", required=True, help="Path to asset file")
    parser.add_argument("--requirements", default=None, help="Specific review requirements")
    parser.add_argument("--review-docs", nargs="*", default=None, help="Review check document names")
    parser.add_argument("--region", default=None, help="AWS region for Bedrock")
    parser.add_argument("--resume", default=None, help="Job ID to resume from checkpoint")
    parser.add_argument("--skip-annotation", action="store_true",
                        help="Skip PDF annotation after review completes")
    args = parser.parse_args()

    ensure_data_dirs()

    job_id = args.resume or f"review-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"

    logger.info(f"Starting MLR review | Job: {job_id} | Asset: {args.asset}")

    orchestrator = create_orchestrator(job_id=job_id, region=args.region)

    if args.resume:
        prompt = (
            f"Resume the review for job '{job_id}'. "
            f"Load the progress checkpoint and continue from where we left off. "
            f"Check what has been completed and what remains."
        )
    else:
        prompt = build_review_prompt(
            asset_file=args.asset,
            review_docs=args.review_docs,
            requirements=args.requirements,
        )

    try:
        result = orchestrator(prompt)

        logger.info(f"Review completed | Job: {job_id}")
        logger.info(f"Stop reason: {result.stop_reason}")
        logger.info(f"Result saved to: ./data/results/{job_id}_results.json")

        # --- Annotate the asset PDF with review findings ---
        annotated_path = None
        if not args.skip_annotation:
            annotated_path = _run_annotation(job_id, args.asset)

        print("\n" + "=" * 60)
        print(f"MLR REVIEW COMPLETE - Job: {job_id}")
        print("=" * 60)
        print(f"Results:   ./data/results/{job_id}_results.json")
        print(f"Session:   ./data/sessions/{job_id}/")
        if annotated_path:
            print(f"Annotated: {annotated_path}")
        elif not args.skip_annotation:
            print("Annotated: skipped (missing artifacts)")

    except KeyboardInterrupt:
        logger.warning("Review interrupted by user. Progress has been saved.")
        print(f"\nReview interrupted. Resume with: python main.py --asset {args.asset} --resume {job_id}")
    except Exception as e:
        logger.error(f"Review failed: {e}", exc_info=True)
        print(f"\nReview failed: {e}")
        print(f"Resume with: python main.py --asset {args.asset} --resume {job_id}")
        sys.exit(1)


if __name__ == "__main__":
    main()
