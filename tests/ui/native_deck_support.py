"""Explicit setup and isolated execution helpers for native Deck scenarios."""

from __future__ import annotations

from contextlib import ExitStack
import os
import subprocess
import sys
from time import monotonic, sleep
from tempfile import TemporaryDirectory
import traceback
from unittest.mock import Mock, patch


def populate_deck_store():
    """Return the realistic roster shared by the native two-pane scenarios."""
    from pytrain.db.component_state_store import ComponentStateStore
    from pytrain.db.components import ConsistComponent
    from pytrain.protocol.constants import CommandScope

    store = ComponentStateStore.build()
    for address in range(1, 9):
        state = store.get_state(CommandScope.ENGINE, address)
        assert state is not None
        state.initialize(CommandScope.ENGINE, address)
        state.comp_data.road_name = f"Deck engine {address}"
        state.comp_data.control_type = 1
        state.comp_data.engine_type = 0
    train = store.get_state(CommandScope.TRAIN, 41)
    assert train is not None
    train.initialize(CommandScope.TRAIN, 41)
    train.comp_data.road_name = "Deck train"
    train.comp_data.control_type = 1
    train.comp_data.engine_type = 0
    train.comp_data.consist_comps = [ConsistComponent(1, 1), ConsistComponent(8, 10)]
    for scope in (CommandScope.SWITCH, CommandScope.ROUTE, CommandScope.ACC):
        state = store.get_state(scope, 12)
        assert state is not None
        state.initialize(scope, 12)
        state.comp_data.road_name = "Deck roster target"
    return store


def wait_until(predicate, message="Background Deck delivery did not complete"):
    from PySide6.QtCore import QCoreApplication

    deadline = monotonic() + 3
    while not predicate() and monotonic() < deadline:
        QCoreApplication.processEvents()
        sleep(0.002)
    assert predicate(), message


def visual_named(parent, name):
    """Find visual delegates whose QObject ownership differs from their layout."""
    if parent.objectName() == name:
        return parent
    for child in parent.childItems():
        found = visual_named(child, name)
        if found is not None:
            return found
    return None


def run_deck_checks(checks, *, controller_profile=None):
    """Start a real two-pane app, run checks, and verify normal provider teardown.

    Call only inside an isolated native subprocess. Checks receive the original
    application, its window, and the production Deck controller explicitly.
    Hardware delivery is disabled; the subprocess uses isolated session settings.
    """
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlEngine

    from pytrain.protocol.constants import CommandScope
    from pytrain_ui.qt.app import run_deck

    failures = []

    def create_application(argv):
        app = QGuiApplication(argv)

        def run_checks():
            # Capture any scenario failure so the event loop exits and teardown is verified.
            # noinspection PyBroadException
            try:
                window = next(window for window in app.allWindows() if window.isVisible())
                context = QQmlEngine.contextForObject(window)
                assert context is not None
                controller = context.contextProperty("deckController")
                checks(app, window, controller)
            except Exception:
                traceback.print_exc()
                failures.append(True)
            finally:
                app.quit()

        QTimer.singleShot(250, run_checks)
        return app

    with ExitStack() as stack:
        stack.enter_context(patch("PySide6.QtGui.QGuiApplication", side_effect=create_application))
        stack.enter_context(patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()))
        for method in (
            "pytrain.protocol.command_req.CommandReq.send",
            "pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send",
            "pytrain.pdi.pdi_req.PdiReq.send",
            "pytrain_ui.qt.session.save_engine",
            "pytrain_ui.qt.deck.SteamDeckInputProvider.start",
        ):
            stack.enter_context(patch(method))
        stack.enter_context(patch("pytrain_ui.qt.session.restore_engine", return_value=None))
        stop = stack.enter_context(patch("pytrain_ui.qt.deck.SteamDeckInputProvider.stop"))
        result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False, controller_profile=controller_profile)
        stop.assert_called_once_with()
    assert result == 0
    assert not failures, "Native Deck scenario failed; see the child traceback"


def run_native_program(source, *, arguments=(), environment=None, timeout=60):
    """Run a native program with deterministic rendering and captured diagnostics."""
    with TemporaryDirectory(prefix="pycab-native-settings-") as settings_directory:
        child_environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
        child_environment.update(environment or {})
        # Isolate native scenarios from personal settings while preserving each scenario's overrides.
        bootstrap = (
            "from PySide6.QtCore import QSettings\n"
            "QSettings.setDefaultFormat(QSettings.IniFormat)\n"
            f"QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, {settings_directory!r})\n"
            f"_native_scenario = {source!r}\n"
            "exec(compile(_native_scenario, '<native Qt scenario>', 'exec'))"
        )
        return subprocess.run(
            [sys.executable, "-c", bootstrap, *arguments],
            env=child_environment,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )


# Named source sections keep existing large scenario bodies independent of other
# tests' contents. New scenarios can use run_deck_checks directly instead.
# noinspection SpellCheckingInspection
DECK_SETUP = r"""
import sys
import traceback
from time import monotonic, sleep
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QPointF, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain.gui.controller.steam_deck_input import DeckAction
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_deck
from tests.ui.native_deck_support import populate_deck_store, visual_named, wait_until

store = populate_deck_store()
failures = []

"""


# Preserve the legacy scenario teardown checks and argument-replacement seam.
# noinspection SpellCheckingInspection
DECK_RUN = r"""
with patch("PySide6.QtGui.QGuiApplication", side_effect=factory), \
     patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()), \
     patch("pytrain.protocol.command_req.CommandReq.send"), \
     patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send"), \
     patch("pytrain.pdi.pdi_req.PdiReq.send"), \
     patch("pytrain_ui.qt.session.restore_engine", return_value=None), \
     patch("pytrain_ui.qt.session.save_engine"), \
     patch("pytrain_ui.qt.deck.SteamDeckInputProvider.start"), \
     patch("pytrain_ui.qt.deck.SteamDeckInputProvider.stop") as stop:
    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)
    stop.assert_called_once_with()
assert result == 0
sys.exit(1 if failures else 0)
"""
