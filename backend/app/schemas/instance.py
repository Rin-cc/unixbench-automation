"""Instance schemas for request/response validation."""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from enum import Enum


class AuthType(str, Enum):
    PASSWORD = "password"
    KEY = "key"


class InstanceCreate(BaseModel):
    """Schema for creating a new instance."""
    eip: str = Field(..., description="Instance IP address")
    username: str = Field(..., description="SSH username")
    auth_type: AuthType = Field(..., description="Authentication type")
    password: Optional[str] = Field(None, description="SSH password (if auth_type is password)")
    key_file: Optional[str] = Field(None, description="SSH key file path (if auth_type is key)")
    port: int = Field(22, description="SSH port")
    target_path: str = Field("/tmp/unixbench_test", description="Target installation path")

    class Config:
        json_schema_extra = {
            "example": {
                "eip": "192.168.1.100",
                "username": "root",
                "auth_type": "password",
                "password": "your_password",
                "port": 22,
                "target_path": "/tmp/unixbench_test"
            }
        }


class InstanceResponse(BaseModel):
    """Schema for instance response."""
    eip: str
    username: str
    port: int
    target_path: str
    status: str
    version: Optional[str] = None
    os_type: Optional[str] = None
    error_message: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    last_check: Optional[datetime] = None
    cpu_cores: Optional[int] = None
    cpu_model: Optional[str] = None
    memory_total: Optional[str] = None
    system_info: Optional[str] = None

    class Config:
        from_attributes = True


class InstanceStatusResponse(BaseModel):
    """Schema for instance status check response."""
    eip: str
    status: str
    version: Optional[str] = None
    os_type: Optional[str] = None
    target_path: str
    error_message: Optional[str] = None
    disk_space_mb: Optional[int] = None
    dependencies_installed: bool = False


class DeployRequest(BaseModel):
    """Schema for deployment request."""
    force: bool = Field(False, description="Force redeploy even if already installed")


class DeployResponse(BaseModel):
    """Schema for deployment response."""
    eip: str
    status: str
    os_type: Optional[str] = None
    version: Optional[str] = None
    message: str
    success: bool
