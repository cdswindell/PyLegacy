"""Deck session preferences retain independent pane targets and visible scopes."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QObject, Property, QSettings, Signal

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import session
from tests.ui.native_deck_support import run_native_program


@pytest.fixture
def pane_settings(tmp_path, monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = QSettings(str(tmp_path / "session.ini"), QSettings.Format.IniFormat)
    states = {
        (scope, address): SimpleNamespace(tmcc_id=address, bt_int=0, is_deleted=False)
        for scope, addresses in ((CommandScope.ENGINE, (10, 43)), (CommandScope.TRAIN, (20, 53)))
        for address in addresses
    }
    monkeypatch.setitem(vars(session), "QSettings", lambda: settings)
    monkeypatch.setattr(
        ComponentStateStore,
        "get",
        lambda: SimpleNamespace(get_all=lambda scope: [state for (kind, _), state in states.items() if kind == scope]),
    )

    def lookup(scope, address, *, create=False):
        assert not create, "Restoring preferences must not create a missing record"
        return states.get((scope, address))

    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    return app, settings, states


def required_pane(side):
    restored = session.restore_deck_pane(side)
    assert restored is not None
    return restored


def test_deck_panes_keep_engine_train_and_scope_histories_separate(pane_settings):
    _, settings, _ = pane_settings
    settings.setValue("cab/last_engine_id", 43)
    settings.setValue("cab/button_haptics", True)
    session.save_deck_pane("left", "ENGINE", 10, "ENGINE")
    session.save_deck_pane("left", "TRAIN", 20, "ROUTE")
    session.save_deck_pane("right", "TRAIN", 53, "TRAIN")
    session.save_deck_pane("right", "ENGINE", 43, "SWITCH")
    left, right = required_pane("left"), required_pane("right")
    assert (left.active_scope, left.cab_scope, left.tmcc_id) == ("ROUTE", CommandScope.TRAIN, 20)
    assert (right.active_scope, right.cab_scope, right.tmcc_id) == ("SWITCH", CommandScope.ENGINE, 43)
    assert left.targets == {CommandScope.ENGINE: 10, CommandScope.TRAIN: 20}
    assert right.targets == {CommandScope.ENGINE: 43, CommandScope.TRAIN: 53}
    assert settings.value("cab/last_engine_id", type=int) == 43
    assert settings.value("cab/button_haptics", type=bool)


def test_first_deck_launch_uses_legacy_engine_without_merging_new_pane_histories(pane_settings):
    _, settings, _ = pane_settings
    settings.setValue("cab/last_engine_id", 43)
    assert required_pane("left").engine_id == 43
    assert required_pane("right").engine_id == 43
    session.save_deck_pane("left", "ENGINE", 10, "ENGINE")
    assert required_pane("left").engine_id == 10
    assert required_pane("right").engine_id == 43
    assert session.restore_engine() == 43


def test_deck_engine_bluetooth_identity_follows_renumbering(pane_settings):
    _, _, states = pane_settings
    states[CommandScope.ENGINE, 10].bt_int = 123
    session.save_deck_pane("left", "ENGINE", 10, "ENGINE")
    states[CommandScope.ENGINE, 10].bt_int = 999
    states[CommandScope.ENGINE, 43].bt_int = 123
    restored = required_pane("left")
    assert restored.engine_id == restored.tmcc_id == 43


@pytest.mark.parametrize("scope", ["ENGINE", "TRAIN", "SWITCH", "ROUTE", "ACCESSORY"])
def test_pane_remembers_every_scope_and_opens_roster_when_cab_target_disappears(pane_settings, scope):
    _, _, states = pane_settings
    session.save_deck_pane("left", "TRAIN", 20, scope)
    states[CommandScope.TRAIN, 20].is_deleted = True
    restored = required_pane("left")
    assert restored.active_scope == scope and restored.tmcc_id is None
    assert restored.show_catalog == (scope in {"ENGINE", "TRAIN"})
    assert restored.targets == {}


def test_corrupt_pane_preferences_fall_back_without_creating_records(pane_settings):
    _, settings, _ = pane_settings
    prefix = "cab/deck/left/"
    for key, value in (
        ("scope", "invalid"),
        ("cab_scope", "bad"),
        ("last_engine_id", "bad"),
        ("last_engine_bt", "bad"),
        ("last_train_id", -1),
    ):
        settings.setValue(prefix + key, value)
    restored = required_pane("left")
    assert restored.active_scope == "ENGINE" and restored.show_catalog
    assert restored.tmcc_id is None and restored.targets == {}
    with pytest.raises(ValueError, match="left or right"):
        required_pane("middle")


class SessionCab(QObject):
    stateChanged = Signal()
    scope = "ENGINE"
    tmccId = 10


class SessionWorkspace(QObject):
    activeScopeChanged = Signal()

    def __init__(self):
        super().__init__()
        self.scope = "ENGINE"

    def set_scope(self, value):
        self.scope = value
        self.activeScopeChanged.emit()

    activeScope = Property(str, lambda self: self.scope, set_scope, notify=activeScopeChanged)


def test_session_observer_coalesces_selection_changes_and_ignores_live_feedback(pane_settings, monkeypatch):
    app, _, _ = pane_settings
    save = Mock()
    monkeypatch.setattr(session, "save_deck_pane", save)
    cab, workspace = SessionCab(), SessionWorkspace()
    observer = session.DeckPaneSessionObserver("left", cab, workspace)
    app.processEvents()
    save.assert_called_once_with("left", "ENGINE", 10, "ENGINE", remembered_targets={"ENGINE": 10})
    save.reset_mock()
    for _ in range(50):
        cab.stateChanged.emit()
    app.processEvents()
    save.assert_not_called()
    cab.scope, cab.tmccId = "TRAIN", 20
    cab.stateChanged.emit()
    workspace.setProperty("activeScope", "TRAIN")
    app.processEvents()
    save.assert_called_once_with("left", "TRAIN", 20, "TRAIN", remembered_targets={"ENGINE": 10, "TRAIN": 20})
    observer.close()
    save.reset_mock()
    cab.stateChanged.emit()
    workspace.setProperty("activeScope", "ROUTE")
    app.processEvents()
    save.assert_not_called()


def test_session_observer_remembers_intermediate_targets_in_one_event(pane_settings, monkeypatch):
    app, _, _ = pane_settings
    save = Mock()
    monkeypatch.setattr(session, "save_deck_pane", save)
    cab, workspace = SessionCab(), SessionWorkspace()
    observer = session.DeckPaneSessionObserver("left", cab, workspace)
    app.processEvents()
    save.reset_mock()
    cab.scope, cab.tmccId = "TRAIN", 53
    cab.stateChanged.emit()
    cab.scope, cab.tmccId = "ENGINE", 10
    cab.stateChanged.emit()
    app.processEvents()
    save.assert_called_once_with("left", "ENGINE", 10, "ENGINE", remembered_targets={"ENGINE": 10, "TRAIN": 53})
    observer.close()


# Embedded Qt/QML identifiers retain their public spelling.
# noinspection SpellCheckingInspection
PANE_RESTART_CHILD = r"""
import sys
from PySide6.QtCore import QSettings
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.command_req import CommandReq
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, wait_until

QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat,QSettings.UserScope,sys.argv[1])
phase=sys.argv[2]
store=populate_deck_store()
train=store.get_state(CommandScope.TRAIN,42)
train.initialize(CommandScope.TRAIN,42)
train.comp_data.road_name="Second train"
train.comp_data.engine_type=0
train.comp_data.control_type=1
if phase=="save":
    QSettings(QSettings.IniFormat,QSettings.UserScope,"PyTrain","PyTrain").setValue("cab/last_engine_id",43)

def check(app,window,deck):
    left,right=deck.left,deck.right
    settings=QSettings()
    if phase=="save":
        assert left.cab.selectAddress("ENGINE",3)
        assert right.cab.selectAddress("TRAIN",42)
        wait_until(lambda:right.cab.scope=="TRAIN")
        assert right.cab.selectAddress("ENGINE",5)
        assert left.cab.selectAddress("TRAIN",41)
        left.workspace.setProperty("activeScope","TRAIN")
        left.workspace.setProperty("engineCatalogVisible",False)
        right.evaluate('window.changeScope("SWITCH",false)')
        wait_until(lambda: settings.value("cab/deck/left/last_train_id",type=int)==41)
        wait_until(lambda: settings.value("cab/deck/right/scope")=="SWITCH")
    elif phase=="restore":
        assert (left.cab.scope,left.cab.tmccId)==("TRAIN",41)
        assert left.workspace.property("activeScope")=="TRAIN"
        assert not left.workspace.property("engineCatalogVisible")
        assert (right.cab.scope,right.cab.tmccId)==("ENGINE",5)
        assert right.workspace.property("activeScope")=="SWITCH"
        left.evaluate('window.changeScope("ENGINE",false)')
        wait_until(lambda:left.cab.scope=="ENGINE" and left.cab.tmccId==3)
        right.evaluate('window.changeScope("TRAIN",false)')
        wait_until(lambda:right.cab.scope=="TRAIN" and right.cab.tmccId==42)
        assert left.cab.tmccId==3
        left.evaluate('window.changeScope("ROUTE",false)')
        wait_until(lambda:settings.value("cab/deck/left/scope")=="ROUTE")
    else:
        assert (left.cab.scope,left.cab.tmccId)==("ENGINE",3)
        assert left.workspace.property("activeScope")=="ROUTE"
        assert (right.cab.scope,right.cab.tmccId)==("TRAIN",42)
        assert right.workspace.property("activeScope")=="TRAIN"
    assert settings.value("cab/last_engine_id",type=int)==43
    CommandReq.send.assert_not_called()
run_deck_checks(check)
"""


@pytest.mark.qt_gui
def test_each_deck_pane_restores_its_cab_scope_and_both_targets_across_real_restarts(tmp_path):
    for phase in ("save", "restore", "verify"):
        result = run_native_program(PANE_RESTART_CHILD, arguments=(str(tmp_path), phase), timeout=30)
        assert result.returncode == 0, phase + result.stdout + result.stderr
        for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
            assert diagnostic not in result.stderr, result.stderr
