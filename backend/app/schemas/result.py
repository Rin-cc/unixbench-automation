"""Result schemas for response validation."""

from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from datetime import datetime


class DimensionScores(BaseModel):
    """Scores for a single dimension."""
    pass  # Dynamic fields based on tests


class TestResult(BaseModel):
    """Single test result."""
    score: float
    index: Optional[float] = None
    unit: Optional[str] = None


class ResultResponse(BaseModel):
    """Schema for result response."""
    task_id: str
    instance_eip: str
    completed_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    result: Optional[Dict[str, Any]] = None

    class Config:
        from_attributes = True


class InstanceResultResponse(BaseModel):
    """Schema for instance with last test result."""
    instance_info: Dict[str, Any]
    last_test_result: Optional[Dict[str, Any]] = None


class RawLogResponse(BaseModel):
    """Schema for raw log response."""
    task_id: str
    log_content: str
    report_content: Optional[str] = None
