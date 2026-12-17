"""Cooperative cancellation token. Threading-based so the API layer (any thread)
and the asyncio runner can both use it safely."""

from __future__ import annotations

import threading


class CancellationToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def request(self) -> None:
        self._event.set()

    def is_set(self) -> bool:
        return self._event.is_set()
