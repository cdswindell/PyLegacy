"""Sustained feedback makes progress without putting capture or waits on Qt."""

import os
import subprocess
import sys
from dataclasses import replace
from threading import Event, Thread, get_ident
from time import perf_counter, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import launch_controller as launch_module
from pytrain_ui.qt.cab_controller import CabController
from pytrain_ui.qt.cab_snapshot import CabSnapshot
from pytrain_ui.qt.launch_controller import LaunchPadController
from pytrain_ui.qt.snapshot_loader import SnapshotLoader
from tests.ui.test_qt_deck import DECK_CHILD
from tests.ui.test_qt_info_snapshot import wait_for
from tests.ui.test_qt_record_transactions import records as records


def test_continuous_invalidations_publish_progress_and_keep_one_capture_in_flight(records):
    app, _states = records
    reads, results, active, peak = [], [], [], []
    owner = get_ident()

    def read():
        active.append(True)
        peak.append(len(active))
        reads.append(get_ident())
        value = len(reads)
        # Every capture is invalidated by the faster Qt refresh timer.
        sleep(0.025)
        active.pop()
        return value

    loader = SnapshotLoader(read, publish_intermediate=True)
    loader.ready.connect(results.append)
    timer = QTimer()
    timer.setInterval(2)
    timer.timeout.connect(loader.refresh)
    try:
        timer.start()
        wait_for(app, lambda: len(results) >= 6)
        assert timer.isActive(), "Publication must progress before the feedback stream ends"
        assert results == sorted(set(results))
        assert peak and max(peak) == 1
        assert all(thread != owner for thread in reads)
    finally:
        timer.stop()
        loader.close()


@pytest.mark.parametrize("close_pending", [False, True])
def test_launch_model_and_controls_do_not_wait_on_live_engine(records, monkeypatch, close_pending):
    app, states = records
    controller = LaunchPadController(8, request_sender=Mock(), background_refresh=True)
    held, release, entered, finished = Event(), Event(), Event(), Event()
    threads = []
    # Hold the real capture boundary after construction's separately tracked G11.
    # noinspection PyProtectedMember
    read = LaunchPadController._read_live

    def capture(instance):
        threads.append(get_ident())
        entered.set()
        result = read(instance)
        finished.set()
        return result

    def hold():
        with states[CommandScope.ENGINE][8].synchronizer:
            held.set()
            assert release.wait(3)

    monkeypatch.setattr(launch_module.LaunchPadController, "_read_live", capture)
    # The loader owns its original bound read; replace only the test boundary.
    # noinspection PyProtectedMember
    controller._live_loader._read = lambda: capture(controller)
    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        for _ in range(1000):
            controller.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
        wait_for(app, entered.is_set)
        assert controller.property("model")["available"]
        controller.togglePower()
        controller.operate("lights")
        controller.abort()
        assert not finished.is_set()
        if close_pending:
            controller.close()
        release.set()
        wait_for(app, finished.is_set)
        assert threads and all(thread != get_ident() for thread in threads)
    finally:
        release.set()
        holder.join(1)
        controller.close()


def test_populated_cab_application_is_bounded_and_does_not_consult_core(records, monkeypatch):
    _app, states = records
    for address in range(1, 1025):
        if address not in states[CommandScope.ENGINE]:
            states[CommandScope.ENGINE][address].initialize(CommandScope.ENGINE, address)
    cab = CabController(CommandScope.ENGINE, 8, request_sender=Mock(), background_refresh=True)
    try:
        baseline = CabSnapshot()
        updated = CabSnapshot()
        key = (CommandScope.ENGINE, 8)
        frame = updated.frames[key]
        updated.frames[key] = replace(
            frame,
            state=SimpleNamespace(**dict(vars(frame.state), speed=12)),
            view=replace(frame.view, speed=12),
        )
        changed = Mock()
        cab.configurationChanged.connect(changed)
        monkeypatch.setattr(ComponentStateStore, "get_state", Mock(side_effect=AssertionError("Core read on Qt")))
        durations: list[float] = []
        for snapshot in (updated, baseline) * 10:
            started = perf_counter()
            # Apply only already captured data, exactly as the queued worker result does.
            # noinspection PyProtectedMember
            cab.presentation_cache._apply(snapshot)
            durations.append(perf_counter() - started)
        assert len(cab.property("targetLabels")) == 1024
        assert max(durations) < 0.1, f"GUI application exceeded 100 ms: {max(durations):.4f}s"
        # Speed feedback must not rebuild control delegates.
        changed.assert_not_called()
        print(f"1024-record cab application: maximum={max(durations) * 1000:.2f} ms")
    finally:
        cab.close()


# noinspection SpellCheckingInspection
LIVE_LOAD_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event, Thread
from time import monotonic, sleep
from PySide6.QtQml import QQmlEngine
from pytrain.db.state_changes import state_changes
for address in range(9,257):
    state=store.get_state(CommandScope.ENGINE,address)
    state.initialize(CommandScope.ENGINE,address)
    state.comp_data.control_type=2
    state.comp_data.engine_type=0
for address in range(1,99):
    state=store.get_state(CommandScope.ACC,address)
    state.initialize(CommandScope.ACC,address)
engine=store.get_state(CommandScope.ENGINE,1)
engine.comp_data.control_type=2
applications=[]
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    stop=Event()
    def feedback():
        value=0
        while not stop.wait(.004):
            value=value%31+1
            with engine.synchronizer:
                engine.comp_data.speed=value
            state_changes.publish(CommandScope.ENGINE,1)
    worker=Thread(target=feedback,daemon=True)
    def checks():
        window=next(w for w in app.allWindows() if w.isVisible())
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            for pane in (deck.left,deck.right):
                assert pane.cab.selectAddress("ENGINE",1)
                pane.evaluate('window.engineCatalogVisible = false')
            # Warm the newly opened control pages before measuring live feedback;
            # startup/first scene construction remains the separate G11 discussion.
            warm_until=monotonic()+.2
            while monotonic()<warm_until:
                QGuiApplication.processEvents()
                sleep(.002)
            assert not window.grabWindow().isNull()
            worker.start()
            values=set()
            gaps=[]
            latest=monotonic()
            deadline=latest+1.5
            clicked=False
            timings={}
            while monotonic()<deadline:
                QGuiApplication.processEvents()
                now=monotonic()
                gaps.append(now-latest)
                latest=now
                values.add(deck.left.cab.speed)
                if not clicked and len(values)>=3:
                    started=monotonic()
                    other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                    assert other is not None and other.isEnabled()
                    QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                    assert deck.right.workspace.property("activeScope")=="ROUTE"
                    bell=visual_named(deck.left.workspace,"actionControl_bell")
                    assert bell is not None and bell.isEnabled()
                    QTest.mousePress(window,Qt.LeftButton,pos=bell.mapToScene(bell.boundingRect().center()).toPoint())
                    QGuiApplication.processEvents()
                    QTest.mouseRelease(window,Qt.LeftButton,pos=bell.mapToScene(bell.boundingRect().center()).toPoint())
                    assert not bell.property("down")
                    timings["input"]=monotonic()-started
                    started=monotonic()
                    assert not window.grabWindow().isNull()
                    timings["grab"]=monotonic()-started
                    clicked=True
                sleep(.001)
            assert clicked and len(values)>=3, ("Feedback must advance during continuous updates",values)
            print("Load diagnostic",timings,"max_gap",max(gaps),flush=True)
            assert max(gaps)<.25, ("Input event loop stalled under populated feedback",max(gaps))
            print("Populated Deck: speed_values=",len(values),
                  "maximum_event_gap_ms=",round(max(gaps)*1000,2),flush=True)
            assert not stop.is_set()
            window.close()
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            stop.set()
            if worker.ident is not None:
                worker.join(1)
            window.close()
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_populated_deck_keeps_feedback_input_painting_and_close_responsive():
    result = subprocess.run(
        [sys.executable, "-c", LIVE_LOAD_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to refresh GUI snapshot"):
        assert error not in result.stderr, result.stderr
    print(result.stdout.strip())


def test_live_engine_delta_captures_only_affected_records_and_preserves_discovery(records, monkeypatch):
    from pytrain_ui.qt import cab_snapshot, working_set_snapshot
    from pytrain_ui.qt.working_set_snapshot import WorkingSetSnapshot

    _app, states = records
    monkeypatch.setattr(ComponentStateStore, "is_built", lambda: True)
    cab_before = CabSnapshot()
    active_before = WorkingSetSnapshot()
    read = cab_snapshot.detached_state
    seen = []

    def capture(state, copies):
        seen.append(state)
        return read(state, copies)

    store = ComponentStateStore.get()
    store.get_all = Mock(side_effect=AssertionError("Incremental feedback must not enumerate the roster"))
    monkeypatch.setattr(ComponentStateStore, "get", lambda: store)
    monkeypatch.setitem(vars(cab_snapshot), "detached_state", capture)
    monkeypatch.setitem(vars(working_set_snapshot), "detached_state", capture)
    changes = frozenset({StateChange(CommandScope.ENGINE, 8)})
    cab_after = CabSnapshot(cab_before, changes)
    active_after = WorkingSetSnapshot(active_before, changes)
    assert seen == [states[CommandScope.ENGINE][8], states[CommandScope.ENGINE][8]]
    assert cab_after.frames[CommandScope.ENGINE, 9] is cab_before.frames[CommandScope.ENGINE, 9]
    assert active_after.get_state(CommandScope.ENGINE, 9) is active_before.get_state(CommandScope.ENGINE, 9)
    new = states[CommandScope.ENGINE][10]
    new.initialize(CommandScope.ENGINE, 10)
    changes = frozenset({StateChange(CommandScope.ENGINE, 10)})
    assert (CommandScope.ENGINE, 10) in CabSnapshot(cab_after, changes).frames
    assert WorkingSetSnapshot(active_after, changes).get_state(CommandScope.ENGINE, 10) is not None
    del states[CommandScope.ENGINE][8]
    changes = frozenset({StateChange(CommandScope.ENGINE, 8)})
    assert (CommandScope.ENGINE, 8) not in CabSnapshot(cab_after, changes).frames
    assert WorkingSetSnapshot(active_after, changes).get_state(CommandScope.ENGINE, 8) is None
    store.get_all.assert_not_called()


def test_address_availability_scans_lcs_registry_once_for_all_keys(records, monkeypatch):
    from pytrain_ui.qt import state_info_controller
    from pytrain_ui.qt.state_info_controller import StateInfoController

    _app, _states = records
    module = SimpleNamespace(claims=lambda address: address in {8, 9})
    scan = Mock(return_value=[module])
    monkeypatch.setitem(vars(state_info_controller), "occupants", scan)
    monkeypatch.setitem(
        vars(state_info_controller), "occupants_of", Mock(side_effect=AssertionError("Repeated registry scan"))
    )
    # Inspect the worker reader directly to verify the algorithm, not Qt dispatch.
    # noinspection PyProtectedMember
    _engines, addresses = StateInfoController._read_availability()
    assert len(addresses) == 98
    assert addresses[8] == addresses[9] == "lcs" and addresses[7] == "available"
    scan.assert_called_once_with(scope=CommandScope.ACC)


def test_captured_foreign_ramp_claim_expires_without_another_packet(records):
    from time import monotonic

    from pytrain.protocol.sequence.ramp_peer import RampClaim

    app, states = records
    state = states[CommandScope.ENGINE][8]
    claim = RampClaim(CommandScope.ENGINE, 8, "192.0.2.1", 5110, 42)
    state.update(claim.request())
    # Shorten the real Core deadline, preserving its ordinary expiry semantics.
    # noinspection PyProtectedMember
    state._ramp_claim_expires = monotonic() + 0.12
    cab = CabController(CommandScope.ENGINE, 8, request_sender=Mock(), background_refresh=True)
    changed = Mock()
    cab.stateChanged.connect(changed)
    try:
        assert cab.presentation_cache.get(CommandScope.ENGINE, 8).state.is_remote_ramping
        assert cab.property("rampActive")
        wait_for(app, lambda: changed.called)
        assert not cab.property("rampActive")
        view = cab.presentation_cache.get(CommandScope.ENGINE, 8).state
        assert view.ramp_claim is None and not view.is_remote_ramping
        assert changed.called, "The UI must be notified of expiry without another incoming packet"
    finally:
        cab.close()


def test_unchanged_accessory_capture_refreshes_operating_data_without_roster_notification(records):
    from pytrain_ui.qt.accessory_controller import AccessoryCatalogController

    app, _states = records
    controller = AccessoryCatalogController(background_refresh=True)
    changed, operating, completed = Mock(), Mock(), Mock()
    controller.changed.connect(changed)
    controller.operatingChanged.connect(operating)
    # Observe the completed capture rather than depending on a fixed delay.
    # noinspection PyProtectedMember
    controller._loader.ready.connect(completed)
    try:
        controller.reload()
        wait_for(app, lambda: completed.called)
        changed.assert_not_called()
        assert operating.called
    finally:
        controller.close()
