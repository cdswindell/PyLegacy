"""Active tiles use captured state while live components are unavailable."""

import os
import subprocess
import sys
from threading import Event, Thread, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
from pytrain_ui.qt import working_set_snapshot as module
from pytrain_ui.qt.selection_controller import SelectedEngineController
from tests.ui.test_qt_info_snapshot import wait_for
from tests.ui.test_qt_record_transactions import records as records
from tests.ui.test_qt_retirement import RETIREMENT_CHILD
from tests.ui.test_qt_train_links import TrainCab


@pytest.fixture
def working_set(records, monkeypatch):
    app, states = records
    monkeypatch.setattr(ComponentStateStore, "is_built", lambda: True)
    states[CommandScope.TRAIN] = ComponentStateDict(CommandScope.TRAIN)
    train = states[CommandScope.TRAIN][41]
    train.initialize(CommandScope.TRAIN, 41)
    train.comp_data.speed = 5
    train.comp_data.consist_comps = [ConsistComponent(8, 1), ConsistComponent(9, 10)]
    cab = TrainCab()
    cab.select("ENGINE", 1)
    cab.selectAddress = Mock(return_value=True)
    # Model the internal cab target hook without starting another live adapter.
    # noinspection PyProtectedMember
    cab._switch_target = Mock(side_effect=lambda scope, address: cab.select(scope.name, address))
    selection = SelectedEngineController(cab, background_refresh=True)
    yield app, states, cab, selection
    selection.close()
    app.processEvents()


@pytest.mark.parametrize("close_pending", [False, True])
def test_working_set_properties_and_navigation_do_not_wait_on_state_condition(working_set, monkeypatch, close_pending):
    app, states, cab, selection = working_set
    selection.selectEngine(8)
    cab.select("ENGINE", 1)
    held, release, entered, finished = Event(), Event(), Event(), Event()
    original = module.detached_state
    threads = []

    def capture(state, copies):
        if state is states[CommandScope.ENGINE][8]:
            threads.append(get_ident())
            entered.set()
        result = original(state, copies)
        if state is states[CommandScope.ENGINE][8]:
            finished.set()
        return result

    def hold():
        with states[CommandScope.ENGINE][8].synchronizer:
            held.set()
            assert release.wait(3)

    monkeypatch.setitem(vars(module), "detached_state", capture)
    holder = Thread(target=hold)
    holder.start()
    changed = Mock()
    selection.selectionChanged.connect(changed)
    try:
        assert held.wait(1)
        for _ in range(1000):
            selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
        wait_for(app, entered.is_set)
        owner = get_ident()

        def forbidden(*_args, **_kwargs):
            assert get_ident() != owner, "Qt must use the captured working set"
            return None

        monkeypatch.setattr(ComponentStateStore, "get_state", forbidden)
        assert selection.property("count") == 1
        assert selection.property("selectedEngines")[0]["tmccId"] == 41
        selection.dismissTrain(41)
        assert selection.property("selectedEngines")[0]["tmccId"] == 8
        selection.dismissEngine(8)
        selection.selectEngine(9)
        assert selection.selectTrain(41)
        assert not finished.is_set()
        if close_pending:
            selection.close()
            changed.reset_mock()
        release.set()
        wait_for(app, finished.is_set)
        if close_pending:
            app.processEvents()
            changed.assert_not_called()
        assert threads and all(thread != owner for thread in threads)
    finally:
        release.set()
        holder.join(1)


def test_working_set_refresh_preserves_dismissal_and_applies_membership_and_deletion(working_set):
    app, states, cab, selection = working_set
    selection.selectEngine(8)
    selection.selectEngine(9)
    cab.select("ENGINE", 1)
    selection.dismissTrain(41)
    assert [row["tmccId"] for row in selection.property("selectedEngines")] == [8]
    # The Core identity field is the authoritative presentation source.
    # noinspection PyProtectedMember
    states[CommandScope.ENGINE][8]._road_name = "Renamed engine"
    selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    wait_for(app, lambda: selection.property("selectedEngines")[0]["roadName"] == "Renamed engine")
    assert [row["tmccId"] for row in selection.property("selectedEngines")] == [8]
    del states[CommandScope.ENGINE][8]
    selection.pruneDeleted()
    wait_for(app, lambda: selection.property("count") == 0)
    assert selection.property("selectedEngines") == []


def test_command_for_new_engine_is_retained_until_captured(working_set):
    app, states, _cab, selection = working_set
    state = states[CommandScope.ENGINE][10]
    state.initialize(CommandScope.ENGINE, 10)
    # Set the same Core identity source populated by record feedback.
    # noinspection PyProtectedMember
    state._road_name = "New discovery"
    # Exercise the exact dispatcher boundary used before a discovery refresh.
    # noinspection PyProtectedMember
    selection._engine_command(SimpleNamespace(scope=CommandScope.ENGINE, address=10))
    wait_for(app, lambda: any(item["tmccId"] == 10 for item in selection.property("selectedEngines")))
    row = next(row for row in selection.property("selectedEngines") if row["tmccId"] == 10)
    assert row["roadName"] == "New discovery" and row["active"]


def test_bluetooth_aliases_share_one_tile_and_unchanged_capture_does_not_reset_view(working_set):
    app, states, cab, selection = working_set
    states[CommandScope.TRAIN][41].comp_data.consist_comps = []
    states[CommandScope.ENGINE][8].comp_data.bt_id = 1234
    states[CommandScope.ENGINE][9].comp_data.bt_id = 1234
    selection.dismissTrain(41)
    selection.selectEngine(8)
    cab.select("ENGINE", 1)
    selection.applyTrainStateChanges(
        frozenset({StateChange(CommandScope.ENGINE, 8), StateChange(CommandScope.ENGINE, 9)})
    )
    # Wait for the completed snapshot, even when the visible row remains identical.
    # noinspection PyProtectedMember
    loader = selection._working_loader
    received = Mock()
    loader.ready.connect(received)
    wait_for(app, lambda: received.call_count == 1)
    selection.selectEngine(9)
    cab.select("ENGINE", 1)
    assert [row["tmccId"] for row in selection.property("selectedEngines")] == [9]
    wait_for(app, lambda: received.call_count == 2)
    changed = Mock()
    selection.selectionChanged.connect(changed)
    selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 9)}))
    wait_for(app, lambda: received.call_count == 3)
    changed.assert_not_called()


# noinspection SpellCheckingInspection
WORKING_SET_CHILD = RETIREMENT_CHILD.replace(
    '            assert cab.selectAddress("ENGINE",2)',
    """            from pytrain.db.state_changes import StateChange
            from pytrain_ui.qt import working_set_snapshot
            capturing=Event()
            original=working_set_snapshot.detached_state
            def capture(state,copies):
                if state is store.get_state(CommandScope.ENGINE,1):
                    capturing.set()
                return original(state,copies)
            working_set_snapshot.detached_state=capture
            selection=deck.left.controllers["selectedEngineController"]
            selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE,1)}))
            wait_until(capturing.is_set)
            assert cab.selectAddress("ENGINE",2)""",
)


@pytest.mark.qt_gui
def test_working_set_capture_keeps_real_deck_input_painting_and_close_responsive():
    result = subprocess.run(
        [sys.executable, "-c", WORKING_SET_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


def test_pending_discovered_selections_survive_but_do_not_replace_newer_navigation(working_set):
    app, states, cab, selection = working_set
    for address in (10, 11):
        state = states[CommandScope.ENGINE][address]
        state.initialize(CommandScope.ENGINE, address)
        selection.selectEngine(address)
    selection.selectEngine(8)
    wait_for(app, lambda: {10, 11} <= {item["tmccId"] for item in selection.property("selectedEngines")})
    assert cab.scope == "ENGINE" and cab.tmccId == 8
    rows = selection.property("selectedEngines")
    assert next(item for item in rows if item["tmccId"] == 10)["selected"]
    assert next(item for item in rows if item["tmccId"] == 11)["selected"]


@pytest.mark.parametrize(
    "shutdown",
    [
        TMCC1EngineCommandEnum.SHUTDOWN_IMMEDIATE,
        TMCC2EngineCommandEnum.SHUTDOWN_IMMEDIATE,
        TMCC2EngineCommandEnum.SHUTDOWN_DELAYED,
    ],
)
def test_reported_shutdown_removes_active_tile_and_startup_restores_it_without_switching_cab(working_set, shutdown):
    app, states, cab, selection = working_set
    selection.selectEngine(8)
    cab.select("ENGINE", 1)
    selection.dismissTrain(41)
    wait_for(app, lambda: any(row["tmccId"] == 8 for row in selection.selectedEngines))
    state = states[CommandScope.ENGINE][8]
    # Model completed Core state feedback without starting command delivery.
    # noinspection PyProtectedMember
    state._start_stop = shutdown
    selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    wait_for(app, lambda: not any(row["tmccId"] == 8 for row in selection.selectedEngines))
    assert selection.count == 0 and (cab.scope, cab.tmccId) == ("ENGINE", 1)
    state.comp_data.road_name = "Renamed while shut down"
    selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    app.processEvents()
    assert not any(row["tmccId"] == 8 for row in selection.selectedEngines)
    # A later startup changes eligibility without discarding the remembered identity.
    # noinspection PyProtectedMember
    state._start_stop = TMCC2EngineCommandEnum.START_UP_IMMEDIATE
    selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    wait_for(app, lambda: any(row["tmccId"] == 8 for row in selection.selectedEngines))
    assert (cab.scope, cab.tmccId) == ("ENGINE", 1)
