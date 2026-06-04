"""Precise page structure analysis using PyMuPDF.

Extracts spatial coordinates for content blocks from the PDF's own internal
representation — no model inference involved. All coordinates come from the
PDF renderer's glyph positioning data via fitz.Page.search_for().
"""

import re
import fitz
from dataclasses import dataclass, field


@dataclass
class BlockLocation:
    block_id: str
    page_num: int
    x0: float
    y0: float
    x1: float
    y1: float
    method: str

    @property
    def rect(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass
class PageStructure:
    page_num: int
    width: float
    height: float
    block_locations: list[BlockLocation] = field(default_factory=list)


def _deduplicate_rects(rects: list[fitz.Rect], tolerance: float = 5.0) -> list[fitz.Rect]:
    """PDFs with layered text produce duplicate hits. Keep unique positions."""
    if not rects:
        return []
    unique = [rects[0]]
    for r in rects[1:]:
        if not any(
            abs(r.x0 - u.x0) < tolerance and abs(r.y0 - u.y0) < tolerance
            for u in unique
        ):
            unique.append(r)
    return unique


VISUAL_BLOCK_TYPES = frozenset({
    "infographic", "graph", "image", "km_plot", "figure_chart",
    "figure", "table", "table_ae", "table_discontinuation",
})


def _extract_sub_element_phrases(sub_elements: list[dict]) -> list[str]:
    """Pull searchable text from sub_elements that likely exists in the PDF.

    Axis labels, series names, panel headings, section labels, and cell
    values are rendered as real text on the page — unlike the parent
    content_verbatim which is an LLM-generated description.
    """
    phrases = []
    for elem in sub_elements:
        for key in ("label", "heading", "name", "text", "body_text",
                     "content", "bold_text"):
            val = elem.get(key, "")
            if not val or not isinstance(val, str):
                continue
            val = val.strip()
            if len(val) < 4:
                continue
            phrases.append(val)
            words = val.split()
            if len(words) > 6:
                phrases.append(" ".join(words[:6]))
            if len(words) > 4:
                phrases.append(" ".join(words[:4]))

        if elem.get("n"):
            phrases.append(str(elem["n"]))

    return phrases


def _build_search_phrases(
    content: str,
    block_type: str,
    sub_elements: list[dict] | None = None,
) -> list[str]:
    """Derive search phrases from the block's own content. Fully generic.

    For data-heavy blocks (charts, tables, stats): leads with numerical
    values and number-word phrases since those are the best page anchors.
    For visual blocks with sub_elements: mines axis labels, series names,
    panel headings, etc. that exist as real text in the PDF.
    For all blocks: follows with progressively shorter text substrings.
    """
    phrases = []

    is_visual = block_type in VISUAL_BLOCK_TYPES

    if is_visual and sub_elements:
        phrases.extend(_extract_sub_element_phrases(sub_elements))

    is_data_heavy = block_type in (
        "table_ae", "table_discontinuation", "figure_chart",
        "headline_stat", "data_point", "efficacy_callout",
        "dosing_section",
    ) or is_visual

    if is_data_heavy:
        search_text = content
        if sub_elements:
            search_text += " " + " ".join(
                str(v) for elem in sub_elements
                for v in elem.values() if isinstance(v, str)
            )
        for nwp in re.findall(r'\d+[\.\d]*\s*(?:weeks?|mg|kg|years?|months?)', search_text):
            phrases.append(nwp.strip())
        for d in re.findall(r'\d+\.\d+', search_text):
            phrases.append(d)
        for term in re.findall(r'[A-Z][a-z]{3,}', search_text)[:5]:
            phrases.append(term)

    # Progressively shorter substrings of the content
    words = content.split()
    for length in [10, 8, 6, 5, 4, 3]:
        if len(words) >= length:
            phrases.append(" ".join(words[:length]))

    # Phrase from content middle
    if len(words) > 8:
        mid = len(words) // 2
        phrases.append(" ".join(words[mid:mid+5]))

    # Single long word as last resort
    stop = {"the", "and", "with", "from", "that", "this", "were", "have",
            "been", "patients", "weight"}
    for word in words:
        if len(word) > 5 and word.lower() not in stop:
            phrases.append(word)
            break

    return phrases


def _find_best_location(
    page: fitz.Page,
    content: str,
    block_type: str,
    sub_elements: list[dict] | None = None,
) -> fitz.Rect | None:
    """Find the best location for a content block on the page.

    Tries each search phrase. Prefers the phrase that gives the fewest
    (most specific) hits. For stat/callout blocks, picks the largest
    bounding box (prominent display). Otherwise picks the topmost hit.
    """
    phrases = _build_search_phrases(content, block_type, sub_elements)
    best_hits = None
    best_count = float("inf")

    for phrase in phrases:
        hits = _deduplicate_rects(page.search_for(phrase))
        if not hits:
            continue
        if len(hits) == 1:
            return hits[0]
        if len(hits) < best_count:
            best_count = len(hits)
            best_hits = hits

    if not best_hits:
        return None

    if block_type in ("headline_stat", "efficacy_callout"):
        return max(best_hits, key=lambda r: (r.y1 - r.y0) * (r.x1 - r.x0))
    return sorted(best_hits, key=lambda r: r.y0)[0]


def validate_locations(structure: PageStructure) -> list[str]:
    """Check for unlocated blocks and out-of-bounds placements."""
    warnings = []
    for loc in structure.block_locations:
        if loc.method == "unlocated":
            warnings.append(
                f"UNLOCATED: {loc.block_id} could not be found on page "
                f"{loc.page_num}. Will use page-top fallback placement."
            )
        elif loc.x0 < 0 or loc.y0 < 0:
            warnings.append(
                f"OUT_OF_BOUNDS: {loc.block_id} has negative coordinates "
                f"({loc.x0:.0f}, {loc.y0:.0f})."
            )
    return warnings


def analyze_page(
    asset_path: str,
    content_blocks: list[dict],
    page_num: int = 1,
) -> PageStructure:
    """Build a spatial map of content block locations on a PDF page."""
    doc = fitz.open(asset_path)
    page = doc[page_num - 1]
    structure = PageStructure(
        page_num=page_num,
        width=page.rect.width,
        height=page.rect.height,
    )

    for i, block in enumerate(content_blocks):
        block_id = block.get("block_id", f"B{i+1:02d}")
        block_type = block.get("type", "body_text")
        content = block.get("content", "")
        block_page = block.get("page", 1)
        sub_elements = block.get("sub_elements", [])

        if block_page != page_num:
            continue

        hit = _find_best_location(page, content, block_type, sub_elements)

        if hit:
            structure.block_locations.append(BlockLocation(
                block_id=block_id, page_num=page_num,
                x0=hit.x0, y0=hit.y0, x1=hit.x1, y1=hit.y1,
                method="text_search",
            ))
        else:
            structure.block_locations.append(BlockLocation(
                block_id=block_id, page_num=page_num,
                x0=0, y0=0, x1=0, y1=0,
                method="unlocated",
            ))

    doc.close()
    return structure
