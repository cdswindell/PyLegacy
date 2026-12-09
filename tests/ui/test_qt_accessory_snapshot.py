"""Accessory operating feedback uses detached state without blocking Qt."""

import os
import subprocess
import sys
from threading import Event, Thread, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.gui.controller.lcs_device_registry import AMC2, ASC2
from pytrain.gui.controller.lcs_id_map import LcsOccupant
from pytrain.pdi.amc2_req import Amc2Req
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Amc2Action, Asc2Action, PdiCommand
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum
from pytrain_ui.qt import accessory_controller as module
from pytrain_ui.qt import accessory_snapshot as reads_module
from pytrain_ui.qt.accessory_controller import AccessoryCatalogController
from pytrain_ui.qt.state_snapshot import detached_state
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD


def wait_for(app, predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        app.processEvents()
        sleep(0.002)
    assert predicate()


@pytest.fixture
def operating(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    states = ComponentStateDict(CommandScope.ACC)
    states[25].update(PdiReq.from_bytes(bytes.fromhex("d1461903190000000202020303010100000000000000000077df")))
    for initial_address, mode in ((40, 0), (60, 1)):
        states[initial_address].update(Asc2Req(initial_address, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=mode))
    devices = (
        LcsOccupant(25, AMC2, None, 1, scope=CommandScope.ACC),
        LcsOccupant(40, ASC2, ASC2.mode_for_pdi_mode(0), 8, scope=CommandScope.ACC),
        LcsOccupant(60, ASC2, ASC2.mode_for_pdi_mode(1), 1, scope=CommandScope.ACC),
    )
    monkeypatch.setattr(
        ComponentStateStore,
        "get",
        lambda: SimpleNamespace(get_all=lambda scope: list(states.values()) if scope == CommandScope.ACC else []),
    )
    monkeypatch.setattr(
        ComponentStateStore,
        "get_state",
        lambda scope, address, **_kwargs: states.get(address) if scope == CommandScope.ACC else None,
    )
    monkeypatch.setattr(module.ConfiguredAccessorySet, "from_file", lambda: SimpleNamespace(configured_all=list))
    monkeypatch.setitem(vars(module), "find_file", lambda _name: None)
    monkeypatch.setitem(vars(module), "occupants", lambda **_kwargs: list(devices))
    monkeypatch.setitem(vars(reads_module), "occupants", lambda **_kwargs: list(devices))
    monkeypatch.setitem(
        vars(module),
        "occupants_of",
        lambda address, **_kwargs: [item.at(address) for item in devices if item.claims(address)],
    )
    monkeypatch.setattr(CommandDispatcher, "is_built", lambda: False)
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    sender = Mock()
    controller = AccessoryCatalogController(background_refresh=True, command_sender=sender)
    yield app, controller, states, sender
    controller.close()
    app.processEvents()


def test_motor_snapshot_owns_mutable_feedback(operating):
    _app, _controller, states, _sender = operating
    live = states[25]
    snapshot = detached_state(live)
    original = live.get_motor(1).speed
    snapshot.get_motor(1).speed = 65
    assert live.get_motor(1).speed == original
    assert snapshot.get_motor(1) is not live.get_motor(1)


@pytest.mark.parametrize("close_pending", [False, True])
def test_operating_controls_and_close_use_cached_feedback_during_state_lock(operating, monkeypatch, close_pending):
    app, controller, states, sender = operating
    motor_key = next(row["key"] for row in controller.property("rows") if row["kind"] == "AMC2")
    uncoupler_key = next(row["key"] for row in controller.property("rows") if row["primaryTmccId"] == 60)
    expected = controller.operatingView(motor_key)["motors"]
    held, release, entered, finished = Event(), Event(), Event(), Event()
    owner, threads = get_ident(), []
    capture = reads_module.detached_state

    def read(state):
        if state is states[25]:
            threads.append(get_ident())
            entered.set()
        result = capture(state)
        if state is states[25]:
            finished.set()
        return result

    def hold():
        with states[25].synchronizer:
            held.set()
            assert release.wait(3)
            states[25].get_motor(1).speed = 42

    monkeypatch.setitem(vars(reads_module), "detached_state", read)
    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        # Exercise the same queued operating-only refresh used by feedback.
        # noinspection PyProtectedMember
        controller._refresh_operating()
        wait_for(app, entered.is_set)
        assert controller.operatingView(motor_key)["motors"] == expected
        # Any live lookup on the owner thread would fail this assertion.
        lookup = ComponentStateStore.get_state

        def checked_lookup(*args, **kwargs):
            assert get_ident() != owner
            return lookup(*args, **kwargs)

        monkeypatch.setattr(ComponentStateStore, "get_state", checked_lookup)
        controller.descriptor(motor_key)
        controller.setAmc2Power(motor_key, True, 1, False)
        controller.setAmc2Output(motor_key, True, 2, 50)
        controller.synchronizeAmc2Motors(motor_key)
        controller.toggleQuickAction(40, "ASC2")
        assert controller.requestUncouplerRelays(uncoupler_key)
        assert controller.pulseUncoupler(uncoupler_key, 3)
        assert not finished.is_set()
        if close_pending:
            begin = monotonic()
            controller.close()
            assert monotonic() - begin < 0.2
            assert not finished.is_set()
        release.set()
        wait_for(app, finished.is_set)
        assert threads and all(thread != owner for thread in threads)
        assert sender.submit.call_count >= 6
    finally:
        release.set()
        holder.join(1)


def test_motor_feedback_never_invalidates_the_roster(operating, monkeypatch):
    app, controller, _states, _sender = operating
    roster = Mock()
    updates = Mock()
    controller.changed.connect(roster)
    controller.operatingChanged.connect(updates)
    row_objects = list(controller.property("rows"))
    captures = []
    capture = reads_module.detached_state

    def read(state):
        if state.tmcc_id == 25:
            captures.append(get_ident())
        return capture(state)

    monkeypatch.setitem(vars(reads_module), "detached_state", read)
    for _ in range(1000):
        # Dispatcher callbacks are the integration boundary for real feedback.
        # noinspection PyProtectedMember
        controller._accessory_command(CommandReq.build(TMCC1AuxCommandEnum.RELATIVE_SPEED, 25, -5))
        # noinspection PyProtectedMember
        controller._pdi_command(Amc2Req(25, PdiCommand.AMC2_RX, Amc2Action.MOTOR, motor=0, speed=35))
    wait_for(app, lambda: bool(captures) and updates.call_count > 0)
    assert len(captures) <= 2 and all(thread != get_ident() for thread in captures)
    roster.assert_not_called()
    assert controller.property("rows") == row_objects


# Hold real AMC2 state while using its motor controls and the opposite Deck pane.
# noinspection SpellCheckingInspection
OPERATING_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event,Thread
from time import monotonic,sleep
from PySide6.QtQml import QQmlEngine
from pytrain_ui.qt import accessory_snapshot as reads_module
from pytrain.pdi.pdi_req import PdiReq
applications=[]
def wait_until(predicate):
    deadline=monotonic()+3
    while not predicate() and monotonic()<deadline:
        QGuiApplication.processEvents()
        sleep(.002)
    assert predicate()
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    held,release,entered,finished=Event(),Event(),Event(),Event()
    def checks():
        window=next(w for w in app.allWindows() if w.isVisible())
        holder=None
        original=reads_module.detached_state
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane=deck.left
            catalog=pane.controllers["accessoryCatalogController"]
            state=store.get_state(CommandScope.ACC,25)
            state.update(PdiReq.from_bytes(bytes.fromhex("d1461903190000000202020303010100000000000000000077df")))
            catalog.reload()
            wait_until(lambda: any(row["kind"]=="AMC2" for row in catalog.rows))
            key=next(row["key"] for row in catalog.rows if row["kind"]=="AMC2")
            pane.evaluate('window.changeScope("ACCESSORY", false)')
            pane.evaluate('accessoryCatalog.accessoryRequested("'+key+'")')
            on=visual_named(pane.workspace,"amc2On1")
            assert on.isVisible()
            def hold():
                with state.synchronizer:
                    held.set()
                    assert release.wait(8)
            def capture(value):
                if value is state: entered.set()
                result=original(value)
                if value is state: finished.set()
                return result
            with patch.object(reads_module,"detached_state",capture):
                holder=Thread(target=hold,daemon=True)
                holder.start()
                assert held.wait(1)
                catalog._refresh_operating()
                wait_until(entered.is_set)
                view=catalog.operatingView(key)
                assert len(view["motors"])==2
                point=on.mapToScene(on.boundingRect().center()).toPoint()
                QTest.mouseClick(window,Qt.LeftButton,pos=point)
                sleep(.03)
                QTest.mouseClick(window,Qt.LeftButton,pos=point)
                wait_until(lambda: catalog.operatingView(key)["motors"][0]["level"]==100)
                sync=visual_named(pane.workspace,"amc2SynchronizeMotors")
                QTest.mouseClick(window,Qt.LeftButton,pos=sync.mapToScene(sync.boundingRect().center()).toPoint())
                wait_until(lambda: catalog.operatingView(key)["motors"][1]["level"]==100)
                other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                assert deck.right.workspace.property("activeScope")=="ROUTE"
                assert not finished.is_set()
                assert not window.grabWindow().isNull()
                window.close()
                assert not window.isVisible() and not finished.is_set()
                release.set()
                wait_until(finished.is_set)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            if holder is not None: holder.join(1)
            window.close()
            app.quit()
    QTimer.singleShot(200,checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_native_deck_operating_snapshot_does_not_block_both_panes():
    result = subprocess.run(
        [sys.executable, "-c", OPERATING_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
