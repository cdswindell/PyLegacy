"""State retirement never makes Qt wait for a state lock or another cleanup."""

import os
import subprocess
import sys
from threading import Event, Thread, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import selection_controller as selection_module
from pytrain_ui.qt.retirement import RetirementWorkers
from pytrain_ui.qt.selection_controller import SelectedEngineController
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD
from tests.ui.test_qt_record_transactions import records as records
from tests.ui.test_qt_train_links import TrainCab


def wait_for(predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        sleep(0.002)
    assert predicate()


def test_retirement_is_independent_nonjoining_and_keeps_failed_ownership_for_retry(caplog):
    entered, release, unblocked, retried = Event(), Event(), Event(), Event()
    attempts, threads = [], []
    workers = RetirementWorkers()

    def blocked():
        threads.append(get_ident())
        entered.set()
        assert release.wait(2)

    def flaky():
        attempts.append(get_ident())
        if len(attempts) == 1:
            raise OSError("retirement failed")
        retried.set()

    first = SimpleNamespace(shutdown=blocked)
    second = SimpleNamespace(shutdown=unblocked.set)
    failed = SimpleNamespace(shutdown=flaky)
    try:
        workers.retire(first)
        assert entered.wait(1)
        workers.retire(second)
        assert unblocked.wait(1), "A blocked state must not prevent another resource from retiring"
        workers.retire(failed)
        wait_for(lambda: "retirement failed" in caplog.text)
        assert workers.pending_count >= 2

        def retry_failed():
            workers.retry()
            return retried.is_set()

        wait_for(retry_failed)
        assert len(attempts) == 2 and all(thread != get_ident() for thread in [*attempts, *threads])
        assert not release.is_set()
        release.set()
        wait_for(lambda: workers.pending_count == 0)
    finally:
        release.set()


def test_working_set_callbacks_apply_on_owner_and_old_subscription_tokens_are_ignored(records, monkeypatch):
    app, states = records
    cab = TrainCab()
    cab.scope = "ENGINE"
    cab.tmccId = 8
    callbacks = []

    def watch(state, callback):
        callbacks.append(callback)
        return SimpleNamespace(shutdown=Mock(), watched=state)

    monkeypatch.setitem(vars(selection_module), "StateWatcher", watch)
    selection = SelectedEngineController(cab)
    updates = []
    selection.selectionChanged.connect(lambda: updates.append(get_ident()))
    try:
        selection.selectEngine(8)
        updates.clear()
        command = SimpleNamespace(scope=CommandScope.ENGINE, address=8)
        # The dispatcher callback is the thread boundary being verified.
        # noinspection PyProtectedMember
        worker = Thread(target=selection._engine_command, args=(command,))
        worker.start()
        worker.join(1)
        assert not worker.is_alive() and not updates
        app.processEvents()
        assert updates and all(thread == get_ident() for thread in updates)
        old = callbacks[-1]
        states[CommandScope.ENGINE][8].comp_data.speed = 12
        worker = Thread(target=old)
        worker.start()
        worker.join(1)
        assert not worker.is_alive()
        cab.select("ENGINE", 9)
        selection.dismissEngine(8)
        cab.select("ENGINE", 8)
        selection.selectEngine(8)
        assert len(callbacks) == 2
        updates.clear()
        app.processEvents()
        assert not updates, "A retired watcher's queued feedback must not update a new subscription"
        worker = Thread(target=callbacks[-1])
        worker.start()
        worker.join(1)
        assert not worker.is_alive() and not updates
        app.processEvents()
        assert updates == [get_ident()]
        updates.clear()
        selection.close()
        old()
        app.processEvents()
        assert not updates
    finally:
        selection.close()


# Hold the real old engine's Condition while switching and closing the real Deck.
# noinspection SpellCheckingInspection
RETIREMENT_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event, Thread
from time import monotonic, sleep
from PySide6.QtQml import QQmlEngine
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
    entered,release=Event(),Event()
    def checks():
        window=next(w for w in app.allWindows() if w.isVisible())
        def hold():
            with store.get_state(CommandScope.ENGINE,1).synchronizer:
                entered.set()
                assert release.wait(8)
        worker=Thread(target=hold,daemon=True)
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            cab=deck.left.controllers["cabController"]
            worker.start()
            assert entered.wait(1)
            assert cab.selectAddress("ENGINE",2)
            assert cab.tmccId==2
            other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
            QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
            assert deck.right.workspace.property("activeScope")=="ROUTE"
            assert not release.is_set() and not window.grabWindow().isNull()
            window.close()
            assert not release.is_set(), "Closing must not acquire the old engine's held state lock"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            worker.join(1)
            window.close()
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_switching_and_closing_real_deck_do_not_wait_for_retired_state_lock():
    result = subprocess.run(
        [sys.executable, "-c", RETIREMENT_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
