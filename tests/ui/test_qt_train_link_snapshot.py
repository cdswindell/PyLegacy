"""Train Link membership capture is coalesced, target-stable, and nonblocking."""

from threading import Event, Thread, get_ident
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from pytrain.db.component_state import ComponentStateDict
from pytrain.db.components import ConsistComponent
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import train_link_controller as module
from pytrain_ui.qt.train_link_controller import TrainLinkController
from tests.ui.test_qt_info_snapshot import wait_for
from tests.ui.test_qt_record_transactions import records as records
from tests.ui.test_qt_train_links import TrainCab


@pytest.fixture
def membership(records):
    app, states = records
    states[CommandScope.TRAIN] = ComponentStateDict(CommandScope.TRAIN)
    for address, member in ((41, 8), (42, 9)):
        train = states[CommandScope.TRAIN][address]
        train.initialize(CommandScope.TRAIN, address)
        train.comp_data.consist_comps = [ConsistComponent(member, 10)]
    cab = TrainCab()
    controller = TrainLinkController(cab, background_refresh=True)
    yield app, states, cab, controller
    controller.close()


@pytest.mark.parametrize("locked_scope", [CommandScope.TRAIN, CommandScope.ENGINE])
@pytest.mark.parametrize("close_pending", [False, True])
def test_membership_refresh_keeps_input_and_close_free_during_state_lock(
    membership, monkeypatch, locked_scope, close_pending
):
    app, states, cab, controller = membership
    state = states[locked_scope][41 if locked_scope == CommandScope.TRAIN else 8]
    entered, held, release, finished = Event(), Event(), Event(), Event()
    capture = module.detached_state
    threads = []
    owner = get_ident()

    def read(value):
        if value is state:
            entered.set()
            threads.append(get_ident())
        result = capture(value)
        if value is state:
            finished.set()
        return result

    def hold():
        with state.synchronizer:
            held.set()
            assert release.wait(3)

    monkeypatch.setitem(vars(module), "detached_state", read)
    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        assert [row["tmccId"] for row in controller.property("rows")] == [8]
        for _ in range(1000):
            controller.refresh()
        wait_for(app, entered.is_set)
        assert not finished.is_set()
        assert [row["tmccId"] for row in controller.property("rows")] == [8]
        if close_pending:
            controller.close()
            changed = Mock()
            controller.changed.connect(changed)
            release.set()
            wait_for(app, finished.is_set)
            app.processEvents()
            changed.assert_not_called()
        else:
            cab.select("TRAIN", 42)
            assert controller.property("rows") == []
            release.set()
            wait_for(app, lambda: [row["tmccId"] for row in controller.property("rows")] == [9])
        assert threads and all(thread != owner for thread in threads)
        assert len(threads) <= 2
    finally:
        release.set()
        holder.join(1)


def test_missing_train_notification_cannot_apply_rows_to_a_reentrant_new_target(membership):
    app, states, cab, controller = membership
    unavailable = Mock()
    controller.trainUnavailable.connect(unavailable)
    controller.trainUnavailable.connect(lambda _address: cab.select("TRAIN", 42))
    states[CommandScope.TRAIN].pop(41)
    controller.applyStateChanges(frozenset({StateChange(CommandScope.TRAIN, 41)}))
    wait_for(app, lambda: [row["tmccId"] for row in controller.property("rows")] == [9])
    unavailable.assert_called_once_with(41)
    assert cab.tmccId == 42


def test_car_identity_and_deletion_are_applied_only_after_completed_worker_reads(membership):
    app, states, _cab, controller = membership
    state = states[CommandScope.ENGINE][8]
    # Model a completed Base identity update, including the reported fields.
    with state.synchronizer:
        vars(state)["_road_name"] = state.comp_data.road_name = "Changed diner"
        vars(state)["_road_number"] = state.comp_data.road_number = "0088"
    controller.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    wait_for(app, lambda: controller.property("rows")[0]["roadName"] == "Changed diner")
    assert controller.property("rows")[0]["roadNumber"] == "0088"
    states[CommandScope.ENGINE].pop(8)
    controller.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    wait_for(app, lambda: controller.property("rows") == [])


def test_validated_car_deletion_removes_the_cached_tile_immediately(membership):
    app, states, _cab, controller = membership
    states[CommandScope.ENGINE].pop(8)
    controller.forgetClearedTarget("ENGINE", 8)
    assert controller.property("rows") == []
    app.processEvents()
    assert controller.property("rows") == []
