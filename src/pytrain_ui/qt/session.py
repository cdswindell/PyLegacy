"""Persistent Qt cab session preferences."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QSettings, QTimer

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope

_LAST_ENGINE_ID = "cab/last_engine_id"
_LAST_ENGINE_BT = "cab/last_engine_bt"


def restore_engine() -> int | None:
    """Resolve the last controlled physical engine against the current roster."""
    return _restore_engine(QSettings(), _LAST_ENGINE_ID, _LAST_ENGINE_BT)


def _restore_engine(settings: QSettings, id_key: str, bt_key: str) -> int | None:
    bt_id = _number(settings, bt_key)
    tmcc_id = _number(settings, id_key)
    store = ComponentStateStore.get()

    if bt_id:
        for state in store.get_all(CommandScope.ENGINE):
            if int(getattr(state, "bt_int", 0) or 0) == bt_id:
                if int(state.tmcc_id) == tmcc_id:
                    return tmcc_id
        for state in store.get_all(CommandScope.ENGINE):
            if int(getattr(state, "bt_int", 0) or 0) == bt_id:
                return int(state.tmcc_id)

    if tmcc_id and ComponentStateStore.get_state(CommandScope.ENGINE, tmcc_id, create=False) is not None:
        return tmcc_id
    return None


def save_engine(tmcc_id: int) -> None:
    """Remember the current engine and its physical Bluetooth identity, when known."""
    state = ComponentStateStore.get_state(CommandScope.ENGINE, tmcc_id, create=False)
    if state is None:
        return
    settings = QSettings()
    settings.setValue(_LAST_ENGINE_ID, tmcc_id)
    settings.setValue(_LAST_ENGINE_BT, int(getattr(state, "bt_int", 0) or 0))


_WORKSPACE_SCOPES = {"ENGINE", "TRAIN", "SWITCH", "ROUTE", "ACCESSORY"}


def _number(settings: QSettings, key: str) -> int:
    try:
        return max(0, int(settings.value(key, 0) or 0))
    except (TypeError, ValueError):
        return 0


def _pane_prefix(pane: str) -> str:
    if pane not in {"left", "right"}:
        raise ValueError("Deck pane must be left or right")
    return f"cab/deck/{pane}/"


def _existing(scope: CommandScope, address: int | None) -> int | None:
    state = ComponentStateStore.get_state(scope, address, create=False) if address else None
    return address if state is not None and not state.is_deleted else None


@dataclass(frozen=True)
class DeckPaneState:
    active_scope: str
    cab_scope: CommandScope | None
    tmcc_id: int | None
    engine_id: int | None
    train_id: int | None
    show_catalog: bool

    @property
    def targets(self) -> dict[CommandScope, int]:
        return {
            scope: address
            for scope, address in ((CommandScope.ENGINE, self.engine_id), (CommandScope.TRAIN, self.train_id))
            if address is not None
        }


def restore_deck_pane(pane: str) -> DeckPaneState | None:
    """Restore one pane without creating missing records or changing legacy preferences."""
    settings = QSettings()
    prefix = _pane_prefix(pane)
    if not settings.contains(prefix + "scope"):
        engine_id = _existing(CommandScope.ENGINE, restore_engine())
        return DeckPaneState("ENGINE", CommandScope.ENGINE, engine_id, engine_id, None, False) if engine_id else None
    targets = {
        CommandScope.ENGINE: _existing(
            CommandScope.ENGINE, _restore_engine(settings, prefix + "last_engine_id", prefix + "last_engine_bt")
        ),
        CommandScope.TRAIN: _existing(CommandScope.TRAIN, _number(settings, prefix + "last_train_id")),
    }
    active_scope = str(settings.value(prefix + "scope", "ENGINE"))
    if active_scope not in _WORKSPACE_SCOPES:
        active_scope = "ENGINE"
    saved_cab_scope = str(settings.value(prefix + "cab_scope", "ENGINE"))
    preferred = [active_scope, saved_cab_scope, "ENGINE", "TRAIN"]
    cab_scope = next(
        (CommandScope[name] for name in preferred if name in {"ENGINE", "TRAIN"} and targets[CommandScope[name]]), None
    )
    return DeckPaneState(
        active_scope,
        cab_scope,
        targets.get(cab_scope),
        targets[CommandScope.ENGINE],
        targets[CommandScope.TRAIN],
        active_scope in {"ENGINE", "TRAIN"} and targets[CommandScope[active_scope]] is None,
    )


def save_deck_pane(
    pane: str, cab_scope: str, address: int, active_scope: str, *, remembered_targets: dict[str, int] | None = None
) -> None:
    """Save this pane's scope and cab history without changing another pane's preferences."""
    prefix = _pane_prefix(pane)
    if active_scope not in _WORKSPACE_SCOPES or cab_scope not in {"ENGINE", "TRAIN"}:
        return
    targets = dict(remembered_targets or {})
    targets[cab_scope] = address
    settings = QSettings()
    for name, target in targets.items():
        if name not in {"ENGINE", "TRAIN"}:
            continue
        scope = CommandScope[name]
        state = ComponentStateStore.get_state(scope, target, create=False)
        if state is not None and not state.is_deleted:
            settings.setValue(prefix + ("last_engine_id" if scope == CommandScope.ENGINE else "last_train_id"), target)
            if scope == CommandScope.ENGINE:
                settings.setValue(prefix + "last_engine_bt", int(getattr(state, "bt_int", 0) or 0))
    settings.setValue(prefix + "cab_scope", cab_scope)
    settings.setValue(prefix + "scope", active_scope)


class DeckPaneSessionObserver(QObject):
    """Coalesce committed scope/target changes; live speed updates do not rewrite settings."""

    def __init__(self, pane, cab, workspace, parent=None):
        super().__init__(parent)
        self._pane = pane
        self._cab = cab
        self._workspace = workspace
        self._saved = None
        self._targets = {}
        self._saved_targets = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.flush)
        cab.stateChanged.connect(self.schedule)
        workspace.activeScopeChanged.connect(self.schedule)
        self.schedule()

    def schedule(self):
        scope, address, _ = self._selection()
        if scope in {"ENGINE", "TRAIN"} and address > 0:
            self._targets[scope] = address
        if (self._selection() != self._saved or self._targets != self._saved_targets) and not self._timer.isActive():
            self._timer.start()

    def _selection(self):
        return self._cab.scope, self._cab.tmccId, self._workspace.property("activeScope")

    def flush(self):
        selection = self._selection()
        if selection != self._saved or self._targets != self._saved_targets:
            save_deck_pane(self._pane, *selection, remembered_targets=self._targets)
            self._saved = selection
            self._saved_targets = dict(self._targets)

    def close(self):
        self._timer.stop()
        # Refresh physical identity once at normal exit, even if the address never changed.
        save_deck_pane(self._pane, *self._selection(), remembered_targets=self._targets)
        self._cab.stateChanged.disconnect(self.schedule)
        self._workspace.activeScopeChanged.disconnect(self.schedule)
