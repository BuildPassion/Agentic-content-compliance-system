"""Data models for validation results."""

from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class ValidationVerdict(str, Enum):
    PASS = "Pass"
    FAIL = "Fail"
    MANUAL_REVIEW = "Manual Review"


class SubElementResult(BaseModel):
    element_id: str
    element_content: str
    verdict: ValidationVerdict
    rationale: str = Field(description="One-line explanation")
    matched_in: Optional[str] = Field(
        default=None, description="Source document and page"
    )


class ValidationResult(BaseModel):
    """Structured output for each content block validation.
    Maps directly to the required output format from the original system."""

    block_id: str
    content_component: str = Field(
        description="Verbatim content as-is from the asset"
    )
    content_type: str = Field(description="'text', 'image', or 'table'")
    page_index: str = Field(
        description="Page index(es), comma-separated if multiple"
    )
    explanation: str = Field(
        description="Concise explanation of review checks carried out"
    )
    result: ValidationVerdict
    reviewed_against: str = Field(
        description="Source document names, semicolon-separated"
    )
    information_from_source: str = Field(
        description="As-is quoted information from source, semicolon-separated"
    )
    citations_from_source: str = Field(
        description="Format: 'filename.pdf:exact quote; filename.pdf:exact quote'"
    )
    content_suggestions: str = Field(
        default="NA",
        description="NA if Pass. If Fail, suggested corrected content",
    )
    sub_element_results: Optional[list[SubElementResult]] = Field(
        default=None,
        description="For tables/visuals: element-level validation",
    )
    references_checked: list[str] = Field(
        default_factory=list,
        description="All reference files that were checked",
    )
    validation_strategy: str = Field(
        default="",
        description="Which strategy/approach was used",
    )


class QualityReport(BaseModel):
    total_blocks: int
    blocks_validated: int
    blocks_passed: int
    blocks_failed: int
    blocks_manual_review: int
    blocks_pre_approved: int
    coverage_percentage: float = Field(
        description="blocks_validated / total_blocks * 100"
    )
    all_references_checked: bool
    unchecked_references: list[str] = Field(default_factory=list)
    cross_dependency_issues: list[str] = Field(default_factory=list)
    errors_encountered: list[str] = Field(default_factory=list)
