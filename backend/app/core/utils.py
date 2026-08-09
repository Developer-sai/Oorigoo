"""Small shared helpers used across schemas and services. Previously
redefined identically in five different files; consolidated here."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
