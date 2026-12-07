"""Background Deck command delivery, with an independent emergency-stop lane."""

from __future__ import annotations

import logging
from queue import Queue
from threading import Lock, Thread

from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReqBase
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum

log = logging.getLogger(__name__)


class QueuedCommandSender:
    """Keep transport waits off Qt, preserving order within ordinary requests."""

    def __init__(self) -> None:
        self._normal = Queue()
        self._urgent = Queue()
        self._lock = Lock()
        self._generation = 0
        self._closed = False
        for queue, name in ((self._normal, "commands"), (self._urgent, "emergency stop")):
            Thread(target=self._run, args=(queue,), name=f"PyCab Deck {name}", daemon=True).start()

    def submit(self, request, **kwargs) -> None:
        with self._lock:
            if self._closed:
                return
        # Local ramp startup performs ownership checks synchronously and sends its
        # speed packets from its own worker. Dialog/fallback packets still queue.
        # noinspection PyProtectedMember
        if isinstance(request, RampSpeedReqBase) and request._is_ramp and not request.requests:
            request.send(**kwargs)
            return
        with self._lock:
            if self._closed:
                return
            urgent = request.command == TMCC1HaltCommandEnum.HALT
            if urgent:
                self._generation += 1
            queue = self._urgent if urgent else self._normal
            queue.put((self._generation, request, kwargs, urgent))

    def _run(self, queue) -> None:
        while True:
            item = queue.get()
            try:
                if item is None:
                    return
                generation, request, kwargs, urgent = item
                with self._lock:
                    if self._closed or (not urgent and generation != self._generation):
                        continue
                try:
                    request.send(**kwargs)
                except Exception:
                    log.exception("Error sending queued Deck command")
            finally:
                queue.task_done()

    def close(self) -> None:
        # A socket acknowledgment may be outstanding. Daemon workers must never
        # hold application shutdown; discard pending work rather than joining.
        with self._lock:
            if not self._closed:
                self._closed = True
                self._normal.put(None)
                self._urgent.put(None)
