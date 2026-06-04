"""Data models for review job tracking."""

from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class JobStatus(str, Enum):
    PENDING = "pending"
    EXTRACTING = "extracting"
    DECOMPOSING = "decomposing"
    RESOLVING_REFERENCES = "resolving_references"
    VALIDATING = "validating"
    ASSEMBLING = "assembling"
    QUALITY_CHECK = "quality_check"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIALLY_COMPLETED = "partially_completed"


class ReviewJob(BaseModel):
    job_id: str
    asset_file: str
    status: JobStatus = JobStatus.PENDING
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    current_stage: str = ""
    progress_detail: str = ""
    total_content_blocks: int = 0
    validated_content_blocks: int = 0
    reference_files: list[str] = Field(default_factory=list)
    review_check_files: list[str] = Field(default_factory=list)
    specific_requirements: str = ""
    errors: list[str] = Field(default_factory=list)
    result_file: Optional[str] = None
