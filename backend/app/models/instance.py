"""Instance database model."""

from sqlalchemy import Column, String, DateTime, Text, Enum as SQLEnum, Integer
from sqlalchemy.sql import func
from app.models.database import Base
from app.core.state_machine import InstanceStatus


class Instance(Base):
    """Instance database model."""
    __tablename__ = "instances"

    eip = Column(String(50), primary_key=True, index=True)
    username = Column(String(100), nullable=False)
    auth_type = Column(String(20), nullable=False)  # password or key
    password = Column(String(255), nullable=True)
    key_file = Column(String(500), nullable=True)
    port = Column(String(10), default="22")
    target_path = Column(String(255), default="/tmp/unixbench_test")

    status = Column(
        SQLEnum(InstanceStatus),
        default=InstanceStatus.NOT_INSTALLED
    )
    version = Column(String(50), nullable=True)
    os_type = Column(String(50), nullable=True)
    error_message = Column(Text, nullable=True)

    # Hardware info
    cpu_cores = Column(Integer, nullable=True)
    cpu_model = Column(String(255), nullable=True)
    memory_total = Column(String(50), nullable=True)  # e.g., "4GB"
    system_info = Column(Text, nullable=True)  # Raw system info from UnixBench

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    last_check = Column(DateTime, nullable=True)

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "eip": self.eip,
            "username": self.username,
            "port": self.port,
            "target_path": self.target_path,
            "status": self.status.value if self.status else None,
            "version": self.version,
            "os_type": self.os_type,
            "error_message": self.error_message,
            "cpu_cores": self.cpu_cores,
            "cpu_model": self.cpu_model,
            "memory_total": self.memory_total,
            "system_info": self.system_info,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "last_check": self.last_check.isoformat() if self.last_check else None,
        }
