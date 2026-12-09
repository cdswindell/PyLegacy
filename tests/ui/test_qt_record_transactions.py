"""Record transactions preserve targets and drafts without waiting on Qt."""

import os
import subprocess
import sys
from threading import Event, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import state_info_controller as info_module
from pytrain_ui.qt import ops_controller as ops_module
from pytrain_ui.qt.background_tasks import BackgroundTasks
from pytrain_ui.qt.ops_controller import OpsController
from pytrain_ui.qt.state_info_controller import StateInfoController
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD


def wait_for(app, predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        app.processEvents()
        sleep(0.002)
    assert predicate()


@pytest.fixture
def records(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    states = {
        scope: ComponentStateDict(scope)
        for scope in (CommandScope.ENGINE, CommandScope.ACC, CommandScope.SWITCH, CommandScope.ROUTE)
    }
    for scope in (CommandScope.ENGINE, CommandScope.ACC, CommandScope.SWITCH):
        for initial_address in (8, 9):
            state = states[scope][initial_address]
            state.initialize(scope, initial_address)
            state.comp_data.road_name = f"Test {initial_address}"
            state.comp_data.road_number = str(initial_address).zfill(4)

    def lookup(scope, address, create=False):
        group = states.get(scope, {})
        return group[address] if create else group.get(address)

    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    monkeypatch.setattr(
        ComponentStateStore, "get", lambda: SimpleNamespace(get_all=lambda scope: list(states.get(scope, {}).values()))
    )
    monkeypatch.setattr(CommandDispatcher, "get", lambda: Mock())
    monkeypatch.setattr(CommandDispatcher, "is_built", lambda: False)
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    monkeypatch.setitem(vars(info_module), "occupants_of", lambda *_args, **_kwargs: [])
    monkeypatch.setitem(vars(ops_module), "occupants_of", lambda *_args, **_kwargs: [])
    return app, states


def test_background_transactions_keep_fifo_and_deliver_results_on_owner_thread(records):
    app, _ = records
    entered, release, sent = Event(), Event(), Event()
    calls, results = [], []
    tasks = BackgroundTasks()

    def first():
        calls.append((1, get_ident()))
        entered.set()
        assert release.wait(2)
        return "first"

    def second():
        calls.append((2, get_ident()))
        sent.set()
        raise OSError("offline")

    def complete(value, error):
        results.append((value, error, get_ident()))

    try:
        tasks.submit(first, complete)
        tasks.submit(second, complete)
        assert entered.wait(1) and not sent.is_set()
        app.processEvents()
        release.set()
        wait_for(app, lambda: len(results) == 2)
        assert [number for number, _ in calls] == [1, 2]
        assert all(thread != get_ident() for _, thread in calls)
        assert results[0] == ("first", None, get_ident())
        assert results[1][0] is None and str(results[1][1]) == "offline" and results[1][2] == get_ident()
    finally:
        release.set()
        tasks.close()


@pytest.mark.parametrize("action", ["field", "identity", "create", "add", "address", "read"])
def test_info_transactions_return_before_delivery_and_ignore_completion_after_navigation(records, monkeypatch, action):
    app, states = records
    entered, release, sent = Event(), Event(), Event()
    threads, requests, completed = [], [], []

    def transport(request, **_kwargs):
        threads.append(get_ident())
        requests.append(request)
        entered.set()
        assert release.wait(2)
        sent.set()

    monkeypatch.setattr(BaseReq, "process_sync_reqs", transport)
    monkeypatch.setattr(CommandReq, "send", transport)
    monkeypatch.setattr(PdiReq, "send", transport)
    controller = StateInfoController()
    controller.actionFinished.connect(lambda *args: completed.append(args))
    try:
        if action == "field":
            controller.openFor("ENGINE", 8, False)
            assert controller.edit("name", "New locomotive")
        elif action == "identity":
            controller.openFor("ACC", 8, False, "TMCC")
            assert controller.saveAccessoryIdentity({"name": "New accessory"})
        elif action == "create":
            controller.openFor("ENGINE", 7, True)
            assert controller.edit("name", "Draft engine")
            controller.create()
        elif action == "add":
            controller.openFor("ACC", 0, True)
            assert controller.addAccessory(7, "New accessory", "7", False)
        elif action == "address":
            assert controller.programEngineAddress(8) == ""
        else:
            states[CommandScope.ACC][8].comp_data.road_name = ""
            states[CommandScope.ACC][8].comp_data.road_number = ""
            controller.openFor("ACC", 8, False, "TMCC")
        assert entered.wait(1)
        controller.refresh(False)
        assert controller.property("model")["busy"] and not sent.is_set()
        controller.close()
        controller.openFor("ENGINE", 9, False)
        assert controller.property("model")["tmccId"] == 9
        assert not controller.property("model")["busy"]
        release.set()
        wait_for(app, sent.is_set)
        app.processEvents()
        assert controller.property("model")["tmccId"] == 9 and not completed
        assert threads and all(thread != get_ident() for thread in threads)
        captured = requests[0]
        if isinstance(captured, list):
            assert all(request.tmcc_id == (7 if action == "create" else 8) for request in captured)
        else:
            assert captured.tmcc_id == (7 if action == "add" else 8)
    finally:
        release.set()
        controller.shutdown()


def test_info_save_failure_preserves_fields_and_allows_retry(records, monkeypatch):
    app, _ = records
    controller = StateInfoController()
    controller.openFor("ACC", 8, False, "TMCC")
    monkeypatch.setattr(BaseReq, "process_sync_reqs", Mock(side_effect=OSError("offline")))
    try:
        assert controller.saveAccessoryIdentity({"name": "Keep this draft"})
        wait_for(app, lambda: not controller.property("model")["busy"])
        assert controller.property("model")["editable"]
        assert "offline" in controller.property("model")["status"]
        assert controller.property("model")["tmccId"] == 8
        delivered = Mock()
        monkeypatch.setattr(BaseReq, "process_sync_reqs", delivered)
        assert controller.saveAccessoryIdentity({"name": "Keep this draft"})
        wait_for(app, lambda: not controller.property("model")["busy"])
        delivered.assert_called_once()
        assert {row["key"]: row["value"] for row in controller.property("model")["identity"]} == {
            "name": "Keep this draft",
            "number": "0008",
        }
    finally:
        controller.shutdown()


@pytest.mark.parametrize("action", ["identity", "address", "route"])
def test_ops_transactions_return_while_delivery_is_blocked_and_close_does_not_join(records, monkeypatch, action):
    app, _ = records
    entered, release, sent = Event(), Event(), Event()
    threads, completions = [], []

    def transport(_request, **_kwargs):
        threads.append(get_ident())
        entered.set()
        assert release.wait(2)
        sent.set()

    monkeypatch.setattr(BaseReq, "process_sync_reqs", transport)
    monkeypatch.setattr(CommandReq, "send", transport)
    scope = CommandScope.ROUTE if action == "route" else CommandScope.SWITCH
    controller = OpsController(scope)
    controller.editFinished.connect(lambda *args: completions.append(args))
    try:
        if action == "route":
            controller.openNewRouteBuilder()
            assert controller.assignRouteBuilderId(7) == ""
            assert controller.addRouteComponent("SWITCH", 8) == ""
            assert controller.saveRouteBuilder("New route", "7") == ""
            assert controller.routeBuilderOpen
        elif action == "identity":
            assert controller.saveSwitchIdentity(8, "New switch", "8") == ""
        else:
            assert controller.programSwitchAddress(8) == ""
        assert entered.wait(1) and controller.editBusy
        app.processEvents()
        assert not sent.is_set()
        controller.close()
        assert not sent.is_set()
        release.set()
        wait_for(app, sent.is_set)
        app.processEvents()
        assert not completions
        assert all(thread != get_ident() for thread in threads)
    finally:
        release.set()
        controller.close()


# Verify a real editor's close and the other pane while identity writes are blocked.
# noinspection SpellCheckingInspection
TRANSACTION_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event
from time import monotonic, sleep
from PySide6.QtQml import QQmlEngine
from pytrain.pdi.base_req import BaseReq
def wait_until(predicate):
    deadline=monotonic()+3
    while not predicate() and monotonic()<deadline:
        QGuiApplication.processEvents()
        sleep(.002)
    assert predicate()
applications=[]
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    entered,release,done=Event(),Event(),Event()
    def checks():
        window=next(w for w in app.allWindows() if w.isVisible())
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane=deck.left
            info=pane.controllers["stateInfoController"]
            pane.evaluate('window.openStateInfo("ENGINE",1,false,"",false)')
            QTest.qWait(40)
            wait_until(lambda: bool(info.model.get("editable")))
            def transport(*_args,**_kwargs):
                entered.set()
                assert release.wait(8)
                done.set()
            with patch.object(BaseReq,"process_sync_reqs",transport):
                assert info.edit("name","Queued locomotive")
                wait_until(entered.is_set)
                assert info.model["busy"]
                close=visual_named(pane.workspace,"closeStateInfoButton")
                assert close is not None and close.isVisible() and close.isEnabled()
                QTest.mouseClick(window,Qt.LeftButton,pos=close.mapToScene(close.boundingRect().center()).toPoint())
                assert not pane.workspace.property("stateInfoVisible")
                other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                assert deck.right.workspace.property("activeScope")=="ROUTE"
                assert not done.is_set() and not window.grabWindow().isNull()
                release.set()
                wait_until(done.is_set)
                assert not pane.workspace.property("stateInfoVisible") and info.model=={}
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            window.close()
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_real_info_editor_and_opposite_pane_work_during_blocked_save():
    result = subprocess.run(
        [sys.executable, "-c", TRANSACTION_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


def test_route_completion_does_not_discard_later_draft_changes(records, monkeypatch):
    app, _ = records
    entered, release, sent = Event(), Event(), Event()

    def transport(_requests, **_kwargs):
        entered.set()
        assert release.wait(2)
        sent.set()

    monkeypatch.setattr(BaseReq, "process_sync_reqs", transport)
    controller = OpsController(CommandScope.ROUTE)
    finished = Mock()
    controller.editFinished.connect(finished)
    try:
        controller.openNewRouteBuilder()
        assert controller.assignRouteBuilderId(7) == ""
        assert controller.addRouteComponent("SWITCH", 8) == ""
        assert controller.saveRouteBuilder("New route", "7") == ""
        assert entered.wait(1)
        assert controller.addRouteComponent("SWITCH", 9) == ""
        release.set()
        wait_for(app, lambda: not controller.editBusy)
        assert sent.is_set() and controller.routeBuilderOpen
        assert [row["tmccId"] for row in controller.property("routeComponents")] == [8, 9]
        finished.assert_not_called()
    finally:
        release.set()
        controller.close()
