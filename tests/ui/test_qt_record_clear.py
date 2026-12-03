"""Record cleanup is deferred, target-stable, and safe across GUI lifecycle changes."""

from collections.abc import Callable
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, get_ident
from time import monotonic
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.state_info_controller import StateInfoController


class PendingClears:
    def __init__(self):
        self.jobs: list[Callable[[], None]] = []

    def submit(self, job):
        self.jobs.append(job)

    def finish(self, app):
        self.jobs.pop(0)()
        app.processEvents()


@pytest.fixture
def app():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture
def records(monkeypatch):
    states = ComponentStateDict(CommandScope.ENGINE)
    for address in (8, 9):
        state = states[address]
        state.initialize(CommandScope.ENGINE, address)
        state.comp_data.road_name = f"Engine {address}"
    monkeypatch.setattr(ComponentStateStore, "get_state", lambda _scope, tmcc_id, create=False: states.get(tmcc_id))
    return states


@pytest.fixture
def setup_clear(records, app):
    jobs = PendingClears()
    controller = StateInfoController(submit=jobs.submit)
    controller.openFor("ENGINE", 8, False)
    yield controller, jobs, records, app
    controller.shutdown()


def test_clear_defers_state_work_and_ignores_repeated_holds(setup_clear, monkeypatch):
    controller, jobs, states, application = setup_clear
    clear = Mock(return_value=True)
    monkeypatch.setattr(states[8], "clear", clear)
    cleared = Mock()
    controller.recordCleared.connect(cleared)
    controller.clear()
    controller.clear()
    controller.refresh(False)
    assert len(jobs.jobs) == 1
    assert controller.model["busy"]
    assert not controller.model["canClear"]
    assert not controller.model["editable"]
    clear.assert_not_called()
    cleared.assert_not_called()
    jobs.finish(application)
    clear.assert_called_once_with(notify=True, clear_db=True)
    cleared.assert_called_once_with("ENGINE", 8)
    assert not controller.model["busy"]


@pytest.mark.parametrize("close_panel", [False, True])
def test_completion_keeps_original_target_after_navigation(setup_clear, monkeypatch, close_panel):
    controller, jobs, states, application = setup_clear
    original = Mock(return_value=True)
    other = Mock()
    monkeypatch.setattr(states[8], "clear", original)
    monkeypatch.setattr(states[9], "clear", other)
    cleared = Mock()
    controller.recordCleared.connect(cleared)
    controller.clear()
    if close_panel:
        controller.close()
    controller.openFor("ENGINE", 9, False)
    jobs.finish(application)
    original.assert_called_once_with(notify=True, clear_db=True)
    other.assert_not_called()
    cleared.assert_called_once_with("ENGINE", 8)
    assert controller.model["tmccId"] == 9


@pytest.mark.parametrize("outcome", [False, RuntimeError("clear failed"), OSError("offline")])
def test_clear_failure_returns_to_gui_and_allows_retry(setup_clear, monkeypatch, outcome):
    controller, jobs, states, application = setup_clear
    clear = Mock(side_effect=outcome) if isinstance(outcome, Exception) else Mock(return_value=outcome)
    monkeypatch.setattr(states[8], "clear", clear)
    cleared = Mock()
    controller.recordCleared.connect(cleared)
    controller.clear()
    jobs.finish(application)
    assert not controller.model["busy"]
    assert controller.model["canClear"]
    assert controller.model["status"] == (
        str(outcome) if isinstance(outcome, Exception) else "The record could not be cleared."
    )
    cleared.assert_not_called()
    clear.side_effect = None
    clear.return_value = True
    controller.clear()
    jobs.finish(application)
    cleared.assert_called_once_with("ENGINE", 8)


@pytest.mark.usefixtures("app")
def test_submission_failure_does_not_leave_panel_busy(records):
    submit = Mock(side_effect=RuntimeError("worker unavailable"))
    controller = StateInfoController(submit=submit)
    controller.openFor("ENGINE", 8, False)
    controller.clear()
    assert not controller.model["busy"]
    assert controller.model["canClear"]
    assert controller.model["status"] == "worker unavailable"
    controller.shutdown()
    assert records[8] is not None


def test_failure_does_not_leak_into_another_record(setup_clear, monkeypatch):
    controller, jobs, states, application = setup_clear
    monkeypatch.setattr(states[8], "clear", Mock(side_effect=RuntimeError("old record failed")))
    controller.clear()
    controller.openFor("ENGINE", 9, False)
    jobs.finish(application)
    assert controller.model["tmccId"] == 9
    assert "old record failed" not in controller.model["status"]


def test_reused_address_is_not_reported_as_cleared(setup_clear, monkeypatch):
    controller, jobs, states, application = setup_clear
    original = states[8]
    monkeypatch.setattr(original, "clear", Mock(return_value=True))
    cleared = Mock()
    controller.recordCleared.connect(cleared)
    controller.clear()
    replacement = ComponentStateDict(CommandScope.ENGINE)[8]
    replacement.initialize(CommandScope.ENGINE, 8)
    replacement.comp_data.road_name = "Replacement"
    # Seed the reported identity without a live Base reply.
    # noinspection PyProtectedMember
    replacement._road_name = "Replacement"
    states[8] = replacement
    controller.openFor("ENGINE", 8, False)
    jobs.finish(application)
    cleared.assert_not_called()
    assert controller.model["identity"][0]["value"] == "Replacement"


def test_deletion_broadcast_and_completion_notify_once(setup_clear, monkeypatch):
    controller, jobs, states, application = setup_clear
    state = states[8]

    def clear(**kwargs):
        assert kwargs == dict(notify=True, clear_db=True)
        states.pop(8)
        controller.receive_record_deletion(state)
        return True

    monkeypatch.setattr(state, "clear", clear)
    cleared = Mock()
    controller.recordCleared.connect(cleared)
    controller.clear()
    jobs.finish(application)
    cleared.assert_called_once_with("ENGINE", 8)


def test_shutdown_does_not_wait_for_worker_or_deliver_late_results(records, app, monkeypatch):
    started, release, finished = Event(), Event(), Event()
    owner = get_ident()
    calls = []

    def clear(**kwargs):
        calls.append((get_ident(), kwargs))
        started.set()
        try:
            assert release.wait(3), "The test did not release record cleanup"
            return True
        finally:
            finished.set()

    monkeypatch.setattr(records[8], "clear", clear)
    controller = StateInfoController()
    cleared = Mock()
    controller.recordCleared.connect(cleared)
    controller.openFor("ENGINE", 8, False)
    controller.clear()
    try:
        assert started.wait(1)
        assert calls[0][0] != owner
        begin = monotonic()
        controller.shutdown()
        assert monotonic() - begin < 0.2
        assert not finished.is_set()
    finally:
        release.set()
    assert finished.wait(1)
    app.processEvents()
    cleared.assert_not_called()
    assert controller.model == {}


# Embedded Qt class identifiers retain their API spelling.
# noinspection SpellCheckingInspection
CLEAR_HOLD_CHILD = r"""
import sys
from pathlib import Path
from threading import Event, get_ident
from time import monotonic
from unittest.mock import patch
from PySide6.QtCore import QObject, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.state_info_controller import StateInfoController

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
owner = get_ident()
store = ComponentStateStore.build()
scope = CommandScope[sys.argv[1]]
state = store.get_state(scope, 8)
state.initialize(scope, 8)
state.comp_data.road_name = "Record Clear Test"
state.comp_data.control_type = 2
state.comp_data.engine_type = 0
started, release, finished = Event(), Event(), Event()
calls, cleared, ticks = [], [], []


def blocking_clear(self, *, notify, clear_db):
    assert get_ident() != owner, "State.clear ran on the GUI thread"
    assert self is state
    calls.append((get_ident(), notify, clear_db))
    # Model the record lock held during ramp cancellation and member cleanup.
    with state.synchronizer:
        started.set()
        try:
            assert release.wait(8), "The test did not release record cleanup"
            return True
        finally:
            finished.set()


with patch.object(type(state), "clear", blocking_clear):
    controller = StateInfoController()
    controller.recordCleared.connect(lambda scope, address: cleared.append((scope, address, get_ident())))
    controller.openFor(scope.name, 8, False)
    engine = QQmlEngine()
    source = Path(sys.argv[2]) / "src/pytrain_ui/qt/qml/StateInfoView.qml"
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(source)))
    panel = component.createWithInitialProperties({"controller": controller})
    assert panel is not None, component.errorString()
    window = QQuickWindow()
    window.resize(720, 1100)
    panel.setParentItem(window.contentItem())
    panel.setWidth(720)
    panel.setHeight(1100)
    window.show()
    QTest.qWait(100)
    button = next(item for item in panel.findChildren(QObject)
                  if item.property("text") == "Clear" and item.property("delay") == 3000)
    assert button.property("enabled")
    caption = button.property("contentItem")
    geometry = (button.property("width"), button.property("height"), caption.x(), caption.y(),
                caption.width(), caption.height(), button.property("topPadding"), button.property("bottomPadding"))
    position = button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint()
    QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, position)
    QTest.qWait(100)
    progress = button.findChild(QQuickItem, "clearHoldProgressBar")
    assert progress is not None and progress.isVisible() and progress.width() > 0
    assert progress.mapToItem(button, QPointF(0, 0)).y() == 2, "Clear progress must stay at the top inside the border"
    assert progress.height() == 10
    actual_geometry = (button.property("width"), button.property("height"), caption.x(), caption.y(),
                       caption.width(), caption.height(),
                       button.property("topPadding"), button.property("bottomPadding"))
    assert actual_geometry == geometry, "Showing hold progress must not change key or caption geometry"
    QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, position)
    assert not calls, "A short press must not clear the record"
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(get_ident()))
    timer.start()
    try:
        QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, position)
        QTest.qWait(3200)
        assert started.is_set(), "The three-second hold did not start record cleanup"
        assert len(calls) == 1
        assert controller.model["busy"]
        assert not controller.model["canClear"]
        before = len(ticks)
        controller.refresh(False)
        QTest.qWait(100)
        assert len(ticks) >= before + 2, "The GUI event loop stalled while clear held the state lock"
        assert all(thread == owner for thread in ticks)
        assert not finished.is_set()
        QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, position)
        release.set()
        deadline = monotonic() + 2
        while not cleared and monotonic() < deadline:
            QTest.qWait(10)
        assert cleared == [(scope.name, 8, owner)], "Completion did not return to the GUI owner thread"
        assert calls[0][1:] == (True, True)
        assert not controller.model["busy"]
    finally:
        release.set()
        timer.stop()
        controller.shutdown()
        window.close()
print("CLEAR_HOLD_WORKER_OK")
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("scope", ["ENGINE", "TRAIN"])
def test_three_second_clear_hold_runs_state_clear_off_gui_thread(scope):
    result = subprocess.run(
        [sys.executable, "-c", CLEAR_HOLD_CHILD, scope, str(Path(__file__).resolve().parents[2])],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CLEAR_HOLD_WORKER_OK" in result.stdout
