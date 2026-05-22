"""Application configuration using pydantic-settings."""

from pathlib import Path
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Application
    app_name: str = "UnixBench Automation"
    debug: bool = False
    log_level: str = "INFO"

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    # SSH
    ssh_timeout: int = 30
    ssh_max_connections: int = 20

    # Paths
    data_dir: Path = Path("data")
    # Use absolute path for UnixBench source (relative to project root)
    unixbench_source: Path = Path(__file__).parent.parent.parent / "byte-unixbench-master"

    # Database
    database_url: str = "sqlite+aiosqlite:///data/unixbench.db"

    # Deployment
    remote_target_path: str = "/tmp/unixbench_test"
    required_disk_space_mb: int = 500

    # Execution
    default_iterations: int = 3
    execution_timeout: int = 7200  # 2 hours

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
