"""Real-window coverage of buttons-file startup and committed GUI selections."""

import os
import subprocess
import sys

import pytest


# The embedded child program uses valid Qt API class names.
# noinspection SpellCheckingInspection
WINDOW_CHECK = r"""import sys
import traceback
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PySide6.QtCore import QTimer, QPointF
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest
from pytrain.cli.pytrain import PyTrain
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import QtCabGui

store = ComponentStateStore.build()
for scope, address in (
    (CommandScope.ENGINE, 37),
    (CommandScope.ENGINE, 12),
    (CommandScope.TRAIN, 502),
    (CommandScope.SWITCH, 4),
    (CommandScope.ROUTE, 6),
):
    state = store.get_state(scope, address)
    state.initialize(scope, address)
    if scope in (CommandScope.ENGINE, CommandScope.TRAIN):
        state.comp_data.road_name = "Test"
        state.comp_data.control_type = 2
        state.comp_data.engine_type = 5 if address == 12 else 0
store.get_state(CommandScope.TRAIN, 502).comp_data.consist_comps = [ConsistComponent(12, 10)]
runtime = SimpleNamespace(
    register_startup_gui=lambda run, close: None,
    is_server=False,
    server_version=None,
    admin_exit_requested=False,
    debug=False,
    echo=False,
    is_synchronized=lambda: True,
)
failures = []
deck = sys.argv[1] == "deck"
seen = []


def descendants(item):
    for child in item.childItems():
        yield child
        yield from descendants(child)


def named(name, parent):
    return next(item for item in descendants(parent) if item.objectName() == name)


def check_cab_keys(workspace):
    workspace.setProperty("engineCatalogVisible", False)
    QTest.qWait(80)
    view = named("operatingCabView", workspace)
    assert view.isVisible()
    assert not view.property("compact")
    band_heights = []
    for name in (
        "actionControl_startup",
        "actionControl_shutdown",
        "actionControl_front_coupler",
        "actionControl_boost",
    ):
        key = named(name, view)
        assert key.isVisible(), name
        assert key.property("beveled")
        assert named("buttonBevel", key).property("beveled")
        band = key.property("lowerBevelHeight")
        assert 0 < band <= key.height() * 0.34, "Main keys need a shallow bevel"
        band_heights.append(band)
        if name in ("actionControl_startup", "actionControl_shutdown"):
            artwork = next(
                item
                for item in key.property("contentItem").childItems()
                if item.isVisible() and item.width() > 0 and item.height() > 0
            )
            bottom = artwork.mapToItem(key, QPointF(0, artwork.height())).y()
            assert bottom <= key.height() - band - 4, "Power icons must stay above the bevel"
            assert artwork.width() >= 40, "Power icons must remain readable"
    assert max(band_heights) - min(band_heights) <= 1
    auxiliary = [
        item
        for item in descendants(view)
        if item.isVisible() and item.objectName().startswith("auxControl_") and item.property("auxFace")
    ]
    assert len(auxiliary) == 3
    populated = 0
    for key in auxiliary:
        primary = named("functionButtonAuxLabel", key)
        subtitle = named("functionButtonSubtitle", key)
        edge = key.height() - key.property("lowerBevelHeight")
        primary_bottom = primary.mapToItem(key, QPointF(0, primary.height())).y()
        assert primary_bottom < edge, "Aux identifiers belong on the main face"
        assert primary.property("perspectiveTilt") == 0
        assert subtitle.property("perspectiveTilt") == 16
        assert subtitle.isVisible() == bool(key.property("subtitle"))
        if subtitle.isVisible():
            populated += 1
            assert subtitle.property("text") == key.property("subtitle")
            assert subtitle.mapToItem(key, QPointF(0, 0)).y() >= edge
            assert not subtitle.property("truncated")
    assert populated >= 2, "Exercise the Sequence and Lights sublabels"
    picker = named("variableControlSelector", view)
    assert picker.property("contentItem").property("perspectiveTilt") == 0
    assert picker.property("background").property("beveled") is False
    reset = next(
        item
        for item in descendants(view)
        if item.property("text") == "Reset" and item.metaObject().indexOfSignal("clicked()") >= 0
    )
    assert reset.property("beveled")
    assert reset.property("contentItem").property("perspectiveTilt") == 0
    assert named("allStopButton", view).property("beveled")
    view.setProperty("effectsVisible", True)
    QTest.qWait(80)
    master = named("actionControl_master_volume_up", view)
    assert master.isVisible()
    assert abs(master.property("lowerBevelHeight") - band_heights[0]) <= 1
    controls = [
        item for item in descendants(view) if item.isVisible() and item.objectName().startswith("actionControl_")
    ]
    assert all(abs(item.property("lowerBevelHeight") - band_heights[0]) <= 1 for item in controls)
    address_key = named("actionControl_set_address", view)
    assert named("functionButtonLabel", address_key).property("perspectiveTilt") == 0
    view.setProperty("effectsVisible", False)
    QTest.qWait(30)


def factory(argv):
    app = QGuiApplication(argv)

    def check():
        try:
            window = next(window for window in app.allWindows() if window.property("activeTarget") is not None)
            context = QQmlEngine.contextForObject(window)
            if deck:
                workspace = window.property("rightPane")
                cab = context.contextProperty("rightCabController")
                links = context.contextProperty("rightTrainLinkController")
            else:
                assert (window.width(), window.height()) == (800, 1280)
                workspace = window.property("workspace")
                cab = context.contextProperty("cabController")
                links = context.contextProperty("trainLinkController")
            assert gui.scope == CommandScope.TRAIN
            assert gui.tmcc_id == 502, gui.selection
            assert gui.active_engine_state is store.get_state(CommandScope.TRAIN, 502)
            assert links.select(12)
            app.processEvents()
            assert (gui.scope, gui.tmcc_id) == (CommandScope.ENGINE, 12), gui.selection
            assert cab.tmccId == 502, "Selecting a car must preserve the train throttle target"
            links.clearSelection()
            app.processEvents()
            assert (gui.scope, gui.tmcc_id) == (CommandScope.TRAIN, 502)
            if deck:
                left = context.contextProperty("leftCabController")
                left.selectAddress("ENGINE", 37)
                window.property("leftPane").setProperty("activeScope", "ENGINE")
                context.contextProperty("deckController").focusPane("left")
                app.processEvents()
                assert (gui.scope, gui.tmcc_id) == (CommandScope.ENGINE, 37), gui.selection
            else:
                cab.selectAddress("ENGINE", 37)
                workspace.setProperty("activeScope", "ENGINE")
                app.processEvents()
                assert (gui.scope, gui.tmcc_id) == (CommandScope.ENGINE, 37), gui.selection
                check_cab_keys(workspace)
                switches = context.contextProperty("switchOpsController")
                switches.select(4)
                workspace.setProperty("activeScope", "SWITCH")
                app.processEvents()
                assert (gui.scope, gui.tmcc_id) == (CommandScope.SWITCH, 4), gui.selection
                add = next(
                    item for item in descendants(workspace) if item.property("text") == "Add…" and item.isVisible()
                )
                assert add.property("beveled")
                for item in descendants(workspace):
                    if item.property("text") in ("Thru", "Out") and item.metaObject().indexOfProperty("beveled") >= 0:
                        assert item.property("beveled") is False
                routes = context.contextProperty("routeOpsController")
                routes.select(6)
                workspace.setProperty("activeScope", "ROUTE")
                app.processEvents()
                assert (gui.scope, gui.tmcc_id) == (CommandScope.ROUTE, 6), gui.selection
            assert seen, "The startup handle must notify subscribers"
        except Exception:
            failures.append(traceback.format_exc())
        finally:
            gui.close()

    QTimer.singleShot(400, check)
    QTimer.singleShot(10000, app.quit)
    return app


with (
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch.object(PyTrain, "current", return_value=runtime),
    patch("pytrain_ui.qt.session.restore_engine", return_value=37),
    patch("pytrain_ui.qt.session.save_engine"),
    patch("PySide6.QtGui.QGuiApplication", factory),
):
    gui = QtCabGui(
        tmcc_id=502,
        scope=CommandScope.TRAIN,
        deck=deck,
        width=1280 if deck else 800,
        height=800 if deck else 1280,
        full_screen=False,
    )
    gui.subscribe(seen.append)
    assert gui.run() == 0
assert not failures, "\n".join(failures)
print("STARTUP_GUI_OK")
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["cab", "deck"])
def test_startup_window_preserves_runtime_selection_and_cab_key_geometry(mode):
    pytest.importorskip("PySide6")
    result = subprocess.run(
        [sys.executable, "-c", WINDOW_CHECK, mode],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STARTUP_GUI_OK" in result.stdout
    assert "Error:" not in result.stderr, result.stderr
