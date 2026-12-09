"""Cache asynchronous asset discovery without probing files from QML getters."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, QUrl, Signal

from .background_tasks import BackgroundTasks


class AssetCache(QObject):
    """Cache by immutable identity/revision; show an empty placeholder while loading."""

    ready = Signal(object)

    def __init__(self, parent: QObject | None = None, *, submit=None) -> None:
        super().__init__(parent)
        self._tasks = BackgroundTasks(self)
        self._submit = submit or self._tasks.submit
        self._ready_keys = set()
        self._ready_timer = QTimer(self)
        self._ready_timer.setSingleShot(True)
        self._ready_timer.setInterval(16)
        self._ready_timer.timeout.connect(self._publish)
        self._generation = 0
        self._values = {}
        self._pending = set()

    def request(self, key, read, default=None):
        if key in self._values:
            return self._values[key]
        if key not in self._pending:
            self._pending.add(key)
            generation = self._generation

            def completed(value, error):
                if generation != self._generation:
                    return
                self._pending.discard(key)
                self._values[key] = value if error is None else default
                self._ready_keys.add(key)
                if not self._ready_timer.isActive():
                    self._ready_timer.start()

            self._submit(read, completed)
        return default

    def image(self, filename, *, resolver) -> str:
        if not filename:
            return ""

        def read():
            path = resolver(filename)
            return QUrl.fromLocalFile(str(path)).toString() if path else ""

        return self.request(("file", str(filename)), read, "")

    def _publish(self) -> None:
        keys = tuple(self._ready_keys)
        self._ready_keys.clear()
        self.ready.emit(keys)

    def invalidate(self, before_read=None) -> None:
        self._ready_timer.stop()
        self._ready_keys.clear()
        self._generation += 1
        self._values.clear()
        self._pending.clear()
        if before_read is not None:
            self._submit(before_read, lambda _value, _error: None)

    def close(self) -> None:
        self.invalidate()
        self._tasks.close()
