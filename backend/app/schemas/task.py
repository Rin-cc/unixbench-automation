"""Task schemas for request/response validation."""

from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskCreate(BaseModel):
    """Schema for creating a new task."""
    instance_eip: str = Field(..., description="Instance IP address")
    concurrency: Optional[List[int]] = Field(None, description="Concurrency levels, e.g., [1, 4]")
    iterations: int = Field(3, description="Number of iterations per test", ge=1, le=30)
    tests: Optional[List[str]] = Field(None, description="Specific tests to run, default is 'index'")

    class Config:
        json_schema_extra = {
            "example": {
                "instance_eip": "192.168.1.100",
                "concurrency": [1, 4],
                "iterations": 3,
                "tests": ["index"]
            }
        }


class TaskProgress(BaseModel):
    """Schema for task progress."""
    current_test: Optional[str] = None
    tests_completed: int = 0
    tests_total: int = 0
    elapsed_seconds: Optional[float] = None
    estimated_remaining_seconds: Optional[float] = None
    percent_complete: float = 0.0


class TaskResponse(BaseModel):
    """Schema for task response."""
    task_id: str
    instance_eip: str
    status: str
    params: dict
    progress: Optional[TaskProgress] = None
    created_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    summary_score: Optional[float] = None

    class Config:
        from_attributes = True


class TaskListResponse(BaseModel):
    """Schema for task list response."""
    tasks: List[TaskResponse]
    total: int
