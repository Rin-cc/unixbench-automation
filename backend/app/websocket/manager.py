"""WebSocket connection manager for real-time log streaming."""

from fastapi import WebSocket
from typing import Dict, Set, Any
import json
import asyncio
from datetime import datetime


class ConnectionManager:
    """
    Manages WebSocket connections for real-time log streaming.

    Features:
    - Multiple subscribers per task
    - Message broadcasting
    - Connection health monitoring
    """

    def __init__(self):
        # task_id -> set of WebSocket connections
        self._connections: Dict[str, Set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, task_id: str):
        """Accept new WebSocket connection."""
        await websocket.accept()
        async with self._lock:
            if task_id not in self._connections:
                self._connections[task_id] = set()
            self._connections[task_id].add(websocket)

    async def disconnect(self, websocket: WebSocket, task_id: str):
        """Remove WebSocket connection."""
        async with self._lock:
            if task_id in self._connections:
                self._connections[task_id].discard(websocket)
                if not self._connections[task_id]:
                    del self._connections[task_id]

    async def _broadcast(self, task_id: str, message: dict):
        """Internal broadcast implementation."""
        async with self._lock:
            connections = self._connections.get(task_id, set()).copy()

        if not connections:
            return

        message_json = json.dumps(message)
        disconnected = set()

        for websocket in connections:
            try:
                await websocket.send_text(message_json)
            except Exception:
                disconnected.add(websocket)

        # Clean up disconnected
        for ws in disconnected:
            await self.disconnect(ws, task_id)

    async def broadcast_log(self, task_id: str, content: str, level: str = "info"):
        """Broadcast log message to all subscribers."""
        message = {
            "type": "log",
            "task_id": task_id,
            "timestamp": datetime.utcnow().isoformat(),
            "content": content,
            "level": level
        }
        await self._broadcast(task_id, message)

    async def broadcast_progress(self, task_id: str, progress_data: dict):
        """Broadcast progress update."""
        message = {
            "type": "progress",
            "task_id": task_id,
            "timestamp": datetime.utcnow().isoformat(),
            "data": progress_data
        }
        await self._broadcast(task_id, message)

    async def broadcast_status(self, task_id: str, status: str, message: str = ""):
        """Broadcast status update."""
        msg = {
            "type": "status",
            "task_id": task_id,
            "timestamp": datetime.utcnow().isoformat(),
            "status": status,
            "message": message
        }
        await self._broadcast(task_id, msg)

    async def broadcast_result(self, task_id: str, result: Any):
        """Broadcast final result."""
        message = {
            "type": "result",
            "task_id": task_id,
            "timestamp": datetime.utcnow().isoformat(),
            "result": result
        }
        await self._broadcast(task_id, message)

    async def broadcast_error(self, task_id: str, error: str, code: str = "EXECUTION_ERROR"):
        """Broadcast error message."""
        message = {
            "type": "error",
            "task_id": task_id,
            "timestamp": datetime.utcnow().isoformat(),
            "error": error,
            "code": code
        }
        await self._broadcast(task_id, message)

    def get_subscribers(self, task_id: str) -> int:
        """Get number of subscribers for a task."""
        return len(self._connections.get(task_id, set()))


# WebSocket endpoint handler
async def websocket_endpoint(websocket: WebSocket, task_id: str, manager: ConnectionManager):
    """Handle WebSocket connection for task log streaming."""
    await manager.connect(websocket, task_id)

    try:
        # Send initial connection confirmation
        await websocket.send_text(json.dumps({
            "type": "connected",
            "task_id": task_id,
            "timestamp": datetime.utcnow().isoformat()
        }))

        # Keep connection alive and handle incoming messages
        while True:
            try:
                # Wait for any message from client (ping/pong, close, etc.)
                data = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=30.0
                )

                # Handle ping
                if data == "ping":
                    await websocket.send_text(json.dumps({
                        "type": "pong",
                        "timestamp": datetime.utcnow().isoformat()
                    }))

            except asyncio.TimeoutError:
                # Send periodic ping to check connection
                try:
                    await websocket.send_text(json.dumps({
                        "type": "ping",
                        "timestamp": datetime.utcnow().isoformat()
                    }))
                except:
                    break

    except Exception as e:
        print(f"WebSocket error: {e}")

    finally:
        await manager.disconnect(websocket, task_id)
