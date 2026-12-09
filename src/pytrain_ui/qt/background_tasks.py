"""Run ordered transactions outside Qt and deliver results to their owner."""

from __future__ import annotations

import logging
from queue import Queue
from threading import Event, Thread

from PySide6.QtCore import QObject, Qt, Signal, Slot

log = logging.getLogger(__name__)


class BackgroundTasks(QObject):
    """Work returns plain data; completion alone may change Qt/controller state."""

    _completed = Signal(object, object, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._closed = Event()
        self._requests = Queue()
        self._worker = None
        self._completed.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    def submit(self, work, completed) -> None:
        if self._closed.is_set():
            return
        self._requests.put((work, completed))
        if self._worker is None:
            self._worker = Thread(target=self._run, name="PyCab record transactions", daemon=True)
            self._worker.start()

    def _run(self) -> None:
        while (item := self._requests.get()) is not None:
            if self._closed.is_set():
                return
            work, completed = item
            value, error = None, None
            try:
                value = work()
            except Exception as exc:
                error = exc
                log.warning("Unable to complete GUI transaction: %s", exc)
            if not self._closed.is_set():
                try:
                    self._completed.emit(completed, value, error)
                except RuntimeError:
                    return

    @Slot(object, object, object)
    def _deliver(self, completed, value, error) -> None:
        if not self._closed.is_set():
            completed(value, error)

    def close(self) -> None:
        self._closed.set()
        self._requests.put(None)
