"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from app.config import get_settings
from app.api.instances import router as instances_router
from app.api.tasks import router as tasks_router
from app.api.results import router as results_router
from app.websocket.manager import ConnectionManager
from app.core.ssh_manager import SSHConnectionPool
from app.core.state_machine import InstanceStateManager
from app.models.database import init_db
from app import dependencies


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    settings = get_settings()

    # Initialize data directory
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    # Initialize database
    await init_db()

    # Initialize SSH connection pool
    ssh_pool = SSHConnectionPool(
        max_connections=settings.ssh_max_connections,
        timeout=settings.ssh_timeout
    )

    # Initialize WebSocket manager
    ws_manager = ConnectionManager()

    # Initialize state manager
    state_manager = InstanceStateManager()

    # Set global instances
    dependencies.set_globals(ssh_pool, ws_manager, state_manager)

    yield

    # Cleanup
    await ssh_pool.close_all()


app = FastAPI(
    title="UnixBench Automation API",
    description="Automated UnixBench deployment, execution and analysis system",
    version="1.0.0",
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(instances_router, prefix="/api/v1", tags=["instances"])
app.include_router(tasks_router, prefix="/api/v1", tags=["tasks"])
app.include_router(results_router, prefix="/api/v1", tags=["results"])

# Mount static files for frontend
# frontend is at project_root/frontend, we're at project_root/backend/app
frontend_path = Path(__file__).parent.parent.parent / "frontend"
if frontend_path.exists() and (frontend_path / "index.html").exists():
    print(f"[INFO] Frontend: {frontend_path}")
    app.mount("/", StaticFiles(directory=str(frontend_path), html=True), name="static")
else:
    print(f"[WARN] Frontend not found at {frontend_path}")


@app.get("/api/v1/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "unixbench-automation"}
