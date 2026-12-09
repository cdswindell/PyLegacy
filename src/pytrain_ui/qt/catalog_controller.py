"""Structured roster model for Qt catalog views."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Qt, Signal, Slot

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope

from .presentation import format_road_number, is_pseudo_train
from .snapshot_loader import SnapshotLoader


_ENGINE_TYPE_ALIASES = {
    "FREIGHT_SOUNDS": ("FREIGHT", "Freight"),
    "PASSENGER_CAR": ("PASSENGER", "Passenger"),
    "PASSENGER_CARS": ("PASSENGER", "Passenger"),
    "ACELA": ("ELECTRIC", "Electric"),
    "STEAM_PULLMOR": ("STEAM", "Steam"),
    "DIESEL_PULLMOR": ("DIESEL", "Diesel"),
}

_ENGINE_TYPE_PRIORITY = {
    "STEAM": 0,
    "DIESEL": 1,
    "ELECTRIC": 2,
    "STEAM_SWITCHER": 3,
    "DIESEL_SWITCHER": 4,
}


class EngineCatalogController(QObject):
    """Expose an engine roster without watching every engine's operating state."""

    catalogChanged = Signal()
    operatingStatesChanged = Signal()
    commandReceived = Signal()

    def __init__(self, parent: QObject | None = None, *, background_refresh: bool = False) -> None:
        super().__init__(parent)
        self._closed = False
        self._engines: list[dict] = []
        self._trains: list[dict] = []
        self._type_filters: list[dict] = []
        self._operating_states: dict[str, dict] = {}
        self._loader = (
            SnapshotLoader(self._read_catalog, self, publish_intermediate=True) if background_refresh else None
        )
        if self._loader is not None:
            self._loader.ready.connect(self._apply_catalog)
        self.commandReceived.connect(self.reload, Qt.ConnectionType.QueuedConnection)
        self._dispatcher = CommandDispatcher.get() if CommandDispatcher.is_built() else None
        if self._dispatcher is not None:
            self._dispatcher.subscribe(self._engine_command, CommandScope.ENGINE)
            self._dispatcher.subscribe(self._engine_command, CommandScope.TRAIN)
        # Preserve the initial pre-event-loop load; live refreshes use the worker.
        self._apply_catalog(self._read_catalog())

    def close(self) -> None:
        self._closed = True
        if self._loader is not None:
            self._loader.close()
        if self._dispatcher is not None:
            self._dispatcher.unsubscribe(self._engine_command, CommandScope.ENGINE)
            self._dispatcher.unsubscribe(self._engine_command, CommandScope.TRAIN)
            self._dispatcher = None

    @staticmethod
    def _engine_type(state) -> tuple[str, str]:
        engine_type = getattr(state, "engine_type_enum", None)
        raw_key = str(getattr(engine_type, "name", "") or "UNKNOWN")
        if raw_key in _ENGINE_TYPE_ALIASES:
            return _ENGINE_TYPE_ALIASES[raw_key]
        return raw_key, raw_key.replace("_", " ").title()

    @staticmethod
    def _type_sort_key(item: tuple[str, str]) -> tuple[int, str]:
        key, label = item
        priority = _ENGINE_TYPE_PRIORITY.get(key)
        if priority is not None:
            return priority, ""
        return len(_ENGINE_TYPE_PRIORITY), label.lower()

    def _engine_command(self, _command) -> None:
        # Command traffic can introduce a state that was not present when the Qt
        # catalog was created, so re-read the roster without watching every state.
        self.commandReceived.emit()

    @Slot(object)
    def applyStateChanges(self, changes: frozenset[StateChange]) -> None:
        """Refresh completed engine and train updates, including PDI readbacks."""
        if any(change.scope in {CommandScope.ENGINE, CommandScope.TRAIN} for change in changes):
            self.reload()

    @Slot()
    def reload(self) -> None:
        if self._closed:
            return
        if self._loader is not None:
            self._loader.refresh()
        else:
            self._apply_catalog(self._read_catalog())

    @classmethod
    def _read_catalog(cls) -> tuple:
        rows: list[dict] = []
        type_labels: dict[str, str] = {}
        operating_states: dict[str, dict] = {}
        store = ComponentStateStore.get()
        states = sorted(
            [*store.get_all(CommandScope.ENGINE), *store.get_all(CommandScope.TRAIN)], key=lambda state: state.tmcc_id
        )
        for state in states:
            if is_pseudo_train(state):
                continue
            speed = int(getattr(state, "speed", 0) or 0)
            if speed != 0:
                direction = {"FW": "Fwd", "RV": "Rev"}.get(getattr(state, "direction_label", "--"), "—")
                operating_states[f"{state.scope.name}:{state.tmcc_id}"] = {"speed": speed, "direction": direction}
            road_name = str(getattr(state, "road_name", "") or getattr(state, "name", "") or "").strip()
            road_number = format_road_number(getattr(state, "road_number", None))
            type_key, type_label = cls._engine_type(state)
            control_type = getattr(state, "control_type_label", None)
            type_labels[type_key] = type_label
            rows.append(
                {
                    "tmccId": int(state.tmcc_id),
                    "scope": state.scope.name,
                    "roadName": road_name,
                    "roadNumber": road_number,
                    "engineType": type_key,
                    "engineTypeLabel": type_label,
                    "controlTypeLabel": control_type if control_type and control_type != "NA" else "",
                    "isActive": bool(
                        getattr(state, "is_started", False) or getattr(state, "speed", None) not in (None, 0)
                    ),
                }
            )
        engines = [row for row in rows if row["scope"] == CommandScope.ENGINE.name]
        trains = [row for row in rows if row["scope"] == CommandScope.TRAIN.name]
        type_filters = [
            {"key": key, "label": label} for key, label in sorted(type_labels.items(), key=cls._type_sort_key)
        ]
        return engines, trains, type_filters, operating_states

    @Slot(object)
    def _apply_catalog(self, snapshot: tuple) -> None:
        if self._closed:
            return
        engines, trains, type_filters, operating_states = snapshot
        if (engines, trains, type_filters) != (self._engines, self._trains, self._type_filters):
            self._engines, self._trains, self._type_filters = engines, trains, type_filters
            self.catalogChanged.emit()
        if operating_states != self._operating_states:
            self._operating_states = operating_states
            self.operatingStatesChanged.emit()

    @Property("QVariantMap", notify=operatingStatesChanged)
    def operatingStates(self) -> dict:
        """Update moving readouts without rebuilding roster rows during a tap."""
        return self._operating_states

    @Property(list, notify=catalogChanged)
    def engines(self) -> list[dict]:
        return self._engines

    @Property(list, notify=catalogChanged)
    def trains(self) -> list[dict]:
        return self._trains

    @Property(list, notify=catalogChanged)
    def typeFilters(self) -> list[dict]:
        return self._type_filters
