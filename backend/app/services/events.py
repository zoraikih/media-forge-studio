"""In-process event bus (kept for compatibility; SSE streams poll the database)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

log = logging.getLogger("mediaforge.events")


class EventBus:
    def __init__(self, maxsize: int = 200):
        self._subs: dict[str, set[tuple[asyncio.Queue, asyncio.AbstractEventLoop]]] = {}
        self._maxsize = maxsize

    def subscribe(self, job_id: str) -> asyncio.Queue:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue(maxsize=self._maxsize)
        self._subs.setdefault(job_id, set()).add((queue, loop))
        return queue

    def unsubscribe(self, job_id: str, queue: asyncio.Queue) -> None:
        subs = self._subs.get(job_id)
        if not subs:
            return
        for item in list(subs):
            if item[0] is queue:
                subs.discard(item)
        if not subs:
            self._subs.pop(job_id, None)

    def publish(self, job_id: str, payload: dict[str, Any]) -> None:
        for queue, loop in list(self._subs.get(job_id, ())):
            try:
                loop.call_soon_threadsafe(self._offer, queue, payload)
            except RuntimeError:
                self._subs.get(job_id, set()).discard((queue, loop))

    def _offer(self, queue: asyncio.Queue, payload: dict[str, Any]) -> None:
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            try:
                queue.get_nowait()
                queue.put_nowait(payload)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                pass


event_bus = EventBus()
