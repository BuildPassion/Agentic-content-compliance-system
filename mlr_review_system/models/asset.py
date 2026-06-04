"""Data models for asset ingestion and page-level extraction."""

from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class BoundingBox(BaseModel):
    x: float = Field(description="X coordinate (left edge)")
    y: float = Field(description="Y coordinate (top edge)")
    width: float = Field(description="Width of the box")
    height: float = Field(description="Height of the box")


class RegionType(str, Enum):
    HEADER = "header"
    BODY_TEXT = "body_text"
    TABLE = "table"
    FIGURE = "figure"
    FOOTNOTE_AREA = "footnote_area"
    SIDEBAR = "sidebar"
    REFERENCE_LIST = "reference_list"
    PAGE_NUMBER = "page_number"
    LOGO = "logo"
    PRESCRIBING_INFO = "prescribing_info"


class OCRBlock(BaseModel):
    text: str
    bounding_box: BoundingBox
    confidence: float
    page_number: int


class PageRegion(BaseModel):
    region_type: RegionType
    bounding_box: Optional[BoundingBox] = None
    content: str
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class ExtractedPage(BaseModel):
    page_index: int = Field(description="1-indexed page number")
    width: float = Field(description="Page width in points")
    height: float = Field(description="Page height in points")
    regions: list[PageRegion] = Field(default_factory=list)
    raw_text: str = Field(default="", description="Full text from pdfplumber")
    ocr_blocks: list[OCRBlock] = Field(default_factory=list)
    extraction_strategy: str = Field(default="unknown")
    extraction_confidence: float = Field(default=1.0)


class AssetMetadata(BaseModel):
    asset_id: str
    file_name: str
    file_path: str
    file_format: str = Field(description="pdf, pptx, docx, png, etc.")
    total_pages: int
    file_size_bytes: int
    width_points: Optional[float] = None
    height_points: Optional[float] = None


class AssetIngestionResult(BaseModel):
    metadata: AssetMetadata
    pages: list[ExtractedPage]
    errors: list[str] = Field(default_factory=list)
