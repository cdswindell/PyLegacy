"""Local row-height preferences shared by cab rosters and the LCS module inventory."""

from PySide6.QtCore import QObject, Property, QSettings, Signal, Slot


class RowHeightPreferences(QObject):
    """Remember a roster row size without changing other control sizes."""

    changed = Signal()
    SETTINGS_KEY = "cab/row_height"
    ROW_HEIGHTS = {"small": 76, "large": 132}

    def __init__(self, settings: QSettings | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._settings = settings if settings is not None else QSettings()
        value = self._settings.value(self.SETTINGS_KEY, "small")
        self._preferred_size = value if isinstance(value, str) and value in self.ROW_HEIGHTS else "small"
        if value == "medium":
            self._settings.setValue(self.SETTINGS_KEY, "small")
            self._settings.sync()

    @Property(str, notify=changed)
    def preferredSize(self) -> str:
        return self._preferred_size

    @Property(int, notify=changed)
    def rowHeight(self) -> int:
        return self.ROW_HEIGHTS[self._preferred_size]

    @Slot(str)
    def setPreferredSize(self, size: str) -> None:
        if not isinstance(size, str) or size not in self.ROW_HEIGHTS:
            raise ValueError("The row height must be small or large")
        if size == self._preferred_size:
            return
        self._preferred_size = size
        self._settings.setValue(self.SETTINGS_KEY, size)
        self._settings.sync()
        self.changed.emit()
