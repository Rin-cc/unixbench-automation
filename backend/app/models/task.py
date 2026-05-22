"""Task and result database models."""

from sqlalchemy import Column, String, DateTime, Text, Integer, Float, JSON, ForeignKey, Enum as SQLEnum
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.database import Base
import uuid


def generate_uuid():
    return str(uuid.uuid4())


class TaskStatus(str, __import__('enum').Enum):
    """Task status enumeration."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Task(Base):
    """Task database model."""
    __tablename__ = "tasks"

    task_id = Column(String(36), primary_key=True, default=generate_uuid)
    instance_eip = Column(String(50), ForeignKey("instances.eip"), nullable=False)

    status = Column(
        SQLEnum(TaskStatus),
        default=TaskStatus.PENDING
    )

    # Execution parameters
    concurrency = Column(JSON, nullable=True)  # [1, 4]
    iterations = Column(Integer, default=3)
    tests = Column(JSON, nullable=True)  # ["index"] or specific tests

    # Timing
    created_at = Column(DateTime, server_default=func.now())
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    # Progress
    current_test = Column(String(100), nullable=True)
    tests_completed = Column(Integer, default=0)
    tests_total = Column(Integer, default=0)

    # Output files
    log_file = Column(String(255), nullable=True)
    report_file = Column(String(255), nullable=True)

    # Error info
    error_message = Column(Text, nullable=True)

    # Relationship
    instance = relationship("Instance", backref="tasks")
    result = relationship("Result", back_populates="task", uselist=False)

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "task_id": self.task_id,
            "instance_eip": self.instance_eip,
            "status": self.status.value if self.status else None,
            "params": {
                "concurrency": self.concurrency,
                "iterations": self.iterations,
                "tests": self.tests,
            },
            "progress": {
                "current_test": self.current_test,
                "tests_completed": self.tests_completed,
                "tests_total": self.tests_total,
            },
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
            "started_at": self.started_at.isoformat() + "Z" if self.started_at else None,
            "completed_at": self.completed_at.isoformat() + "Z" if self.completed_at else None,
            "error_message": self.error_message,
        }


class Result(Base):
    """Result database model."""
    __tablename__ = "results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(String(36), ForeignKey("tasks.task_id"), unique=True, nullable=False)

    # Summary
    summary_score = Column(Float, nullable=True)
    concurrency = Column(JSON, default=list)  # List of concurrency levels tested

    # Detailed results (categorized)
    dimensions = Column(JSON, nullable=True)
    raw_scores = Column(JSON, nullable=True)

    # System info
    system_info = Column(JSON, nullable=True)

    # Timestamp
    completed_at = Column(DateTime, server_default=func.now())

    # Relationship
    task = relationship("Task", back_populates="result")

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "task_id": self.task_id,
            "summary": self.summary_score,
            "concurrency": self.concurrency,
            "dimensions": self.dimensions,
            "raw_scores": self.raw_scores,
            "system_info": self.system_info,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }

    def to_output_format(self, instance_info: dict) -> dict:
        """Convert to required output format."""
        return {
            "instance_info": instance_info,
            "last_test_result": {
                "summary": self.summary_score,
                "concurrency": self.concurrency,
                "dimensions": self.dimensions or {},
            }
        }
