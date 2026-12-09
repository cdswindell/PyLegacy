"""Cab presentation and intent capture stay usable while Core work is blocked."""

import gc
import os
import subprocess
import sys
from threading import Event, Thread, get_ident
from types import SimpleNamespace
from unittest.mock import Mock
from weakref import ref

import pytest

pytest.importorskip("PySide6")

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain_ui.adapters.state import snapshot_from_state
from pytrain_ui.qt import cab_controller
from pytrain_ui.qt import cab_commands as commands_module
from pytrain_ui.qt import cab_snapshot as snapshot_module
from pytrain_ui.qt.cab_commands import CabIntent, CabThrottleIntent
from pytrain_ui.qt.cab_controller import CabController
from pytrain_ui.qt.command_sender import QueuedCommandSender
from tests.ui.test_qt_cab_selection import DelayedStateAdapter
from tests.ui.test_qt_info_snapshot import wait_for
from tests.ui.test_qt_record_transactions import records as records
from tests.ui.test_qt_working_set_snapshot import WORKING_SET_CHILD


@pytest.fixture
def captured_cab(records):
    app, states = records
    sender = QueuedCommandSender(coalesce_throttles=False)
    cab = CabController(CommandScope.ENGINE, 8, request_sender=sender.submit, background_refresh=True)
    yield app, states, cab, sender
    cab.close()
    sender.close()
    app.processEvents()


def test_captured_cab_matches_live_view_and_owns_computed_inputs(captured_cab):
    _app, states, cab, _sender = captured_cab
    frame = cab.presentation_cache.get(CommandScope.ENGINE, 8)
    assert frame.view == snapshot_from_state(states[CommandScope.ENGINE][8])
    assert frame.state is not states[CommandScope.ENGINE][8]
    assert frame.state.comp_data is not states[CommandScope.ENGINE][8].comp_data
    assert cab.tmccId == 8 and cab.scope == "ENGINE"
    assert cab.property("speedMax") == frame.view.speed_max
    assert cab.property("infoModel") and cab.property("actionModel")


@pytest.mark.parametrize("close_pending", [False, True])
def test_cab_queries_navigation_car_setup_and_close_do_not_wait_for_component(captured_cab, monkeypatch, close_pending):
    app, states, cab, _sender = captured_cab
    held, release, entered, finished = Event(), Event(), Event(), Event()
    threads = []
    original = snapshot_module.detached_state

    def capture(state, copies):
        if state is states[CommandScope.ENGINE][8]:
            entered.set()
            threads.append(get_ident())
        result = original(state, copies)
        if state is states[CommandScope.ENGINE][8]:
            finished.set()
        return result

    def hold():
        with states[CommandScope.ENGINE][8].synchronizer:
            held.set()
            assert release.wait(3)

    monkeypatch.setitem(vars(snapshot_module), "detached_state", capture)
    holder = Thread(target=hold)
    holder.start()
    car = None
    try:
        assert held.wait(1)
        for _ in range(1000):
            cab.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
        wait_for(app, entered.is_set)
        owner = get_ident()

        def forbidden(*_args, **_kwargs):
            assert get_ident() != owner, "Qt must read the cab cache"
            return None

        monkeypatch.setattr(ComponentStateStore, "get_state", forbidden)
        metadata = cab.metaObject()
        for index in range(metadata.propertyCount()):
            assert metadata.property(index).read(cab) is not None or metadata.property(index).name() == "parent"
        assert cab.selectAddress("ENGINE", 9) and cab.tmccId == 9
        assert cab.restoreScope("ENGINE")
        car = CabController(CommandScope.ENGINE, 8, request_sender=Mock(), presentation_cache=cab.presentation_cache)
        assert car.tmccId == 8 and car.property("infoModel")
        car.close()
        if close_pending:
            cab.close()
        assert not finished.is_set()
        release.set()
        wait_for(app, finished.is_set)
        assert threads and all(thread != owner for thread in threads)
    finally:
        release.set()
        holder.join(1)
        if car is not None:
            car.close()


def test_cab_preparation_is_ordered_off_owner_and_keeps_captured_target(captured_cab, monkeypatch):
    app, states, cab, _sender = captured_cab
    entered, release, finished = Event(), Event(), Event()
    calls, threads = [], []
    original = commands_module.PyTrainCabStateAdapter

    def adapter(scope, address, **kwargs):
        threads.append(get_ident())
        if address == 8:
            entered.set()
            assert release.wait(2)
        return original(scope, address, **kwargs)

    def perform(_adapter, key):
        calls.append((_adapter.state.tmcc_id, key))
        if len(calls) == 2:
            finished.set()
        return True

    monkeypatch.setitem(vars(commands_module), "PyTrainCabStateAdapter", adapter)
    monkeypatch.setattr(commands_module.PyTrainCabCommandAdapter, "perform", perform)
    try:
        cab.triggerAction("reset")
        assert entered.wait(1)
        assert cab.selectAddress("ENGINE", 9)
        cab.triggerAction("reset")
        app.processEvents()
        assert not calls and not finished.is_set()
        release.set()
        wait_for(app, finished.is_set)
        assert calls == [(8, "reset"), (9, "reset")]
        assert threads and all(thread != get_ident() for thread in threads)
        assert states[CommandScope.ENGINE][8] is not states[CommandScope.ENGINE][9]
    finally:
        release.set()


def test_delayed_intent_rejects_replaced_record(captured_cab, monkeypatch):
    _app, states, cab, _sender = captured_cab
    expected = cab.presentation_cache.get(CommandScope.ENGINE, 8).live
    intent = CabIntent(CommandScope.ENGINE, 8, expected, "bell", ())
    replacement = SimpleNamespace(is_deleted=False)
    monkeypatch.setattr(ComponentStateStore, "get_state", lambda *_args, **_kwargs: replacement)
    with pytest.raises(ValueError, match="removed or replaced"):
        intent.send()
    assert expected is states[CommandScope.ENGINE][8]


def test_throttle_preparation_failure_does_not_abandon_target_worker(captured_cab, monkeypatch, caplog):
    app, states, _cab, _ordinary = captured_cab
    sender = QueuedCommandSender()
    delivered = Event()
    threads = []

    def build(address, speed, scope):
        threads.append(get_ident())
        assert (scope, address, speed) == (CommandScope.ENGINE, 8, 12)
        return SimpleNamespace(send=lambda **_kwargs: delivered.set())

    monkeypatch.setitem(vars(commands_module), "RampSpeedReq", build)
    try:
        sender.submit(CabThrottleIntent(CommandScope.ENGINE, 8, 11, object()))
        wait_for(app, lambda: "Unable to prepare Deck throttle intent" in caplog.text)
        sender.submit(CabThrottleIntent(CommandScope.ENGINE, 8, 12, states[CommandScope.ENGINE][8]))
        wait_for(app, delivered.is_set)
        assert threads and all(thread != get_ident() for thread in threads)
    finally:
        sender.close()


def test_missing_new_target_waits_for_capture_without_creating_core_state(captured_cab):
    app, states, cab, _sender = captured_cab
    new = states[CommandScope.ENGINE][10]
    new.initialize(CommandScope.ENGINE, 10)
    assert cab.selectAddress("ENGINE", 10)
    wait_for(app, lambda: cab.tmccId == 10)
    assert cab.scope == "ENGINE"


def test_retirement_callbacks_do_not_own_the_qt_cab(records, monkeypatch):
    _app, _states = records
    entered, release = Event(), Event()
    ports = []

    def adapter(scope, address):
        port = DelayedStateAdapter(scope, address)
        subscribe = port.subscribe

        def listen(callback):
            unsubscribe = subscribe(callback)

            def retire():
                entered.set()
                assert release.wait(2)
                unsubscribe()

            return retire

        port.subscribe = listen
        ports.append(port)
        return port

    monkeypatch.setitem(vars(cab_controller), "PyTrainCabStateAdapter", adapter)
    cab = CabController(CommandScope.ENGINE, 8)
    owner = ref(cab)
    try:
        cab.close()
        assert entered.wait(1)
        del cab
        gc.collect()
        assert owner() is None, "Retirement must not destroy the Qt cab on its worker"
        assert ports[0].listener is not None
    finally:
        release.set()


# noinspection SpellCheckingInspection
CAB_CAPTURE_CHILD = (
    WORKING_SET_CHILD.replace("working_set_snapshot", "cab_snapshot")
    .replace('selection=deck.left.controllers["selectedEngineController"]', "selection=cab")
    .replace("selection.applyTrainStateChanges", "selection.applyStateChanges")
)


@pytest.mark.qt_gui
def test_cab_capture_keeps_real_deck_input_painting_and_close_responsive():
    result = subprocess.run(
        [sys.executable, "-c", CAB_CAPTURE_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
