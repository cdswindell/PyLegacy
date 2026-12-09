"""Switch commands and emergency halt delivery cannot hold Qt's input loop."""

import os
import subprocess
import sys
from threading import Event, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum, TMCC1SwitchCommandEnum
from pytrain_ui.qt.accessory_controller import AccessoryCatalogController
from pytrain_ui.qt import accessory_controller as accessory_module
from pytrain_ui.qt.ops_controller import OpsController
from pytrain_ui.qt import cab_controller as cab_module
from tests.ui.test_qt_cab_selection import DelayedStateAdapter
from tests.ui.test_qt_switch_filters import FILTER_CHILD


@pytest.fixture
def states(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    # Isolate real state objects so the fixture cannot leave records in later tests.
    # noinspection PyProtectedMember
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    store = ComponentStateStore.build()
    switch = store.get_state(CommandScope.SWITCH, 1)
    assert switch is not None
    switch.initialize(CommandScope.SWITCH, 1)
    switch.update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 1))
    accessory = store.get_state(CommandScope.ACC, 10)
    assert accessory is not None
    accessory.initialize(CommandScope.ACC, 10)
    monkeypatch.setattr(
        accessory_module.ConfiguredAccessorySet, "from_file", lambda: SimpleNamespace(configured_all=list)
    )
    monkeypatch.setitem(vars(accessory_module), "occupants", lambda **_kwargs: [])
    monkeypatch.setitem(vars(accessory_module), "occupants_of", lambda *_args, **_kwargs: [])
    yield store, app


@pytest.mark.parametrize("entry", ["selected", "explicit", "toggle", "halt"])
def test_standalone_switch_commands_and_close_do_not_wait_for_delivery(states, monkeypatch, entry):
    _store, app = states
    started, release, finished = Event(), Event(), Event()
    delivered = []

    def send(request):
        delivered.append((get_ident(), request.command, request.address))
        started.set()
        release.wait(2)
        finished.set()

    monkeypatch.setattr(CommandReq, "send", send)
    controller = OpsController(CommandScope.SWITCH)
    try:
        controller.select(1)
        if entry == "selected":
            controller.operate("THRU")
        elif entry == "explicit":
            controller.operateSwitch(1, "OUT")
        elif entry == "toggle":
            controller.toggleSwitch(1)
        else:
            controller.halt()
        assert started.wait(1)
        assert not finished.is_set() and delivered[0][0] != get_ident()
        expected = {
            "selected": TMCC1SwitchCommandEnum.THRU,
            "explicit": TMCC1SwitchCommandEnum.OUT,
            "toggle": TMCC1SwitchCommandEnum.OUT,
            "halt": TMCC1HaltCommandEnum.HALT,
        }[entry]
        assert delivered[0][1] == expected
        app.processEvents()
        controller.close()
        assert not finished.is_set(), "Closing must not join a blocked sender"
    finally:
        release.set()
        controller.close()
        assert finished.wait(1)


def test_standalone_accessory_halt_bypasses_its_blocked_normal_sender(states, monkeypatch):
    _store, app = states
    started, release, halted = Event(), Event(), Event()
    halt_threads = []

    def send(request):
        if request.command == TMCC1HaltCommandEnum.HALT:
            halt_threads.append(get_ident())
            halted.set()
        else:
            started.set()
            release.wait(2)

    monkeypatch.setattr(CommandReq, "send", send)
    controller = AccessoryCatalogController()
    try:
        controller.tmccCommand("acc:10", 10, "NUMERIC", 2)
        assert started.wait(1)
        controller.halt()
        assert halted.wait(1)
        assert len(halt_threads) == 1 and halt_threads[0] != get_ident()
        assert not release.is_set()
        app.processEvents()
        controller.close()
        assert not release.is_set()
    finally:
        release.set()
        controller.close()


def test_standalone_cab_halt_and_close_do_not_wait_for_transport(states, monkeypatch):
    _store, app = states
    started, release, finished = Event(), Event(), Event()
    threads = []
    monkeypatch.setitem(vars(cab_module), "PyTrainCabStateAdapter", DelayedStateAdapter)

    def send(request):
        assert request.command == TMCC1HaltCommandEnum.HALT
        threads.append(get_ident())
        started.set()
        release.wait(2)
        finished.set()

    monkeypatch.setattr(CommandReq, "send", send)
    controller = cab_module.CabController(CommandScope.ENGINE, 1, remember_initial=False)
    try:
        controller.halt()
        assert started.wait(1)
        assert len(threads) == 1 and threads[0] != get_ident()
        app.processEvents()
        controller.close()
        assert not finished.is_set()
    finally:
        release.set()
        controller.close()
        assert finished.wait(1)


# Use the actual shared UI and sender; embedded Qt API names retain their spelling.
# noinspection SpellCheckingInspection
SAFETY_CHILD = (
    FILTER_CHILD[: FILTER_CHILD.index("def app_factory(argv):")]
    + r"""
from threading import Event, get_ident
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum

applications = []
def app_factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    started, release, finished, halted = Event(), Event(), Event(), Event()
    def checks():
        window = next(w for w in app.allWindows() if w.property("activeScope") is not None)
        try:
            workspace = window.property("workspace")
            context = QQmlEngine.contextForObject(workspace.childItems()[0])
            switches = context.contextProperty("switchOpsController")
            gui_thread = get_ident()
            halt_threads = []
            def evaluate(source):
                expression = QQmlExpression(context,workspace,source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0] if isinstance(result,tuple) else result
            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)
            def wait_for(predicate):
                for _ in range(150):
                    if predicate(): return
                    pump_events(10)
                assert predicate()
            def send(request, **_kwargs):
                if request.command == TMCC1HaltCommandEnum.HALT:
                    assert request.as_bytes == bytes.fromhex("fe ff ff")
                    halt_threads.append(get_ident())
                    halted.set()
                elif request.command in (TMCC1SwitchCommandEnum.THRU,TMCC1SwitchCommandEnum.OUT):
                    started.set()
                    assert release.wait(10)
                    finished.set()
            with patch.object(CommandReq,"send",send):
                for profile,width,height in (("pi",720,1280),("pycab",720,1280),("deck",639,800)):
                    window.resize(width,height+44)
                    workspace.setProperty("previewProfile",profile)
                    workspace.setProperty("previewWidth",width)
                    workspace.setProperty("previewHeight",height)
                    started.clear(); release.clear(); finished.clear()
                    switches.operateSwitch(2,"THRU")
                    wait_for(started.is_set)
                    for scope in ("SWITCH","ROUTE","ACCESSORY","ENGINE"):
                        evaluate('window.changeScope("'+scope+'",false)')
                        if scope == "ENGINE":
                            evaluate('window.engineCatalogVisible=false; cabMenu.open()')
                        else:
                            view = {"SWITCH":"switchOpsView","ROUTE":"routeOpsView",
                                    "ACCESSORY":"accessoryCatalog"}[scope]
                            evaluate(view+'.openSearchSort()')
                        pump_events(40)
                        stop = next(item for item in descendants(window.contentItem())
                                    if item.objectName()=="allStopButton" and item.isVisible())
                        assert stop.isEnabled()
                        before = len(halt_threads)
                        halted.clear()
                        QTest.mouseClick(window,Qt.LeftButton,
                            pos=stop.mapToScene(stop.boundingRect().center()).toPoint())
                        wait_for(halted.is_set)
                        assert len(halt_threads) == before + 1
                        assert not finished.is_set(), (profile,scope,"Ordinary transport must remain blocked")
                        assert halt_threads[-1] != gui_thread
                        assert not window.grabWindow().isNull()
                        evaluate('window.closeOpenPanels()')
                    release.set()
                    wait_for(finished.is_set)
                assert len(halt_threads) == 12, "Each Stop press must send one global halt"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            window.close()
            app.exit(1 if failures else 0)
    QTimer.singleShot(200,checks)
    return app
"""
    + FILTER_CHILD[FILTER_CHILD.index('with (\n    patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_every_scope_all_stop_delivers_during_blocked_switch_transport_and_popups():
    result = subprocess.run(
        [sys.executable, "-c", SAFETY_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
