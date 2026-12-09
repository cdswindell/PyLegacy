"""Retire Python state subscriptions without waiting for locks on Qt."""

from __future__ import annotations

import logging
from threading import Lock, Thread

log = logging.getLogger(__name__)


class RetirementWorkers:
    """Retain failed ownership for retry; one blocked resource cannot gate another."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._pending = {}
        self._running = set()

    def retire(self, resource, cleanup=None) -> None:
        key = id(resource)
        with self._lock:
            self._pending[key] = (resource, cleanup if cleanup is not None else resource.shutdown)
            if key not in self._running:
                self._start(key)

    def _start(self, key) -> None:
        self._running.add(key)
        Thread(target=self._perform, args=(key,), name="PyCab state retirement", daemon=True).start()

    def _perform(self, key) -> None:
        with self._lock:
            resource, cleanup = self._pending[key]
        succeeded = False
        try:
            cleanup()
            succeeded = True
        except Exception:
            log.warning("Unable to retire state subscription; retaining ownership for retry", exc_info=True)
        finally:
            with self._lock:
                if succeeded and self._pending.get(key, (None,))[0] is resource:
                    del self._pending[key]
                self._running.discard(key)

    def retry(self) -> None:
        with self._lock:
            for key in self._pending.keys() - self._running:
                self._start(key)

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._pending)


# Keep failed subscriptions alive beyond the lifetime of a closed Qt pane.
retirements = RetirementWorkers()
