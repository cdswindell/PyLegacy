"""Local display preferences shared by the Controls roster panels."""

from PySide6.QtCore import QObject, Property, QSettings, Signal, Slot


class TileViewPreferences(QObject):
    """Remember a preferred column count without changing other control sizes."""

    changed = Signal()
    SETTINGS_KEY = "controls/tile_columns"

    def __init__(self, settings: QSettings | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._settings = settings if settings is not None else QSettings()
        try:
            value = int(self._settings.value(self.SETTINGS_KEY, 1))
        except (TypeError, ValueError, OverflowError):
            value = 1
        self._preferred_columns = value if 1 <= value <= 4 else 1

    @Property(int, notify=changed)
    def preferredColumns(self) -> int:
        return self._preferred_columns

    @Slot(int)
    def setPreferredColumns(self, columns: int) -> None:
        if not 1 <= columns <= 4:
            raise ValueError("The preferred column count must be between 1 and 4")
        if columns == self._preferred_columns:
            return
        self._preferred_columns = columns
        self._settings.setValue(self.SETTINGS_KEY, columns)
        self._settings.sync()
        self.changed.emit()
