"""Broadcasts live execution events to WebSocket clients watching a run.

── CS technique applied ────────────────────────────────────────────────────
Replay buffer with monotonic per-run sequence numbers (app.services.
resilience.ReplayBuffer) -- the same idea as TCP sequence numbers / Kafka
consumer offsets. Previously a client that disconnected mid-run (a laptop
sleeping, a flaky network) and reconnected got nothing before its next
live event -- everything broadcast while it was away was silently lost,
with no way to even detect a gap had happened. Every broadcast event now
carries a `seq`; a reconnecting client passes `since_seq` and replay()
resends exactly what it missed before live events resume.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

from typing import Any

from fastapi import WebSocket

from app.services.resilience import ReplayBuffer


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str, list[WebSocket]] = {}
        self._buffers: dict[str, ReplayBuffer] = {}

    def _buffer_for(self, run_id: str) -> ReplayBuffer:
        return self._buffers.setdefault(run_id, ReplayBuffer())

    async def connect(self, run_id: str, ws: WebSocket, since_seq: int | None = None) -> None:
        await ws.accept()
        self._connections.setdefault(run_id, []).append(ws)
        if since_seq is not None:
            await self.replay(run_id, ws, since_seq)

    def disconnect(self, run_id: str, ws: WebSocket) -> None:
        conns = self._connections.get(run_id, [])
        if ws in conns:
            conns.remove(ws)

    async def replay(self, run_id: str, ws: WebSocket, since_seq: int) -> None:
        """Resends every buffered event with seq > since_seq to `ws` --
        called right after a reconnect, before it starts receiving new
        live broadcasts, so it never sees a gap."""
        for seq, event in self._buffer_for(run_id).since(since_seq):
            try:
                await ws.send_json({**event, "seq": seq})
            except Exception:
                self.disconnect(run_id, ws)
                return

    async def broadcast(self, run_id: str, event: dict[str, Any]) -> None:
        seq = self._buffer_for(run_id).append(event)
        payload = {**event, "seq": seq}
        for ws in list(self._connections.get(run_id, [])):
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(run_id, ws)


manager = ConnectionManager()
