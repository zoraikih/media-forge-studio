"""Cooperative cancellation registry shared between the API and job runner."""

from __future__ import annotations

import threading
from contextlib import contextmanager


class CancellationRegistry:
    def __init__(self):
        self._events: dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def register(self, job_id: str) -> threading.Event:
        with self._lock:
            event = self._events.get(job_id)
            if event is None:
                event = threading.Event()
                self._events[job_id] = event
            return event

    def request(self, job_id: str) -> bool:
        with self._lock:
            event = self._events.get(job_id)
        if event is None:
            return False
        event.set()
        return True

    def unregister(self, job_id: str) -> None:
        with self._lock:
            self._events.pop(job_id, None)

    @contextmanager
    def hold(self, job_id: str):
        event = self.register(job_id)
        try:
            yield event
        finally:
            self.unregister(job_id)


cancel_registry = CancellationRegistry()
