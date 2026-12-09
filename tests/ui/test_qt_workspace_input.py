"""Public workspace routing snapshots retain context and pane ownership."""

from __future__ import annotations

from copy import deepcopy
import json
import os
import subprocess
import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, Property

from pytrain.gui.controller.steam_deck_input import DEFAULT_PROFILE, ControlProfile, DeckAction
from pytrain_ui.qt.deck import QtDeckInputRouter, QtDeckPane
from pytrain_ui.qt.workspace_input import WorkspaceInput


class InputApi(QObject):
    """Own detached presentation data and observe adapter boundary calls."""

    apiVersion = Property(int, lambda _self: 1, constant=True)

    def __init__(self):
        super().__init__()
        self.reads = 0
        self.actions = []
        self.current: dict[str, Any] = {"scope": "ROUTE", "catalog": True, "blocked": False, "row": {"tmccId": 12}}

    def snapshot(self):
        self.reads += 1
        return deepcopy(self.current)

    # Match the public QML method name at the boundary under test.
    # noinspection PyPep8Naming
    def editRoster(self):
        self.actions.append("edit")
        self.current["blocked"] = True

    # Match the public QML method name at the boundary under test.
    # noinspection PyPep8Naming
    def closePopup(self):
        self.actions.append("close")
        self.current["blocked"] = False

    # Match the public QML method name at the boundary under test.
    # noinspection PyPep8Naming
    def selectRoster(self):
        self.actions.append(("select", self.current["row"]["tmccId"]))


class InputSurface(QObject):
    def __init__(self):
        super().__init__()
        self.api = InputApi()

    inputBridge = Property(QObject, lambda self: self.api, constant=True)


@pytest.fixture
def workspace_input():
    surface = InputSurface()
    adapter = WorkspaceInput()
    adapter.attach(surface)
    return adapter, surface


def test_nested_operations_capture_once_and_actions_refresh_the_next_decision(workspace_input):
    adapter, surface = workspace_input
    with adapter.operation():
        assert adapter.state["scope"] == "ROUTE"
        with adapter.operation():
            assert adapter.state["row"]["tmccId"] == 12
            assert not adapter.state["blocked"]
        assert surface.api.reads == 1
        adapter.call("editRoster")
        assert adapter.state["blocked"]
        assert surface.api.reads == 2
    surface.api.current["row"]["tmccId"] = 13
    with adapter.operation():
        assert adapter.state["row"]["tmccId"] == 13
    assert surface.api.reads == 3


def test_input_api_attachment_rejects_an_unversioned_workspace(workspace_input):
    adapter, original = workspace_input
    invalid = QObject()
    with pytest.raises(ValueError, match="input API version 1"):
        adapter.attach(invalid)
    assert adapter.workspace is original


def test_detached_workspace_blocks_commands_and_discards_the_previous_snapshot(workspace_input):
    adapter, _surface = workspace_input
    with adapter.operation():
        assert not adapter.state["blocked"]
        adapter.attach(None)
        assert adapter.state == {"blocked": True}


@pytest.mark.parametrize("custom", [False, True])
def test_roster_edit_blocks_the_next_event_without_repeated_snapshot_reads(custom):
    surfaces = [InputSurface(), InputSurface()]
    controllers = [{"routeOpsController": Mock(), "cabController": Mock()} for _ in surfaces]
    panes = [QtDeckPane(bundle) for bundle in controllers]
    for pane, surface in zip(panes, surfaces):
        pane.workspace = surface
    profile_data = json.loads(DEFAULT_PROFILE.read_text())
    edit_button = 12 if custom else 3
    if custom:
        profile_data["ui"]["route_catalog"]["edit"] = [f"button:{edit_button}"]
    halt = Mock()
    router = QtDeckInputRouter(
        ControlProfile.from_dict(profile_data),
        left=lambda: panes[0],
        right=lambda: panes[1],
        focused=lambda: panes[0],
        global_actions={"halt": halt},
    )
    edit = DeckAction("horn", "focused", 1, "pressed", edit_button)
    assert router.ui_claims(edit)
    assert surfaces[0].api.reads == 1
    router.handle(edit)
    assert surfaces[0].api.actions == ["edit"]
    assert surfaces[0].api.reads == 2
    router.handle(DeckAction("sequence_control", "focused", 1, "pressed", 0))
    assert surfaces[0].api.reads == 3
    controllers[0]["routeOpsController"].fireRoute.assert_not_called()
    assert surfaces[1].api.reads == 0
    router.handle(DeckAction("sequence_control", "right", 1, "pressed", 0))
    assert surfaces[1].api.actions == [("select", 12)]
    assert surfaces[0].api.actions == ["edit"]
    router.handle(DeckAction("halt", "global", 1, "pressed"))
    halt.assert_called_once_with()


def test_poll_token_captures_each_workspace_once_and_keeps_typed_identity():
    surface = InputSurface()
    surface.api.current.update(
        catalog=False, accessory={"key": "operating:29"}, accessoryAnalog={"identity": ["relative", "vertical"]}
    )
    cab = SimpleNamespace(_target_generation=7, _controller_throttle_generation=8)
    pane = QtDeckPane({"cabController": cab})
    pane.workspace = surface
    with pane.input_operation():
        assert pane.input_token == ((7, 8), "ROUTE", False, None, False, "operating:29", ["relative", "vertical"])
        assert pane.input_state["accessoryAnalog"]["identity"] == ["relative", "vertical"]
    assert surface.api.reads == 1


# This native program has explicit setup; it does not slice another test's source.
# noinspection SpellCheckingInspection
NATIVE_INPUT = r'''
from pathlib import Path
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from pytrain_ui.qt.workspace_input import WorkspaceInput
import pytrain_ui.qt.qml

app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
source = b"""
import QtQuick
Item {
    id: surface
    property bool blocked: false
    property string selectedKey: ""
    readonly property var controllerInputState: ({scope: "ACCESSORY", blocked: blocked,
        catalog: true, row: {tmccId: 29, key: "accessory:29"}})
    readonly property var controllerRoster: ({inputRoster: roster})
    readonly property QtObject inputBridge: WorkspaceInput {
        workspace: surface
        routeView: route
        accessoryView: accessory
        catalog: catalog
    }
    function controllerClosePopup() { blocked = false }
    function controllerEditCatalog() { blocked = true }
    function controllerAccessoryBack() { return blocked }
    Item { id: unrelatedFirstChild }
    Item {
        id: roster
        property Item currentItem: Item { height: 62 }
        property int spacing: 6
    }
    Item {
        id: route
        function controllerPickerMove(delta) { return delta + 7 }
    }
    Item { id: accessory }
    Item {
        id: catalog
        function clearPendingMomentary(key) { surface.selectedKey = key }
    }
}
"""
directory = Path(pytrain_ui.qt.qml.__file__).parent
component.setData(source, QUrl.fromLocalFile(str(directory / "InputHarness.qml")))
assert not component.isError(), [error.toString() for error in component.errors()]
surfaces = [component.create(), component.create()]
assert all(surfaces), [error.toString() for error in component.errors()]
adapters = [WorkspaceInput(), WorkspaceInput()]
for adapter, surface in zip(adapters, surfaces):
    adapter.attach(surface)
with adapters[0].operation():
    snapshot = adapters[0].state
    assert isinstance(snapshot, dict) and snapshot["row"]["tmccId"] == 29
    assert snapshot["rosterStride"] == 68
    adapters[0].call("editRoster")
    assert adapters[0].state["blocked"] is True
    assert adapters[0].call("accessoryBack") is True
    assert adapters[0].call("moveRoutePicker", -2) == 5
    key = 'quoted "key" \\ unicode →'
    adapters[0].call("clearMomentary", key)
    assert surfaces[0].property("selectedKey") == key
    assert not adapters[1].state["blocked"]
    adapters[0].call("closePopup")
    assert not adapters[0].state["blocked"]
for surface in surfaces:
    surface.deleteLater()
app.processEvents()
'''


@pytest.mark.qt_gui
def test_native_public_input_api_converts_structured_values_and_keeps_panes_independent():
    result = subprocess.run(
        [sys.executable, "-c", NATIVE_INPUT],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
