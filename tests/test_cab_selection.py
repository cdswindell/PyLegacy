"""Polling and independent subscriptions use one immutable committed selection."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from threading import Barrier
from unittest.mock import Mock, PropertyMock, patch

import pytest

from src.pytrain.db.accessory_state import AccessoryState
from src.pytrain.db.component_state import ComponentState, RouteState, SwitchState
from src.pytrain.db.component_state_store import ComponentStateStore
from src.pytrain.db.engine_state import EngineState, TrainState
from src.pytrain.protocol.constants import CommandScope
from src.pytrain.selection import CabSelection, CabSelectionMonitor


def test_polling_snapshot_is_atomic_immutable_and_retained_after_later_changes():
    monitor = CabSelectionMonitor()
    assert monitor.current == CabSelection()
    monitor.report_selection("ENGINE", 37)
    first = monitor.current
    monitor.report_selection("TRAIN", 37)
    assert first == CabSelection(CommandScope.ENGINE, 37, 1)
    assert monitor.current == CabSelection(CommandScope.TRAIN, 37, 2)
    assert (monitor.scope, monitor.tmcc_id) == (CommandScope.TRAIN, 37)
    with pytest.raises(FrozenInstanceError):
        setattr(first, "tmcc_id", 99)


def test_multiple_subscriptions_and_duplicate_callables_unsubscribe_independently():
    monitor = CabSelectionMonitor()
    seen = []
    stop_one = monitor.subscribe(seen.append)
    stop_two = monitor.subscribe(seen.append)
    monitor.report_selection("ENGINE", 37)
    assert seen == [monitor.current, monitor.current]
    stop_one()
    stop_one()
    monitor.report_selection("TRAIN", 8)
    assert len(seen) == 3
    assert seen[-1] == monitor.current
    stop_two()
    monitor.report_selection("SWITCH", 4)
    assert len(seen) == 3
    assert monitor.current.scope is CommandScope.SWITCH


def test_callbacks_can_poll_and_unsubscribe_themselves_without_deadlocking():
    monitor = CabSelectionMonitor()
    seen = []

    def changed(selection):
        assert monitor.current is selection
        seen.append(selection)
        stop()

    stop = monitor.subscribe(changed)
    monitor.report_selection("ENGINE", 37)
    monitor.report_selection("ENGINE", 38)
    assert seen == [CabSelection(CommandScope.ENGINE, 37, 1)]


def test_initial_selection_is_delivered_but_identical_updates_are_suppressed():
    monitor = CabSelectionMonitor()
    callback = Mock()
    monitor.subscribe(callback)
    callback.assert_not_called()
    monitor.report_selection("ENGINE", 0)
    monitor.report_selection("ENGINE", 0)
    callback.assert_called_once_with(CabSelection(CommandScope.ENGINE, None, 1))
    monitor.report_selection("TRAIN", 0)
    assert callback.call_count == 2


def test_failed_callback_is_logged_and_does_not_stop_other_subscribers(caplog):
    monitor = CabSelectionMonitor()
    monitor.subscribe(Mock(side_effect=ValueError("broken callback")))
    healthy = Mock()
    monitor.subscribe(healthy)
    monitor.report_selection("TRAIN", 8)
    healthy.assert_called_once_with(monitor.current)
    assert "broken callback" in caplog.text


@pytest.mark.parametrize("cancellation", [KeyboardInterrupt, SystemExit])
def test_callback_cancellation_propagates(cancellation):
    monitor = CabSelectionMonitor()
    monitor.subscribe(Mock(side_effect=cancellation))
    with pytest.raises(cancellation):
        monitor.report_selection("ENGINE", 37)


def test_non_callable_is_rejected_at_subscription_time():
    with pytest.raises(TypeError, match="callable"):
        # Deliberately pass an invalid callback to verify runtime validation.
        # noinspection PyTypeChecker
        CabSelectionMonitor().subscribe(None)


def test_worker_reads_new_snapshot_without_losing_an_earlier_notification():
    monitor = CabSelectionMonitor()
    ready = Barrier(2)

    def worker():
        ready.wait(timeout=5)
        return monitor.wait_for_selection_change(0, timeout=5)

    with ThreadPoolExecutor(max_workers=1) as executor:
        result = executor.submit(worker)
        ready.wait(timeout=5)
        monitor.report_selection("TRAIN", 502)
        assert result.result(timeout=5) is monitor.current
    assert monitor.wait_for_selection_change(0, timeout=0) is monitor.current
    assert monitor.wait_for_selection_change(monitor.current.revision, timeout=0) is None


def test_shutdown_wakes_worker_releases_callbacks_and_supports_a_new_session():
    monitor = CabSelectionMonitor()
    callback = Mock()
    monitor.subscribe(callback)
    monitor.report_selection("ENGINE", 37)
    # Exercise lifecycle ownership without constructing a GUI or network runtime.
    monitor.close()
    assert monitor.current == CabSelection(revision=1)
    assert monitor.wait_for_selection_change(0, timeout=0) is None
    with pytest.raises(RuntimeError, match="closed"):
        monitor.subscribe(callback)
    monitor.begin_session()
    monitor.report_selection("TRAIN", 8)
    callback.assert_called_once_with(CabSelection(CommandScope.ENGINE, 37, 1))
    assert monitor.current == CabSelection(CommandScope.TRAIN, 8, 2)


@pytest.mark.parametrize(
    "scope,state_type",
    [
        (CommandScope.ENGINE, EngineState),
        (CommandScope.TRAIN, TrainState),
        (CommandScope.SWITCH, SwitchState),
        (CommandScope.ROUTE, RouteState),
        (CommandScope.ACC, AccessoryState),
    ],
)
def test_polling_and_callbacks_return_the_actual_component_state_subclass(monkeypatch, scope, state_type):
    state = state_type(scope)
    assert isinstance(state, ComponentState)
    lookup = Mock(return_value=state)
    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    monitor = CabSelectionMonitor()
    observed = []
    monitor.subscribe(lambda selection: observed.append(selection.state))
    monitor.report_selection(scope.name, 37)
    assert observed == [state]
    assert monitor.current.state is state
    assert monitor.active_state is state
    if scope in (CommandScope.ENGINE, CommandScope.TRAIN):
        assert monitor.active_engine_state is state
    else:
        assert monitor.active_engine_state is None
    assert all(call.args == (scope, 37) and call.kwargs == {"create": False} for call in lookup.call_args_list)


def test_saved_selection_resolves_its_own_state_after_another_target_is_selected(monkeypatch):
    engine = EngineState()
    train = TrainState()
    records = {(CommandScope.ENGINE, 37): engine, (CommandScope.TRAIN, 8): train}

    def lookup(scope, address, *, create):
        assert create is False
        return records.get((scope, address))

    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    monitor = CabSelectionMonitor()
    monitor.report_selection("ENGINE", 37)
    saved = monitor.current
    monitor.report_selection("TRAIN", 8)
    assert saved.state is engine
    assert monitor.current.state is train


def test_selection_state_handles_missing_then_loaded_then_deleted_records_without_new_selection(monkeypatch):
    lookup = Mock(return_value=None)
    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    monitor = CabSelectionMonitor()
    notified = Mock()
    monitor.subscribe(notified)
    monitor.report_selection("ENGINE", 37)
    selection = monitor.current
    assert selection.state is None
    state = EngineState()
    lookup.return_value = state
    assert selection.state is state
    with patch.object(EngineState, "is_deleted", new_callable=PropertyMock, return_value=True):
        assert selection.state is None
    assert monitor.current is selection
    assert selection.revision == 1
    notified.assert_called_once_with(selection)
    lookup.assert_called_with(CommandScope.ENGINE, 37, create=False)


@pytest.mark.parametrize("selection", [CabSelection(), CabSelection(CommandScope.ENGINE)])
def test_selection_without_a_target_has_no_state_and_never_queries_the_store(monkeypatch, selection):
    lookup = Mock()
    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    assert selection.state is None
    lookup.assert_not_called()


@pytest.mark.parametrize("scope,address", [(object(), 1), ("ENGINE", True), ("ENGINE", -1), ("TRAIN", 10000)])
def test_invalid_target_leaves_the_previous_snapshot_unchanged(scope, address):
    monitor = CabSelectionMonitor()
    monitor.report_selection("ENGINE", 39)
    previous = monitor.current
    with pytest.raises(ValueError):
        # Deliberately exercise invalid scope and address values at the public boundary.
        # noinspection PyTypeChecker
        monitor.report_selection(scope, address)
    assert monitor.current is previous


def test_shutdown_releases_a_waiting_worker_without_another_selection():
    monitor = CabSelectionMonitor()
    ready = Barrier(2)

    def wait():
        ready.wait(timeout=5)
        return monitor.wait_for_selection_change(0, timeout=5)

    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(wait)
        ready.wait(timeout=5)
        monitor.close()
        assert pending.result(timeout=1) is None
