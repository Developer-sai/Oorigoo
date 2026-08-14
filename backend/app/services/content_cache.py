"""Content-addressed cache: SHA-256(key material) -> value, bounded LRU
eviction. Used to skip a redundant LLM call when an agent step's exact
prompt+context+config combination has already been produced -- the same
principle behind Anthropic/OpenAI prompt caching and Cursor's Merkle-hash-
keyed codebase index, applied here to whole agent-step outputs.
"""
from __future__ import annotations

import hashlib
from collections import OrderedDict


class ContentAddressedCache:
    def __init__(self, max_size: int = 256) -> None:
        self.max_size = max_size
        self._store: OrderedDict[str, str] = OrderedDict()

    @staticmethod
    def key_for(*parts: str) -> str:
        return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()

    def get(self, key: str) -> str | None:
        if key not in self._store:
            return None
        self._store.move_to_end(key)
        return self._store[key]

    def put(self, key: str, value: str) -> None:
        self._store[key] = value
        self._store.move_to_end(key)
        if len(self._store) > self.max_size:
            self._store.popitem(last=False)

    def __len__(self) -> int:
        return len(self._store)
