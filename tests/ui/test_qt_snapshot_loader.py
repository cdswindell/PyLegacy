"""Background snapshots coalesce bursts, survive failed reads, and never block Close."""

import os
import subprocess
import sys
from threading import Event, Thread
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QTest

from pytrain.gui.accessories import bootstrap_accessories
from pytrain.gui.accessories.accessory_registry import AccessoryRegistry
from pytrain_ui.qt.snapshot_loader import SnapshotLoader
from tests.ui.test_qt_deck import DECK_CHILD


def wait_for(predicate):
    for _ in range(100):
        if predicate():
            return
        QTest.qWait(10)
    assert predicate()


def test_snapshot_bursts_keep_one_reader_and_one_follow_up():
    app = QCoreApplication.instance() or QCoreApplication([])
    work, results = [], []
    read = Mock(side_effect=["first", "latest"])
    loader = SnapshotLoader(read, submit=work.append)
    loader.ready.connect(results.append)
    try:
        for _ in range(1000):
            loader.refresh()
        wait_for(lambda: len(work) == 1)
        for _ in range(1000):
            loader.refresh()
        QTest.qWait(50)
        assert len(work) == 1 and not results
        work.pop()()
        app.processEvents()
        assert results == [], "An invalidated snapshot must not replace the current model"
        wait_for(lambda: len(work) == 1)
        work.pop()()
        app.processEvents()
        assert results == ["latest"]
        QTest.qWait(50)
        assert not work and read.call_count == 2
    finally:
        loader.close()


def test_snapshot_read_failure_retains_previous_value_and_allows_refresh(caplog):
    app = QCoreApplication.instance() or QCoreApplication([])
    work, results = [], []
    loader = SnapshotLoader(Mock(side_effect=["good", OSError("unavailable"), "recovered"]), submit=work.append)
    loader.ready.connect(results.append)
    try:
        for count in (1, 1, 2):
            loader.refresh()
            wait_for(lambda: len(work) == 1)
            work.pop()()
            app.processEvents()
            assert len(results) == count
        assert results == ["good", "recovered"]
        assert "unavailable" in caplog.text
    finally:
        loader.close()


def test_snapshot_close_discards_in_flight_and_queued_results():
    app = QCoreApplication.instance() or QCoreApplication([])
    work, results = [], []
    read = Mock(return_value="late")
    loader = SnapshotLoader(read, submit=work.append)
    loader.ready.connect(results.append)
    loader.refresh()
    wait_for(lambda: len(work) == 1)
    work.pop()()
    loader.close()
    app.processEvents()
    loader.refresh()
    QTest.qWait(50)
    assert not results and not work


def test_two_catalog_workers_bootstrap_the_accessory_registry_once(monkeypatch):
    # A detached registry avoids changing the application singleton used by other tests.
    registry = object.__new__(AccessoryRegistry)
    AccessoryRegistry.__init__(registry)
    entered, release, second_started, second_done = Event(), Event(), Event(), Event()
    errors = []

    def register(_registry):
        entered.set()
        assert release.wait(2)

    registration = Mock(side_effect=register)
    monkeypatch.setattr(bootstrap_accessories, "register_all_accessory_types", registration)

    def bootstrap(is_second=False):
        try:
            if is_second:
                second_started.set()
            registry.bootstrap()
        except Exception as exc:
            errors.append(exc)
        finally:
            if is_second:
                second_done.set()

    first = Thread(target=bootstrap)
    second = Thread(target=bootstrap, args=(True,))
    first.start()
    try:
        assert entered.wait(1)
        second.start()
        assert second_started.wait(1)
        assert not second_done.wait(0.05)
        assert registration.call_count == 1
    finally:
        release.set()
        first.join(1)
        if second.ident is not None:
            second.join(1)
    assert not errors and not first.is_alive() and not second.is_alive()
    assert registry.is_bootstrapped and registration.call_count == 1


# Exercise real pane navigation while production snapshot workers are blocked.
# Qt property names and embedded APIs retain their required spelling.
# noinspection SpellCheckingInspection
ADMIN_SYNC_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event, get_ident
from types import SimpleNamespace
from PySide6.QtQml import QQmlEngine
from pytrain_ui.qt.admin_controller import AdminController
from pytrain_ui.qt.catalog_controller import EngineCatalogController
from pytrain_ui.qt.accessory_controller import AccessoryCatalogController
from pytrain_ui.qt.ops_controller import OpsController
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum as Sync

blocked, release, sent = Event(), Event(), Event()
entered = set()
threads = set()
loading = {"value": False}
applications = []
real_engine_read = EngineCatalogController._read_catalog
real_accessory_read = AccessoryCatalogController._read_catalog
real_ops_read = OpsController._read_rows
real_status_read = AdminController._read_status

def barrier(name):
    if blocked.is_set():
        threads.add(get_ident())
        entered.add(name)
        assert release.wait(10), "Snapshot test barrier timed out"

def engine_read(cls):
    barrier("engine")
    return real_engine_read()

def accessory_read(controller):
    barrier("accessory")
    return real_accessory_read(controller)

def ops_read(controller):
    barrier("operations")
    return real_ops_read(controller)

def status_read(controller):
    barrier("status")
    server, name, _synchronized, _loading = real_status_read(controller)
    return server, name, not loading["value"], loading["value"]

def send(request, **_kwargs):
    if request.command == Sync.RESYNC:
        threads.add(get_ident())
        sent.set()
        assert release.wait(10), "Sync delivery barrier timed out"

def factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    def checks():
        window = next(w for w in app.allWindows() if w.isVisible())
        try:
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.left
            admin = pane.controllers["managePyTrainController"]
            wait_until(lambda: admin.synchronized)
            pane.workspace.setProperty("manageVisible", True)
            QTest.qWait(60)
            blocked.set()
            loading["value"] = True
            admin.run("RESYNC", False)
            admin.refresh()
            for side in (deck.left, deck.right):
                for key in (
                    "engineCatalogController", "accessoryCatalogController",
                    "switchOpsController", "routeOpsController"
                ):
                    side.controllers[key].reload()
            wait_until(lambda: sent.is_set() and entered == {"engine", "accessory", "operations", "status"})
            for profile in ("deck", "pi", "pycab"):
                pane.workspace.setProperty("deckPane", False)
                pane.workspace.setProperty("previewProfile", profile)
                pane.workspace.setProperty("manageVisible", True)
                QTest.qWait(30)
                close = pane.workspace.findChild(QObject, "managePyTrainCloseButton")
                point = close.mapToScene(close.boundingRect().center()).toPoint()
                QTest.mouseClick(window, Qt.LeftButton, pos=point)
                assert not pane.workspace.property("manageVisible"), "Close must work before status/catalog/sync return"
                pane.workspace.setProperty("manageVisible", True)
                QTest.qWait(30)
                deck._router.handle(DeckAction("reset", "left", 1.0, "pressed", 2))
                deck._router.handle(DeckAction("reset", "left", 0.0, "released", 2))
                assert not pane.workspace.property("manageVisible"), "X must use the same immediate Close"
                assert not release.is_set()
            pane.workspace.setProperty("previewProfile", "deck")
            pane.workspace.setProperty("deckPane", True)
            QTest.qWait(40)
            other = deck.right
            key = visual_named(other.workspace, "scopeButton-ACCESSORY")
            QTest.mouseClick(window, Qt.LeftButton, pos=key.mapToScene(key.boundingRect().center()).toPoint())
            QTest.qWait(30)
            assert other.workspace.property("activeScope") == "ACCESSORY", (
                "The opposite pane must remain operational", other.workspace.property("activeScope"),
                key.mapToScene(key.boundingRect().center()), window.size(), key.isEnabled(), key.isVisible())
            assert not window.grabWindow().isNull()
            assert get_ident() not in threads, "All live status and catalog capture must happen outside Qt"
            release.set()
            blocked.clear()
            wait_until(lambda: admin.databaseLoading)
            assert admin.databaseStatus == "Reloading…"
            assert not admin.canRun("RESYNC", False)
            pane.workspace.setProperty("manageVisible", True)
            QTest.qWait(30)
            loading["value"] = False
            admin.refresh()
            wait_until(lambda: admin.databaseStatus == "Loaded")
            assert admin.canRun("RESYNC", False)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            QTest.qWait(80)
            window.close()
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)
# Preserve embedded Python/Qt API names in the native subprocess patch.
# noinspection SpellCheckingInspection
ADMIN_SYNC_CHILD = ADMIN_SYNC_CHILD.replace(
    '     patch("pytrain.protocol.command_req.CommandReq.send"),',
    "\n".join(
        [
            '     patch("pytrain.protocol.command_req.CommandReq.send", send), \\',
            '     patch.object(EngineCatalogController, "_read_catalog", classmethod(engine_read)), \\',
            '     patch.object(AccessoryCatalogController, "_read_catalog", accessory_read), \\',
            '     patch.object(OpsController, "_read_rows", ops_read), \\',
            '     patch.object(AdminController, "_read_status", status_read), \\',
            '     patch("pytrain.cli.pytrain.PyTrain.current", return_value=SimpleNamespace( \\',
            "         admin_exit_requested=False, is_server=False, server_version=(2,16,7),",
            "         is_synchronized=lambda:True, echo=False, debug=False)),",
        ]
    ),
)


@pytest.mark.qt_gui
def test_admin_close_and_opposite_pane_remain_usable_during_blocked_sync_reads():
    result = subprocess.run(
        [sys.executable, "-c", ADMIN_SYNC_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to refresh GUI snapshot"):
        assert error not in result.stderr, result.stderr
