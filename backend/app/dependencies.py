"""Global instances and dependency injection."""

from app.core.ssh_manager import SSHConnectionPool
from app.core.state_machine import InstanceStateManager
from app.websocket.manager import ConnectionManager


# Global instances (initialized in main.py lifespan)
ssh_pool: SSHConnectionPool = None
ws_manager: ConnectionManager = None
state_manager: InstanceStateManager = None


def get_ssh_pool() -> SSHConnectionPool:
    """Get SSH connection pool instance."""
    return ssh_pool


def get_ws_manager() -> ConnectionManager:
    """Get WebSocket manager instance."""
    return ws_manager


def get_state_manager() -> InstanceStateManager:
    """Get state manager instance."""
    return state_manager


def set_globals(ssh: SSHConnectionPool, ws: ConnectionManager, state: InstanceStateManager):
    """Set global instances (called from lifespan)."""
    global ssh_pool, ws_manager, state_manager
    ssh_pool = ssh
    ws_manager = ws
    state_manager = state
