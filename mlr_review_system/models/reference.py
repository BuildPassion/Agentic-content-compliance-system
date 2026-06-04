"""Data models for reference documents and search results."""

from pydantic import BaseModel, Field
from typing import Optional


class ReferenceFile(BaseModel):
    file_name: str = Field(description="Exact file name as-is from the repository")
    file_path: str
    total_pages: int
    is_indexed: bool = Field(default=False)
    index_path: Optional[str] = None


class SearchResult(BaseModel):
    page_number: int
    matched_text: str
    matched_term: str
    context: str = Field(description="Surrounding text for context")
    relevance_score: float = Field(default=0.0)


class ReferenceSearchResults(BaseModel):
    reference_file: str
    search_terms_used: list[str]
    results: list[SearchResult]
    total_matches: int = 0
    pages_with_matches: list[int] = Field(default_factory=list)


class ReferencePageContent(BaseModel):
    reference_file: str
    page_number: int
    content: str = Field(description="Full content from vision reading")
    tables_found: list[str] = Field(default_factory=list)
    figures_found: list[str] = Field(default_factory=list)


class ResolvedReference(BaseModel):
    citation_marker: str = Field(description="The superscript marker: '1', '2', etc.")
    asset_citation_text: str = Field(
        description="How the reference appears in the asset's reference list"
    )
    resolved_file_name: str = Field(description="Exact file name in the repository")
    resolution_method: str = Field(description="exact_match, fuzzy_match, manual")
    confidence: float = Field(default=1.0)
