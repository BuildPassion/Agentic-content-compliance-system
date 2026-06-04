"""Vision-based deep reading of specific reference document pages."""

import os
from pathlib import Path
import fitz  # PyMuPDF — no poppler dependency
from config import REFERENCES_DIR, TEMP_DIR, IMAGE_DPI

REFERENCE_DPI = 150


def _render_reference_page(reference_file: str, page_number: int) -> str:
    """Render a single reference page to a PNG file. Returns the image path."""
    ref_path = os.path.join(REFERENCES_DIR, reference_file)
    if not os.path.exists(ref_path):
        raise FileNotFoundError(f"Reference file not found: {ref_path}")

    os.makedirs(TEMP_DIR, exist_ok=True)

    doc = fitz.open(ref_path)
    try:
        if page_number < 1 or page_number > len(doc):
            raise ValueError(f"Page {page_number} out of range for {reference_file} ({len(doc)} pages)")

        page = doc[page_number - 1]
        zoom = REFERENCE_DPI / 72.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat)

        img_path = os.path.join(TEMP_DIR, f"ref_{Path(reference_file).stem}_p{page_number}.png")
        pix.save(img_path)
        return img_path
    finally:
        doc.close()


def read_reference_page_impl(reference_file: str, page_number: int, query: str) -> dict:
    """Render a reference page and return image bytes + prompt for vision reading.

    Returns a dict with ``image_bytes``, ``prompt``, ``reference_file``,
    ``page_number``.  The raw bytes (not base64) are suitable for direct use
    in a Strands ``ToolResultContent`` image block.
    """
    from tools.extraction import prepare_image_for_model

    img_path = _render_reference_page(reference_file, page_number)
    image_bytes = prepare_image_for_model(img_path)

    prompt = (
        f"You are reading page {page_number} of the reference document '{reference_file}'.\n\n"
        f"QUERY: {query}\n\n"
        "Read this page thoroughly and extract ALL information that could be relevant to the query.\n"
        "Include:\n"
        "- Exact text passages (verbatim quotes for citations)\n"
        "- Table data (with headers, units, exact values — no rounding)\n"
        "- Figure/graph data points\n"
        "- Footnotes and their symbols\n"
        "- Any contextual information that helps interpret the data\n\n"
        "Be EXHAUSTIVE. The risk of missing relevant information is very high.\n"
        "If a piece of information MIGHT be relevant, include it.\n\n"
        "For each piece of information, note its location on the page "
        "(paragraph, table, figure, etc.)."
    )

    return {
        "image_bytes": image_bytes,
        "prompt": prompt,
        "reference_file": reference_file,
        "page_number": page_number,
    }


def read_multiple_pages_impl(reference_file: str, page_numbers: list[int],
                             query: str) -> list[dict]:
    """Prepare multiple pages for vision reading."""
    results = []
    for page_num in page_numbers:
        try:
            result = read_reference_page_impl(reference_file, page_num, query)
            results.append(result)
        except Exception as e:
            results.append({
                "error": str(e),
                "reference_file": reference_file,
                "page_number": page_num,
            })
    return results
