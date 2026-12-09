"""Layout power snapshots coalesce reads and never wait for live state on Qt."""

import os
import subprocess
import sys
from threading import Event, get_ident
from time import monotonic, sleep
from textwrap import indent

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.protocol.constants import CommandScope
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum
from pytrain_ui.qt.layout_controller import LayoutController
from tests.ui.test_qt_layout_controller import layout as layout, power_state
from tests.ui.test_qt_layout_native import LAYOUT_CHILD


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


def wait_for(predicate):
    app = QCoreApplication.instance()
    assert app is not None
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        app.processEvents()
        sleep(0.002)
    assert predicate()


@pytest.mark.parametrize("close_pending", [False, True])
def test_layout_live_read_is_coalesced_and_close_ignores_blocked_reader(layout, monkeypatch, close_pending):
    old, bundle, states = layout
    old.close()
    states[CommandScope.ACC, 8] = power_state(CommandScope.ACC, 8, False)
    entered, release, armed, done = Event(), Event(), Event(), Event()
    calls = []
    # Preserve the real capture while controlling only its blocking boundary.
    # noinspection PyProtectedMember
    read = LayoutController._read_live

    def capture():
        if armed.is_set():
            calls.append(get_ident())
            entered.set()
            assert release.wait(2)
        result = read()
        if armed.is_set():
            done.set()
        return result

    monkeypatch.setattr(LayoutController, "_read_live", staticmethod(capture))
    controller = LayoutController(bundle, ("power", "routes"), background_refresh=True)
    changes = []
    controller.rowsChanged.connect(lambda: changes.append(True))
    try:
        armed.set()
        for _ in range(1000):
            controller.refresh()
        wait_for(entered.is_set)
        assert len(calls) == 1
        assert controller.property("rows")[0]["state"] == 0
        for _ in range(1000):
            controller.refresh()
        assert len(calls) == 1 and not done.is_set()
        if close_pending:
            controller.close()
            assert not done.is_set()
            release.set()
            wait_for(done.is_set)
            QCoreApplication.processEvents()
            assert not changes
        else:
            states[CommandScope.ACC, 8].is_aux_on = True
            release.set()
            wait_for(lambda: controller.property("rows")[0]["state"] == 1)
            wait_for(lambda: len(calls) == 2)
            assert len(calls) == 2, "An invalidation burst should need one follow-up capture"
            assert changes == [True]
            controller.selectPanel("routes")
            assert controller.panel == "routes"
        assert all(thread != get_ident() for thread in calls)
    finally:
        release.set()
        controller.close()


# Hold a real ACC state lock while its layout snapshot worker is active.
# noinspection SpellCheckingInspection
SNAPSHOT_FACTORY = r"""
from threading import Event, Thread, get_ident
from time import monotonic, sleep
from pytrain_ui.qt.layout_controller import LayoutController
entered,release,armed,read_done=Event(),Event(),Event(),Event()
read_threads=[]
original_read=LayoutController._read_live.__func__
def capture_live(cls):
    if armed.is_set():
        entered.set()
        read_threads.append(get_ident())
    result=original_read(cls)
    if armed.is_set(): read_done.set()
    return result
applications=[]
def wait_until(predicate):
    deadline=monotonic()+3
    while not predicate() and monotonic()<deadline:
        QGuiApplication.processEvents()
        sleep(.002)
    assert predicate()
def app_factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    locked=Event()
    def checks():
        window=next(w for w in app.allWindows() if w.isVisible())
        def hold():
            with store.get_state(CommandScope.ACC,1).synchronizer:
                locked.set()
                assert release.wait(8)
        holder=Thread(target=hold,daemon=True)
        def descendants(item):
            yield item
            for child in item.childItems(): yield from descendants(child)
        def named(name,parent):
            return next(item for item in descendants(parent) if item.objectName()==name and item.isVisible())
        try:
            panes=[named("layoutPane"+str(i),window.contentItem()) for i in (0,1)]
            controller=panes[0].property("controller")
            holder.start()
            assert locked.wait(1)
            armed.set()
            controller.refresh()
            wait_until(entered.is_set)
            assert not read_done.is_set()
            assert controller.layoutName=="Sprucewood Lines"
            controller.selectPanel("routes")
            assert controller.panel=="routes"
            stop=named("layoutAllStop",panes[1])
            QTest.mouseClick(window,Qt.LeftButton,pos=stop.mapToScene(stop.boundingRect().center()).toPoint())
            wait_until(lambda: any(getattr(request,"is_halt",False) for request in sent))
            assert not window.grabWindow().isNull() and not read_done.is_set()
            window.close()
            assert not read_done.is_set()
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            holder.join(1)
            window.close()
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""


@pytest.mark.qt_gui
def test_real_layout_keeps_header_other_pane_and_close_responsive_during_state_lock():
    # Python decorator syntax is required in the embedded program.
    # noinspection SpellCheckingInspection
    child = (
        LAYOUT_CHILD[: LAYOUT_CHILD.index("def app_factory(argv):")]
        + SNAPSHOT_FACTORY
        + 'with patch.object(LayoutController,"_read_live",classmethod(capture_live)):\n'
        + indent(LAYOUT_CHILD[LAYOUT_CHILD.index("panes = [tuple(PANELS)]") :], "    ")
    )
    result = subprocess.run(
        [sys.executable, "-c", child, "2"],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


def test_power_delivery_preserves_requested_action_if_feedback_changes_before_delivery(layout, monkeypatch):
    old, bundle, states = layout
    old.close()
    state = power_state(CommandScope.ACC, 8, False)
    states[CommandScope.ACC, 8] = state
    queued, delivered = [], []
    controller = LayoutController(bundle, ("power",), request_sender=queued.append)
    monkeypatch.setattr(CommandReq, "send", lambda packet, **kwargs: delivered.append((packet, kwargs)))
    try:
        controller.activate(controller.property("rows")[0]["key"])
        assert len(queued) == 1 and not delivered
        state.is_aux_on = True
        queued[0].send()
        assert len(delivered) == 1
        request, options = delivered[0]
        assert request.command == TMCC1AuxCommandEnum.AUX1_OPT_ONE
        assert request.address == 8 and request.scope == CommandScope.ACC
        assert options == {"repeat": 2}
    finally:
        controller.close()
