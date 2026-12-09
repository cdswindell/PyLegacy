"""Route requests stay visible until alignment feedback or a bounded timeout."""

import os
import subprocess
import sys
from threading import Event, get_ident
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QTest

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.comp_data import RouteData
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import RouteComponent
from pytrain.db.state_changes import StateChange
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SwitchCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2RouteCommandEnum
from pytrain_ui.qt import ops_controller as module
from tests.ui.test_qt_switch_filters import FILTER_CHILD


@pytest.fixture
def routes(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    monkeypatch.setattr(CommandReq, "send", Mock())
    # Keep this fixture's real store out of later tests that substitute store methods.
    # noinspection PyProtectedMember
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    store = ComponentStateStore.build()
    for address in (1, 2):
        switch = store.get_state(CommandScope.SWITCH, address)
        assert switch is not None
        switch.initialize(CommandScope.SWITCH, address)
        switch.update(CommandReq.build(TMCC1SwitchCommandEnum.OUT, address))
        data = RouteData(None, address + 10)
        data.road_name = f"Test route {address + 10}"
        data.components = [RouteComponent(address, 0)]
        request = BaseReq(address + 10, PdiCommand.BASE_MEMORY, scope=CommandScope.ROUTE, data_bytes=data.as_bytes())
        route = store.get_state(CommandScope.ROUTE, address + 10)
        assert route is not None
        route.update(BaseReq(request.as_bytes))
    requests = []
    controller = module.OpsController(CommandScope.ROUTE, request_sender=requests.append)
    yield controller, requests, store, app
    controller.close()


def test_pending_routes_capture_both_entry_paths_and_settle_independently(routes):
    controller, requests, store, _app = routes
    controller.fireRoute(11)
    controller.select(12)
    controller.operate("SET")
    assert controller.pendingRouteIds == [11, 12]
    assert [(request.command, request.address) for request in requests] == [
        (TMCC2RouteCommandEnum.FIRE, 11),
        (TMCC2RouteCommandEnum.FIRE, 12),
    ]
    store.get_state(CommandScope.SWITCH, 1).update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 1))
    controller.applyStateChanges(frozenset({StateChange(CommandScope.ROUTE, 11)}))
    assert controller.pendingRouteIds == [12]
    assert next(row for row in controller.rows if row["tmccId"] == 11)["stateText"] == "Aligned"
    ComponentStateStore.delete_state(store.get_state(CommandScope.ROUTE, 12))
    controller.reload()
    assert controller.pendingRouteIds == []


def test_repeat_requests_restart_only_their_own_timeout_without_gui_state_reads(routes, monkeypatch):
    controller, _requests, _store, _app = routes
    clock = Mock(return_value=100.0)
    monkeypatch.setitem(vars(module), "monotonic", clock)
    controller.fireRoute(11)
    controller.fireRoute(12)
    clock.return_value = 105.0
    controller.fireRoute(12)
    # Expiration must use its local deadline, not acquire a component-state lock.
    monkeypatch.setattr(ComponentStateStore, "get_state", Mock(side_effect=AssertionError("GUI state read")))
    clock.return_value = 111.0
    QTest.qWait(130)
    assert controller.pendingRouteIds == [12]
    clock.return_value = 116.0
    QTest.qWait(130)
    assert controller.pendingRouteIds == []


def test_invalid_closed_and_failed_requests_do_not_leave_pending_feedback(routes, monkeypatch):
    controller, requests, _store, _app = routes
    controller.fireRoute(99)
    assert not requests and not controller.pendingRouteIds
    monkeypatch.setattr(CommandReq, "build", Mock(side_effect=RuntimeError("Cannot build request")))
    with pytest.raises(RuntimeError, match="Cannot build request"):
        controller.fireRoute(11)
    assert controller.pendingRouteIds == []
    controller.close()
    controller.fireRoute(12)
    assert controller.pendingRouteIds == []


def test_standalone_route_controller_never_waits_for_its_owned_sender_on_close(routes, monkeypatch):
    _injected, _requests, _store, app = routes
    started, release, finished = Event(), Event(), Event()
    threads = []

    def send(_request):
        threads.append(get_ident())
        started.set()
        release.wait(2)
        finished.set()

    monkeypatch.setattr(CommandReq, "send", send)
    controller = module.OpsController(CommandScope.ROUTE)
    try:
        controller.fireRoute(11)
        assert started.wait(1)
        assert not finished.is_set()
        assert len(threads) == 1 and threads[0] != get_ident()
        app.processEvents()
        controller.close()
        assert not finished.is_set(), "Closing must not join a blocked route sender"
    finally:
        release.set()
        controller.close()
        assert finished.wait(1)


# Reuse the actual application and hardware-isolated stores; Qt API spelling is fixed.
# noinspection SpellCheckingInspection
ROUTE_FEEDBACK_CHILD = (
    FILTER_CHILD[: FILTER_CHILD.index("def app_factory(argv):")]
    + r"""
from threading import Event, get_ident
from time import monotonic
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2RouteCommandEnum

applications = []
def app_factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    release, started, finished = Event(), Event(), Event()
    def checks():
        window = next(w for w in app.allWindows() if w.property("activeScope") is not None)
        try:
            workspace = window.property("workspace")
            context = QQmlEngine.contextForObject(workspace.childItems()[0])
            controller = context.contextProperty("routeOpsController")
            gui_thread = get_ident()
            delivery_threads = []
            def evaluate(source):
                expression = QQmlExpression(context,workspace,source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0] if isinstance(result,tuple) else result
            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)
            def named(name):
                return next(item for item in descendants(workspace) if item.objectName()==name and item.isVisible())
            def wait_for(predicate):
                for _ in range(100):
                    if predicate(): return
                    QTest.qWait(10)
                assert predicate()
            def row_data(item):
                value = item.property("rowData")
                return value.toVariant() if hasattr(value,"toVariant") else value
            def send(request, **_kwargs):
                if request.command == TMCC2RouteCommandEnum.FIRE:
                    delivery_threads.append(get_ident())
                    started.set()
                    release.wait(10)
                    finished.set()
            evaluate('routeOpsView.rowPreferences.setPreferredSize("large")')
            with patch.object(CommandReq,"send",send):
                for profile,width,height in (("pi",720,1280),("pycab",720,1280),("deck",639,800)):
                    window.resize(width,height+44)
                    workspace.setProperty("previewProfile",profile)
                    workspace.setProperty("previewWidth",width)
                    workspace.setProperty("previewHeight",height)
                    evaluate('window.changeScope("ROUTE",false)')
                    store.get_state(CommandScope.SWITCH,2).update(CommandReq.build(TMCC1SwitchCommandEnum.OUT,2))
                    QTest.qWait(80)
                    release.clear(); started.clear(); finished.clear()
                    row = next(item for item in descendants(workspace)
                               if item.objectName()=="operationsRosterRow" and item.isVisible()
                               and row_data(item)["tmccId"]==2)
                    align = next(item for item in descendants(row) if item.property("text")=="Align")
                    QTest.mouseClick(window,Qt.LeftButton,pos=align.mapToScene(align.boundingRect().center()).toPoint())
                    wait_for(started.is_set)
                    assert not finished.is_set(), "The GUI must return while route delivery is still blocked"
                    assert controller.pendingRouteIds == [2]
                    glow = named("routePendingGlow-2")
                    QTest.qWait(100)
                    first = glow.opacity()
                    QTest.qWait(120)
                    assert abs(glow.opacity()-first) > 0.02, "The pending row must visibly pulse"
                    assert not window.grabWindow().isNull()
                    engine_key = named("scopeButton-ENGINE")
                    QTest.mouseClick(window,Qt.LeftButton,
                        pos=engine_key.mapToScene(engine_key.boundingRect().center()).toPoint())
                    assert workspace.property("activeScope")=="ENGINE"
                    assert not finished.is_set(), "Another control must work before transport is released"
                    evaluate('window.changeScope("ROUTE",false)')
                    release.set()
                    wait_for(finished.is_set)
                    assert delivery_threads[-1] != gui_thread
                    store.get_state(CommandScope.SWITCH,2).update(CommandReq.build(TMCC1SwitchCommandEnum.THRU,2))
                    wait_for(lambda: not controller.pendingRouteIds)
                    QTest.qWait(30)
                    glow = next(item for item in descendants(workspace) if item.objectName()=="routePendingGlow-2")
                    assert not glow.isVisible()
                    row = glow.parentItem()
                    assert row.property("color").name()=="#264c40"
                    with patch("pytrain_ui.qt.ops_controller.monotonic",return_value=100.0) as clock:
                        controller.select(2)
                        controller.operate("SET")
                        assert controller.pendingRouteIds == [2]
                        clock.return_value = 111.0
                        wait_for(lambda: not controller.pendingRouteIds)
                    assert row.property("color").name()=="#264c40", "Timeout must preserve the observed state color"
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
def test_route_pending_rows_repaint_during_blocked_transport_and_settle_on_feedback_or_timeout():
    result = subprocess.run(
        [sys.executable, "-c", ROUTE_FEEDBACK_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
