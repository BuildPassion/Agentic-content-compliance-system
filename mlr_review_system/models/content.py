"""Data models for content blocks after decomposition."""

from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class ContentBlockType(str, Enum):
    TEXT = "text"
    TABLE = "table"
    IMAGE = "image"
    INFOGRAPHIC = "infographic"
    GRAPH = "graph"
    KM_PLOT = "km_plot"


class MarkerType(str, Enum):
    REFERENCE = "reference"
    FOOTNOTE = "footnote"
    SYMBOL = "symbol"


class SuperscriptMarker(BaseModel):
    character: str = Field(description="The exact superscript character: '1', 'a', '†', '$'")
    marker_type: MarkerType
    linked_reference_file: Optional[str] = Field(
        default=None,
        description="If marker_type is REFERENCE, the resolved reference file name",
    )
    linked_footnote_text: Optional[str] = Field(
        default=None,
        description="If marker_type is FOOTNOTE, the footnote text",
    )


class SubElement(BaseModel):
    """For tables/visuals: individual elements that need validation (V1 content map)."""

    element_id: str
    element_type: str = Field(
        description="header, cell, footnote, legend, axis_label, title, etc."
    )
    content: str = Field(description="Verbatim content of this sub-element")
    row_index: Optional[int] = None
    col_index: Optional[int] = None


class ContentBlock(BaseModel):
    block_id: str = Field(description="Unique ID: 'page{N}_block{M}'")
    block_type: ContentBlockType
    content_verbatim: str = Field(description="Exact as-is content from the asset")
    page_index: int = Field(description="1-indexed page number")
    bounding_box: Optional[dict] = None
    superscripts: list[SuperscriptMarker] = Field(default_factory=list)
    footnotes: list[str] = Field(
        default_factory=list,
        description="Footnote texts linked to this content block",
    )
    cited_references: list[str] = Field(
        default_factory=list,
        description="Reference file names cited by this block",
    )
    sub_elements: Optional[list[SubElement]] = Field(
        default=None,
        description="For tables/visuals: the V1 content map sub-elements",
    )
    cross_references: list[str] = Field(
        default_factory=list,
        description="References to other content blocks: 'see Table 2', 'as shown above'",
    )
    has_numerical_data: bool = Field(default=False)
    is_pre_approved: bool = Field(default=False)
    approval_source: Optional[str] = None
    extraction_confidence: float = Field(default=1.0)


class DecompositionResult(BaseModel):
    asset_id: str
    content_blocks: list[ContentBlock]
    reference_map: dict[str, str] = Field(
        default_factory=dict,
        description="Superscript number -> reference file name mapping",
    )
    total_blocks: int = 0
    blocks_pre_approved: int = 0
    blocks_needing_validation: int = 0
