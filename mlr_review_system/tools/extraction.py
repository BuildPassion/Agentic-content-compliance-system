"""Vision-based and text-based content extraction from pharma assets."""

import os
import json
import base64
from pathlib import Path
from typing import Optional

import pdfplumber
import fitz  # PyMuPDF — no poppler dependency
from PIL import Image

from models.asset import (
    AssetMetadata, ExtractedPage, PageRegion, OCRBlock,
    BoundingBox, AssetIngestionResult, RegionType
)
from config import IMAGE_DPI, TEMP_DIR, COMPLEXITY_THRESHOLD_FONT_SIZES, COMPLEXITY_THRESHOLD_GARBLED_RATIO


def assess_page_complexity(pdf_page) -> str:
    """Determine if a page needs vision extraction or text-only is sufficient.
    Returns: 'simple' or 'complex'

    A page is 'complex' if any of:
    - It contains tables (pdfplumber detects table structures)
    - It contains images/figures
    - The text contains potential superscript indicators (varied font sizes)
    - Text extraction confidence is low (many garbled characters)
    """
    tables = pdf_page.find_tables()
    images = pdf_page.images
    text = pdf_page.extract_text() or ""
    chars = pdf_page.chars

    has_tables = len(tables) > 0
    has_images = len(images) > 0

    font_sizes = set()
    for char in chars[:200]:
        if 'size' in char:
            font_sizes.add(round(char['size'], 1))
    has_varied_fonts = len(font_sizes) > COMPLEXITY_THRESHOLD_FONT_SIZES

    if text:
        non_alpha_ratio = sum(1 for c in text if not c.isalnum() and c not in ' .,;:!?()-\n') / max(len(text), 1)
        seems_garbled = non_alpha_ratio > COMPLEXITY_THRESHOLD_GARBLED_RATIO
    else:
        seems_garbled = True

    if has_tables or has_images or has_varied_fonts or seems_garbled:
        return "complex"
    return "simple"


def extract_page_text_only(pdf_page, page_index: int) -> ExtractedPage:
    """Extract content from a simple page using pdfplumber only."""
    text = pdf_page.extract_text() or ""
    words = pdf_page.extract_words()
    ocr_blocks = []
    for word in words:
        ocr_blocks.append(OCRBlock(
            text=word.get('text', ''),
            bounding_box=BoundingBox(
                x=float(word.get('x0', 0)),
                y=float(word.get('top', 0)),
                width=float(word.get('x1', 0)) - float(word.get('x0', 0)),
                height=float(word.get('bottom', 0)) - float(word.get('top', 0)),
            ),
            confidence=1.0,
            page_number=page_index,
        ))

    page_width = float(pdf_page.width)
    page_height = float(pdf_page.height)

    regions = [PageRegion(
        region_type=RegionType.BODY_TEXT,
        content=text,
        confidence=0.85,
    )]

    return ExtractedPage(
        page_index=page_index,
        width=page_width,
        height=page_height,
        regions=regions,
        raw_text=text,
        ocr_blocks=ocr_blocks,
        extraction_strategy="text_only_pdfplumber",
        extraction_confidence=0.85,
    )


def render_page_to_image(pdf_path: str, page_index: int, dpi: int = None, temp_dir: str = None) -> str:
    """Convert a single PDF page to a PNG image using PyMuPDF. Returns the image file path.
    page_index is 1-based to match pdfplumber convention.
    """
    dpi = dpi or IMAGE_DPI
    temp_dir = temp_dir or TEMP_DIR
    os.makedirs(temp_dir, exist_ok=True)

    doc = fitz.open(pdf_path)
    if page_index < 1 or page_index > len(doc):
        doc.close()
        raise ValueError(f"Page {page_index} out of range for {pdf_path} ({len(doc)} pages)")

    page = doc[page_index - 1]  # fitz uses 0-based indexing
    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat)

    img_path = os.path.join(temp_dir, f"page_{page_index}.png")
    pix.save(img_path)
    doc.close()
    return img_path


def image_to_base64(image_path: str) -> str:
    """Read an image file and return base64-encoded string."""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


# ---------------------------------------------------------------------------
# Image preparation for model vision (Strands ToolResult image blocks)
# ---------------------------------------------------------------------------

# Sonnet 4.6 max long edge; Opus 4.7 supports 2576 but we target Sonnet.
_MODEL_MAX_LONG_EDGE = 1568

def prepare_image_for_model(img_path: str, max_long_edge: int = _MODEL_MAX_LONG_EDGE) -> bytes:
    """Resize a page image to fit Claude's vision limits and return raw PNG bytes.

    If the image already fits within *max_long_edge* on both axes it is
    returned without re-encoding so quality is preserved.
    """
    img = Image.open(img_path)
    w, h = img.size

    if max(w, h) <= max_long_edge:
        with open(img_path, "rb") as f:
            return f.read()

    scale = max_long_edge / max(w, h)
    new_w, new_h = int(w * scale), int(h * scale)
    img = img.resize((new_w, new_h), Image.LANCZOS)

    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def tile_tall_image(img_path: str, max_long_edge: int = _MODEL_MAX_LONG_EDGE) -> list[bytes]:
    """Prepare a page image for the model, tiling only if genuinely tall.

    Normal pages (aspect ratio ≤ 2:1) are resized to fit within
    *max_long_edge* and returned as a single PNG.  Tall-scroll pages
    (aspect ratio > 2:1, e.g. infographics) are split into vertical tiles
    with 80 px overlap so content at tile boundaries is not lost.

    Returns a list of PNG byte buffers (length 1 for normal pages).
    """
    import io

    img = Image.open(img_path)
    w, h = img.size

    # Scale width to fit the model limit first
    if w > max_long_edge:
        scale = max_long_edge / w
        w, h = int(w * scale), int(h * scale)
        img = img.resize((w, h), Image.LANCZOS)

    # Normal page or only slightly exceeding the limit: scale down as one image.
    # Tiling is only worthwhile when there is substantial content that would
    # be lost by aggressive downscaling (aspect ratio > ~2:1).
    if h <= max_long_edge or h / max(w, 1) < 2.0:
        if h > max_long_edge:
            scale = max_long_edge / h
            w, h = int(w * scale), int(h * scale)
            img = img.resize((w, h), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return [buf.getvalue()]

    # Genuinely tall pages (infographics, long-scroll layouts) reach here.
    tile_height = max_long_edge
    overlap = 80
    tiles: list[bytes] = []
    y = 0
    while y < h:
        tile_bottom = min(y + tile_height, h)
        if tile_bottom - y < 120 and tiles:
            break
        tile = img.crop((0, y, w, tile_bottom))
        buf = io.BytesIO()
        tile.save(buf, format="PNG", optimize=True)
        tiles.append(buf.getvalue())
        if tile_bottom == h:
            break
        y += tile_height - overlap

    return tiles


def build_vision_extraction_prompt(page_index: int) -> str:
    """Build the prompt for vision-based content extraction."""
    return f"""You are extracting content from page {page_index} of a pharmaceutical asset.

Extract ALL content from this page with absolute fidelity. Your output must capture:

1. **Text content**: Every word, number, symbol exactly as written
2. **Superscripts**: Identify EVERY superscript character. Use <sup>X</sup> notation.
   - Numeric superscripts (1, 2, 3) = reference markers
   - Alphabetic superscripts (a, b, c) = footnote markers
   - Symbol superscripts (*, †, ‡, §, $) = footnote markers
   - CRITICAL: Read each superscript character individually. Do NOT merge '1,a' into '1a'.
3. **Tables**: Extract complete table structure — all headers (including units), all cells,
   all footnotes below the table, all symbols and their meanings
4. **Figures/Graphs**: Describe the figure, capture all labels, legends, axis titles,
   data points, annotations, captions, "Adapted from..." notes
5. **Footnotes**: All footnotes on the page, with their marker symbols
6. **Headers/Footers**: Page headers, footers, disclaimers
7. **Safety information / Prescribing information**: If present, capture it

For EACH piece of content, identify its type (text, table, figure, footnote, header, etc.).

Be EXHAUSTIVE. Missing any content component is the worst possible error.
Output as structured JSON."""


def extract_asset(asset_path: str, temp_dir: str = None) -> AssetIngestionResult:
    """Main extraction function. Processes an asset file and returns structured content."""
    temp_dir = temp_dir or TEMP_DIR
    file_name = os.path.basename(asset_path)
    file_format = Path(asset_path).suffix.lower().lstrip('.')
    file_size = os.path.getsize(asset_path)

    errors = []
    pages = []

    if file_format == "pdf":
        with pdfplumber.open(asset_path) as pdf:
            total_pages = len(pdf.pages)
            metadata = AssetMetadata(
                asset_id=Path(asset_path).stem,
                file_name=file_name,
                file_path=asset_path,
                file_format=file_format,
                total_pages=total_pages,
                file_size_bytes=file_size,
                width_points=float(pdf.pages[0].width) if pdf.pages else None,
                height_points=float(pdf.pages[0].height) if pdf.pages else None,
            )

            for i, pdf_page in enumerate(pdf.pages):
                page_index = i + 1
                complexity = assess_page_complexity(pdf_page)

                if complexity == "simple":
                    try:
                        page = extract_page_text_only(pdf_page, page_index)
                        pages.append(page)
                    except Exception as e:
                        errors.append(f"Page {page_index} text extraction failed: {str(e)}")
                        pages.append(ExtractedPage(
                            page_index=page_index, width=0, height=0,
                            extraction_strategy="failed", extraction_confidence=0.0,
                        ))
                else:
                    try:
                        text_page = extract_page_text_only(pdf_page, page_index)
                        text_page.extraction_strategy = "pending_vision"
                        text_page.extraction_confidence = 0.5
                        pages.append(text_page)
                    except Exception as e:
                        errors.append(f"Page {page_index} pdfplumber failed: {str(e)}")
                        pages.append(ExtractedPage(
                            page_index=page_index, width=0, height=0,
                            extraction_strategy="failed", extraction_confidence=0.0,
                        ))

    elif file_format in ("pptx", "ppt"):
        from pptx import Presentation
        prs = Presentation(asset_path)
        total_pages = len(prs.slides)
        metadata = AssetMetadata(
            asset_id=Path(asset_path).stem,
            file_name=file_name,
            file_path=asset_path,
            file_format=file_format,
            total_pages=total_pages,
            file_size_bytes=file_size,
        )
        for i in range(total_pages):
            pages.append(ExtractedPage(
                page_index=i + 1, width=0, height=0,
                extraction_strategy="pending_vision", extraction_confidence=0.0,
            ))

    elif file_format in ("png", "jpg", "jpeg", "tiff"):
        metadata = AssetMetadata(
            asset_id=Path(asset_path).stem,
            file_name=file_name,
            file_path=asset_path,
            file_format=file_format,
            total_pages=1,
            file_size_bytes=file_size,
        )
        pages.append(ExtractedPage(
            page_index=1, width=0, height=0,
            extraction_strategy="pending_vision", extraction_confidence=0.0,
        ))

    else:
        raise ValueError(f"Unsupported file format: {file_format}")

    return AssetIngestionResult(metadata=metadata, pages=pages, errors=errors)
