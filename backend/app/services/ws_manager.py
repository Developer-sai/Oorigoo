"""Broadcasts live execution events to WebSocket clients watching a run."""
from __future__ import annotations

from typing import Any

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str, list[WebSocket]] = {}

    async def connect(self, run_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.setdefault(run_id, []).append(ws)

    def disconnect(self, run_id: str, ws: WebSocket) -> None:
        conns = self._connections.get(run_id, [])
        if ws in conns:
            conns.remove(ws)

    async def broadcast(self, run_id: str, event: dict[str, Any]) -> None:
        for ws in list(self._connections.get(run_id, [])):
            try:
                await ws.send_json(event)
            except Exception:
                self.disconnect(run_id, ws)


manager = ConnectionManager()
