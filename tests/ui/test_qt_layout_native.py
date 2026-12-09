"""Exercise the real single-pane and widescreen Qt layout host at Pi resolution."""

import os
import subprocess
import sys

import pytest


# Embedded Qt identifiers and protocol names retain their public API spelling.
# noinspection SpellCheckingInspection
LAYOUT_CHILD = r"""import sys, traceback
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch
from PySide6.QtCore import QTimer, QPointF, Qt, QSettings, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication, QWindow
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.db.comp_data import RouteData, SwitchData
from pytrain.db.components import RouteComponent
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SwitchCommandEnum, TMCC1EngineCommandEnum
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum as Sync
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.amc2_req import Amc2Req, Amc2Motor, Direction, OutputType, AccessType
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.irda_req import IrdaReq, IrdaSequence
from pytrain.pdi.constants import PdiCommand, Amc2Action, Bpc2Action, IrdaAction
from pytrain.gui.accessories.accessory_registry import AccessoryRegistry
from pytrain.gui.accessories.configured_accessory import ConfiguredAccessory
from pytrain.gui.accessories.accessory_gui_catalog import AccessoryGuiCatalog
from pytrain_ui.qt.app import run_layout
from pytrain_ui.qt.layout_config import PANELS
from pytrain_ui.qt.admin_controller import AdminController

settings_directory = TemporaryDirectory(prefix="pytrain-tile-view-")
store = ComponentStateStore.build()
base_state = store.get_state(CommandScope.BASE, 0)
layout_name_value = PropertyMock(return_value="Sprucewood Lines")
for scope, address, name in [
    (CommandScope.ENGINE, 1, "Test engine"),
    (CommandScope.ENGINE, 39, "Launch Pad"),
    (CommandScope.ACC, 26, "Wind turbine"),
    (CommandScope.ACC, 29, "Fluid loader"),
]:
    state = store.get_state(scope, address)
    state.initialize(scope, address)
    state.comp_data.road_name = name
config = Amc2Req(26, PdiCommand.AMC2_RX, Amc2Action.CONFIG)
# Seed a real CONFIG reply through its serializer; no hardware is involved.
config._access_type = AccessType.ACC
config._motor1 = Amc2Motor(1, OutputType.AC, Direction.AC, True, True, 60)
config._motor2 = Amc2Motor(2, OutputType.AC, Direction.AC, True, False, 95)
store.get_state(CommandScope.ACC, 26).update(Amc2Req(config.as_bytes))
for address in range(1, 19):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.update(Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=address % 2))
    state.comp_data.road_name = "North Passenger Terminal to Yard" if address == 1 else f"Power district {address}"
    state.comp_data.road_number = "9999" if address == 1 else str(address)
for address in (1, 2):
    state = store.get_state(CommandScope.SWITCH, address)
    state.initialize(CommandScope.SWITCH, address)
    state.comp_data.road_name = f"Turnout {address}"
    state.update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, address))
    route = RouteData(None, address)
    route.road_name = f"Route {address}"
    route.components = [RouteComponent(address, 0)]
    request = BaseReq(address, PdiCommand.BASE_MEMORY, scope=CommandScope.ROUTE, data_bytes=route.as_bytes())
    store.get_state(CommandScope.ROUTE, address).update(BaseReq(request.as_bytes))
sensor = store.get_state(CommandScope.ACC, 50)
sensor.initialize(CommandScope.ACC, 50)
sensor.comp_data.road_name = "Upper Main West"
sensor.comp_data.road_number = "0050"
sensor_state = store.get_state(CommandScope.IRDA, 50)
sensor_state.update(
    IrdaReq(50, PdiCommand.IRDA_RX, IrdaAction.SEQUENCE, sequence=IrdaSequence.JOURNEY_BEGIN_JOURNEY_END)
)
registry = AccessoryRegistry.get()
registry.bootstrap()
configured = ConfiguredAccessory(
    {"gui": "smoke", "tmcc_id": 29, "instance_id": "loader"}, registry, AccessoryGuiCatalog()
)
failures = []
qml_warnings = []
sent = []
qInstallMessageHandler(
    lambda _type, _context, message: (
        qml_warnings.append(message)
        if ".qml" in message or "TypeError" in message or "ReferenceError" in message
        else None
    )
)


def pump_events(milliseconds):
    deadline = monotonic() + milliseconds / 1000
    while monotonic() < deadline:
        QGuiApplication.processEvents()
        sleep(.002)


def wait_until(predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        pump_events(5)
    assert predicate()


def capture(request, **kwargs):
    sent.append(request)
    if isinstance(request, Amc2Req) and request.pdi_command == PdiCommand.AMC2_SET:
        store.get_state(CommandScope.ACC, 26).update(Amc2Req(request.as_bytes))


def app_factory(argv):
    app = QGuiApplication(argv)

    def checks():
        try:
            window = next(w for w in app.allWindows() if w.title().startswith("PyTrain"))
            if len(sys.argv) > 2:
                screen_size = app.primaryScreen().size()
                assert window.width() == screen_size.width()
                assert window.height() == screen_size.height()
                assert window.visibility() == QWindow.Visibility.FullScreen, "The window must be fullscreen"
                layouts = QQmlEngine.contextForObject(window).contextProperty("layoutPaneControllers")
                assert all(item.tileView.preferredColumns == 3 for item in layouts)
                print("LAYOUT_NATIVE_OK")
                return

            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)

            def named(name, parent=None):
                return next(item for item in descendants(parent or window.contentItem()) if item.objectName() == name)

            def evaluate(source, target):
                expression = QQmlExpression(QQmlEngine.contextForObject(target), target, source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0] if isinstance(result, tuple) else result

            def click(item, wait=60, x=0.5):
                point = item.mapToScene(QPointF(item.width() * x, item.height() / 2)).toPoint()
                QTest.mouseClick(window, Qt.LeftButton, pos=point)
                pump_events(wait)

            def check_motor_controls():
                boards = named("layoutMotorBoards", pane)
                for control in descendants(boards):
                    name = control.objectName()
                    if not control.isVisible() or not name.startswith(
                        ("layoutMotorSlider", "layoutMotorOn", "layoutMotorOff")
                    ):
                        continue
                    top = control.mapToItem(boards, QPointF(0, 0))
                    bottom = control.mapToItem(boards, QPointF(control.width(), control.height()))
                    assert top.x() >= -1 and top.y() >= -1
                    assert bottom.x() <= boards.width() + 1
                    assert bottom.y() <= boards.height() + 1, "Motor and light controls must fit without scrolling"
                    if name.startswith("layoutMotorSlider"):
                        thumb = named("throttleThumb", control)
                        assert control.height() - thumb.height() >= 50, "Sliders need usable travel beyond the thumb"
                    else:
                        assert bottom.y() - top.y() >= 48, "Power keys must remain large enough to tap"
                        label = named("layoutMotorPowerLabel", control)
                        assert evaluate("font.pixelSize", label) >= 22
                        assert label.property("truncated") is False

            panes = [named("layoutPane" + str(index)) for index in range(int(sys.argv[1]))]
            pane = panes[0]
            controller = pane.property("controller")
            assert controller.tileView.preferredColumns == 1
            controller.tileView.setPreferredColumns(2)
            pump_events(40)
            grid = named("layoutTileGrid", pane)
            assert grid.property("columns") == 2
            initial_cell_height = grid.property("cellHeight")
            assert initial_cell_height >= 106
            sort_row = named("layoutSortRow", pane)
            filter_bar = named("layoutFilterBar", pane)
            sort_bottom = sort_row.mapToScene(QPointF(0, sort_row.height())).y()
            show_unnamed = named("layoutShowUnnamed", pane)
            assert show_unnamed.property("text") == "Show Unnamed"
            assert evaluate("font.pixelSize", show_unnamed) == 20
            sort_row = named("layoutSortRow", pane)
            sort_faces = [item for item in descendants(sort_row) if item.objectName() == "buttonBevel"]
            assert len(sort_faces) == 3
            assert all(face.property("beveled") is False for face in sort_faces)
            assert all(face.property("sideBevelWidth") == 0 for face in sort_faces)
            assert all(
                item.property("perspectiveTilt") == 0
                for item in descendants(sort_row)
                if item.objectName() == "cabButtonLabel"
            )
            assert show_unnamed.mapToScene(QPointF(0, 0)).y() - sort_bottom >= 16
            unnamed_bottom = show_unnamed.mapToScene(QPointF(0, show_unnamed.height())).y()
            assert filter_bar.mapToScene(QPointF(0, 0)).y() - unnamed_bottom >= 16
            context = QQmlEngine.contextForObject(grid).engine().rootContext()
            context.setContextProperty("layoutScaleBy", 1.25)
            pump_events(30)
            assert grid.property("cellHeight") >= 132.5
            assert grid.property("columns") <= 2
            for factor in [1.0, 1.5]:
                context.setContextProperty("layoutScaleBy", factor)
                pump_events(30)
                filter_tab = named("layoutFilterAll", pane)
                assert filter_tab.height() == 60 * factor
                assert evaluate("font.pixelSize", filter_tab.property("contentItem")) == 22 * factor
            context.setContextProperty("layoutScaleBy", 1.0)
            pump_events(30)
            assert grid.property("count") == 18
            unnamed = store.get_state(CommandScope.ACC, 19)
            unnamed.initialize(CommandScope.ACC, 19)
            unnamed.update(Bpc2Req(19, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=0))
            pump_events(100)
            assert not unnamed.is_user_defined
            assert grid.property("count") == 18, "Generated power-district names must remain hidden"
            click(show_unnamed)
            assert grid.property("count") == 19
            click(show_unnamed)
            assert grid.property("count") == 18
            column_picker = named("layoutColumnPicker", pane)

            def choose_columns(count):
                click(column_picker, 30)
                click(named("layoutColumnOption" + str(count)), 60)

            choose_columns(1)
            assert grid.property("columns") == 1
            assert grid.property("cellHeight") > initial_cell_height
            first_name = named("layoutRoadName:ACC:1", grid)
            assert evaluate("font.pixelSize", first_name) >= 38
            assert first_name.property("text") == "North Passenger Terminal to Yard #9999", first_name.property("text")
            assert first_name.property("truncated") is False
            badge = named("layoutTileBadge:ACC:1", pane)
            assert badge.width() >= 80
            state_label = named("layoutTileStatus:ACC:1", badge)
            number_label = named("layoutTileNumber:ACC:1", badge)
            assert state_label.property("text") == "On"
            assert state_label.parentItem() is badge
            assert (
                state_label.mapToItem(badge, QPointF(0, 0)).y()
                >= number_label.mapToItem(badge, QPointF(0, number_label.height())).y() + 5
            )
            assert state_label.y() + state_label.height() <= badge.height() - 5
            for other_pane in panes:
                assert other_pane.property("controller").tileView.preferredColumns == 1
            controller.selectPanel("routes")
            pump_events(60)
            assert named("layoutFilterUnset", pane).property("text") == "Unset"
            store.get_state(CommandScope.SWITCH, 2).update(CommandReq.build(TMCC1SwitchCommandEnum.OUT, 2))
            for _attempt in range(50):
                if named("layoutTileStatus:ROUTE:2", pane).property("text") == "Unset":
                    break
                pump_events(20)
            assert named("layoutTileStatus:ROUTE:2", pane).property("text") == "Unset", (
                store.get_state(CommandScope.SWITCH, 2).is_out,
                store.get_state(CommandScope.ROUTE, 2).is_aligned,
                controller.rows,
            )
            store.get_state(CommandScope.SWITCH, 2).update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 2))
            pump_events(40)
            assert grid.property("columns") == 1
            controller.selectPanel("power")
            pump_events(40)
            window.setWidth(1920 * len(panes))
            pump_events(60)
            assert column_picker.property("count") == 4
            choose_columns(4)
            assert grid.property("columns") == 4
            window.setWidth(720 * len(panes))
            pump_events(60)
            assert grid.property("columns") <= 2
            assert controller.tileView.preferredColumns == 4
            window.setWidth(1920 * len(panes))
            pump_events(60)
            assert grid.property("columns") == 4
            window.setWidth(800 * len(panes))
            pump_events(60)
            choose_columns(2)
            scroll_bar = named("layoutTileScrollBar", pane)
            assert scroll_bar.isVisible()
            window.setHeight(1800)
            pump_events(60)
            wait_until(lambda: not scroll_bar.isVisible() and evaluate("gutterWidth", scroll_bar) == 0)
            assert not scroll_bar.isVisible()
            assert evaluate("gutterWidth", scroll_bar) == 0
            assert abs(grid.property("cellWidth") * 2 - grid.width()) <= 1
            window.setHeight(480)
            pump_events(60)
            assert scroll_bar.isVisible()
            header = named("layoutPanelChooser", pane)
            stop = named("layoutAllStop", pane)
            header_pos = header.mapToScene(QPointF(header.width(), header.height() / 2))
            stop_pos = stop.mapToScene(QPointF(0, 0))
            assert stop_pos.x() - header_pos.x() >= 23, "The screen chooser is too close to ALL STOP"
            assert header.width() <= 420
            assert evaluate("font.pixelSize", header.property("contentItem")) == 26
            header_bottom = stop.mapToScene(QPointF(0, stop.height())).y()
            assert sort_row.mapToScene(QPointF(0, 0)).y() - header_bottom >= 20
            pane_center = pane.mapToScene(QPointF(pane.width() / 2, 0)).x()
            assert abs(header.mapToScene(QPointF(header.width() / 2, 0)).x() - pane_center) <= 1
            title = named("layoutTitle", pane)
            assert abs(title.mapToScene(QPointF(title.width() / 2, 0)).x() - pane_center) <= 1
            assert evaluate("font.pixelSize", title) == 32
            assert stop.height() >= header.height() + 25, "ALL STOP does not span both title rows"
            assert stop.property("text") == "ALL\nSTOP"
            assert stop.property("contentItem").property("lineCount") == 2
            assert evaluate("fontInfo.pixelSize", stop.property("contentItem")) >= 28
            assert evaluate("border.width", pane) == 10
            for label, expected in [("On", 9), ("Off", 9), ("All", 18)]:
                click(named("layoutFilter" + label, pane))
                assert grid.property("count") == expected, (label, grid.property("count"), expected)
            for columns in [1, 2]:
                choose_columns(columns)
                evaluate("positionViewAtIndex(14, GridView.Beginning)", grid)
                pump_events(60)
                active_tile = named("layoutTile:ACC:15", pane)
                scroll_y = grid.property("contentY")
                tile_y = active_tile.mapToScene(QPointF(0, 0)).y()
                assert scroll_y > 0
                previous_commands = len(sent)
                next_state = 0 if store.get_state(CommandScope.ACC, 15).is_aux_on else 1
                click(active_tile)
                assert any(
                    isinstance(request, CommandReq) and request.address == 15 for request in sent[previous_commands:]
                )
                store.get_state(CommandScope.ACC, 15).update(
                    Bpc2Req(15, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=next_state)
                )
                controller.refresh()
                # The background reader may need its coalesced follow-up after an in-flight capture.
                # Wait for authoritative feedback; delegate and viewport assertions remain unchanged.
                wait_until(lambda: evaluate("modelData.state", active_tile) == next_state)
                assert named("layoutTile:ACC:15", pane) is active_tile
                assert evaluate("modelData.state", active_tile) == next_state
                assert named("layoutTileStatus:ACC:15", active_tile).property("text") == ("On" if next_state else "Off")
                assert abs(grid.property("contentY") - scroll_y) <= 1
                assert abs(active_tile.mapToScene(QPointF(0, 0)).y() - tile_y) <= 1
                store.get_state(CommandScope.ACC, 3).update(
                    Bpc2Req(3, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=0)
                )
                controller.refresh()
                wait_until(lambda: next(row["state"] for row in controller.rows if row["key"] == "ACC:3") == 0)
                assert abs(grid.property("contentY") - scroll_y) <= 1
            choose_columns(1)
            click(named("layoutFilterOn", pane))
            evaluate("positionViewAtIndex(5, GridView.Beginning)", grid)
            pump_events(60)
            filtered_y = grid.property("contentY")
            assert filtered_y > 0
            click(named("layoutTile:ACC:13", pane))
            store.get_state(CommandScope.ACC, 13).update(Bpc2Req(13, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=0))
            controller.refresh()
            wait_until(lambda: grid.property("count") == 7)
            assert grid.property("count") == 7
            assert abs(grid.property("contentY") - filtered_y) <= grid.property("cellHeight")
            assert grid.property("contentY") > 0
            for address in [3, 13]:
                store.get_state(CommandScope.ACC, address).update(
                    Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=1)
                )
            controller.refresh()
            wait_until(lambda: sum(row["state"] == 1 for row in controller.rows) == 9)
            click(named("layoutFilterAll", pane))
            choose_columns(2)
            controller.selectPanel("switches")
            pump_events(80)
            switch_tile = named("layoutTile:SWITCH:1", pane)
            rename = SwitchData(None, 1)
            rename.road_name = "Renamed Gantry"
            rename.road_number = "0001"
            reply = BaseReq(1, PdiCommand.BASE_MEMORY, scope=CommandScope.SWITCH, data_bytes=rename.as_bytes())
            store.get_state(CommandScope.SWITCH, 1).update(BaseReq(reply.as_bytes))
            for _attempt in range(50):
                if named("layoutRoadName:SWITCH:1", pane).property("text") == "Renamed Gantry #0001":
                    break
                pump_events(20)
            assert named("layoutTile:SWITCH:1", pane) is switch_tile
            assert named("layoutRoadName:SWITCH:1", pane).property("text") == "Renamed Gantry #0001", controller.rows
            controller.selectPanel("accessories")
            for pane_width, pane_height, columns, factor in [
                (720, 1280, 1, 1.0),
                (720, 1280, 2, 1.0),
                (480, 800, 1, 1.25),
                (800, 480, 2, 1.25),
            ]:
                context.setContextProperty("layoutScaleBy", factor)
                window.setWidth(pane_width * len(panes))
                window.setHeight(pane_height)
                pump_events(60)
                if column_picker.isVisible():
                    choose_columns(columns)
                else:
                    assert columns == grid.property("columns") == 1
                summary = named("layoutTileSummary:irda:50", pane)
                sensor_tile = summary.parentItem().parentItem()
                assert not named("layoutTileStatus:irda:50", pane).isVisible()
                expected = next(row["stateSummary"] for row in controller.accessories.rows if row["key"] == "irda:50")
                assert summary.property("text") == expected
                assert summary.isVisible() and not summary.property("truncated")
                assert summary.property("contentHeight") <= summary.height() + 1
                bottom = summary.mapToItem(sensor_tile, QPointF(summary.width(), summary.height()))
                assert bottom.x() <= sensor_tile.width() + 1 and bottom.y() <= sensor_tile.height() + 1, (
                    pane_width,
                    pane_height,
                    columns,
                    factor,
                    bottom.x(),
                    bottom.y(),
                    sensor_tile.width(),
                    sensor_tile.height(),
                    summary.width(),
                    summary.height(),
                )
                assert evaluate("String(color)", sensor_tile) == "#27343f"
                assert "Unknown" not in evaluate("Accessible.name", sensor_tile)
            sensor_state.update(IrdaReq(50, PdiCommand.IRDA_RX, IrdaAction.SEQUENCE, sequence=IrdaSequence.NONE_BELL))
            for _ in range(50):
                pump_events(20)
                if summary.property("text") == "R → L: None · L → R: Bell":
                    break
            assert summary.property("text") == "R → L: None · L → R: Bell"
            assert summary.parentItem().parentItem() is sensor_tile
            context.setContextProperty("layoutScaleBy", 1.0)
            window.setWidth(800 * len(panes))
            controller.selectPanel("motors")
            window.setHeight(900)
            pump_events(100)
            board_title = named("layoutMotorBoardTitle", pane)
            assert evaluate("font.pixelSize", board_title) == 30
            assert evaluate("font.bold", board_title) is True
            title_bottom = board_title.mapToScene(QPointF(0, board_title.height())).y()
            tab_strip = named("layoutMotorTabs", pane)
            assert title_bottom <= tab_strip.mapToScene(QPointF(0, 0)).y()
            assert abs(board_title.mapToItem(pane, QPointF(board_title.width() / 2, 0)).x() - pane.width() / 2) <= 1
            assert board_title.property("text").endswith("#0026")
            key = controller.rows[0]["key"]
            assert controller.motorView(key)["motors"][0] == {"level": 60, "on": True}
            synchronize = named("layoutMotorSynchronize", pane)
            assert synchronize.isVisible() and synchronize.isEnabled()
            previous_commands = len(sent)
            position = synchronize.mapToScene(synchronize.boundingRect().center()).toPoint()
            QTest.mousePress(window, Qt.LeftButton, pos=position)
            assert len(sent) == previous_commands
            QTest.mouseRelease(window, Qt.LeftButton, pos=position)
            pump_events(80)
            packets = [packet for packet in sent[previous_commands:] if isinstance(packet, Amc2Req)]
            assert len(packets) == 1 and packets[0].motor == 2 and packets[0].speed == 60
            assert controller.motorView(key)["motors"] == [{"level": 60, "on": True}] * 2
            assert not synchronize.isEnabled()
            off = named("layoutMotorOff1", pane)
            assert off.height() >= 144
            power_icon = named("layoutMotorPowerIcon", off)
            power_label = named("layoutMotorPowerLabel", off)
            assert power_icon.width() == 64 and power_icon.height() == 64
            assert evaluate("font.pixelSize", power_label) == 28
            label_bottom = power_label.mapToScene(QPointF(0, power_label.height())).y()
            button_bottom = off.mapToScene(QPointF(0, off.height())).y()
            assert button_bottom - label_bottom >= 12
            context.setContextProperty("layoutScaleBy", 1.25)
            pump_events(30)
            assert off.height() >= 180
            assert power_icon.width() == 80
            assert evaluate("font.pixelSize", power_label) == 35
            context.setContextProperty("layoutScaleBy", 1.0)
            for pane_width, pane_height, factor in [
                (800, 480, 1.0),
                (800, 480, 1.25),
                (480, 800, 1.0),
                (720, 1280, 1.0),
            ]:
                window.setWidth(pane_width * len(panes))
                window.setHeight(pane_height)
                context.setContextProperty("layoutScaleBy", factor)
                pump_events(60)
                check_motor_controls()
            window.setWidth(800 * len(panes))
            window.setHeight(480)
            pump_events(60)
            click(off, 450)
            assert controller.motorView(key)["motors"][0] == {"level": 60, "on": False}
            # Two completed taps anywhere within the same control, within 400 ms.
            off = named("layoutMotorOff1", pane)
            click(off, 40, x=0.2)
            click(off, 70, x=0.8)
            assert controller.motorView(key)["motors"][0] == {"level": 0, "on": False}
            on = named("layoutMotorOn1", pane)
            click(on, 40, x=0.2)
            click(on, 70, x=0.8)
            assert controller.motorView(key)["motors"][0] == {"level": 100, "on": True}
            assert any(isinstance(request, Amc2Req) and request.speed == 100 for request in sent)
            assert named("layoutMotorSlider1", pane).height() > 65
            # Select Lights, then return to Motors without losing per-output state.
            tabs = [item for item in descendants(pane) if item.property("text") == "Lights" and item.isVisible()]
            click(tabs[0])
            pump_events(70)
            assert not named("layoutMotorSynchronize", pane).isVisible()
            assert named("layoutMotorSlider4", pane).isVisible()
            check_motor_controls()
            window.setWidth(480 * len(panes))
            pump_events(100)
            first_lights = named("layoutLightsFirstTab", pane)
            second_lights = named("layoutLightsSecondTab", pane)
            assert first_lights.property("text") == "Lights 1–2"
            assert not named("layoutMotorSynchronize", pane).isVisible()
            assert second_lights.isVisible()
            narrow_center = pane.mapToScene(QPointF(pane.width() / 2, 0)).x()
            assert abs(header.mapToScene(QPointF(header.width() / 2, 0)).x() - narrow_center) <= 1

            def visible_outputs():
                return sorted(
                    item.objectName()
                    for item in descendants(pane)
                    if item.isVisible() and item.objectName().startswith("layoutMotorSlider")
                )

            assert visible_outputs() == ["layoutMotorSlider1", "layoutMotorSlider2"]
            strip = named("layoutMotorTabs", pane)
            boards = named("layoutMotorBoards", pane)
            assert strip.height() == 60, "Tabs that fit must not reserve scrollbar space"
            assert not any(item.objectName() == "buttonBevel" for item in descendants(strip))
            assert evaluate("font.pixelSize", first_lights.property("contentItem")) == 22
            gap = boards.mapToScene(QPointF(0, 0)).y() - strip.mapToScene(QPointF(0, strip.height())).y()
            assert abs(gap - 4) <= 1, "Measure the content gap from the visible tab edge"
            click(second_lights)
            assert not named("layoutMotorSynchronize", pane).isVisible()
            assert visible_outputs() == ["layoutMotorSlider3", "layoutMotorSlider4"]
            click(named("layoutMotorOn3", pane), 40, x=0.2)
            click(named("layoutMotorOn3", pane), 70, x=0.8)
            assert any(isinstance(packet, Amc2Req) and packet.lamp == 3 and packet.level == 100 for packet in sent)
            assert controller.motorView(key)["lights"][2]["on"]
            assert not controller.motorView(key)["lights"][0]["on"]
            click(first_lights)
            assert visible_outputs() == ["layoutMotorSlider1", "layoutMotorSlider2"]
            window.setWidth(800 * len(panes))
            pump_events(100)
            assert first_lights.property("text") == "Lights"
            assert not second_lights.isVisible()
            assert visible_outputs() == [
                "layoutMotorSlider1",
                "layoutMotorSlider2",
                "layoutMotorSlider3",
                "layoutMotorSlider4",
            ]
            assert controller.motorView(key)["lights"][2]["on"]
            assert controller.motorView(key)["motors"][0]["level"] == 100
            if len(panes) > 1:
                assert panes[1].property("controller").panel == "power"
            controller.selectPanel("operating")
            pump_events(100)
            thumbnail = named("layoutThumbnail:configured:loader", pane)
            assert not named("layoutShowUnnamed", pane).isVisible()
            assert named("layoutColumnPicker", pane).isVisible()
            assert named("layoutTileBadge:configured:loader", pane).width() >= 80
            window.setWidth(720 * len(panes))
            pump_events(70)
            assert named("layoutColumnPicker", pane).property("count") >= 2
            choose_columns(2)
            road_name = named("layoutRoadName:configured:loader", pane)
            assert thumbnail.mapToScene(QPointF(0, thumbnail.height())).y() <= road_name.mapToScene(QPointF(0, 0)).y()
            assert not named("layoutTileStatus:configured:loader", pane).isVisible()
            assert thumbnail.isVisible()
            assert thumbnail.width() == 64 and thumbnail.height() == 50
            assert thumbnail.property("source").toString()
            assert header.property("contentItem").property("truncated") is False, "The longest panel title must fit"
            window.setWidth(480 * len(panes))
            pump_events(70)
            assert header.property("contentItem").property("truncated") is False, "The title must fit a narrow pane"
            window.setWidth(800 * len(panes))
            pump_events(70)
            controller.openAccessory("configured:loader")
            pump_events(100)
            assert controller.detail["operations"][-1]["imageSource"].endswith("smoke-fluid.png")
            fixed_controls = named("layoutOperatingControls", pane)
            assert fixed_controls.property("controlsOnly")
            assert not evaluate("parent instanceof Flickable", fixed_controls)
            accessory_tabs = named("layoutAccessoryTabs", pane)
            accessory_header = named("layoutAccessoryHeader", pane)
            back = named("layoutAccessoryBack", pane)
            assert back.isVisible() and back.property("beveled")
            assert back.mapToItem(pane, QPointF(0, 0)).y() < header.mapToItem(pane, QPointF(0, 0)).y()
            accessory_title = named("layoutAccessoryTitle", pane)
            assert (
                abs(accessory_title.mapToItem(pane, QPointF(accessory_title.width() / 2, 0)).x() - pane.width() / 2)
                <= 1
            )
            assert accessory_header.height() == 56
            assert accessory_tabs.height() == 46
            controls_tab = next(item for item in descendants(accessory_tabs) if item.property("text") == "Controls")
            context.setContextProperty("layoutScaleBy", 1.5)
            pump_events(30)
            assert accessory_tabs.height() == 69
            assert evaluate("font.pixelSize", controls_tab.property("contentItem")) == 33
            context.setContextProperty("layoutScaleBy", 1.0)
            pump_events(30)
            header_bottom = accessory_header.mapToScene(QPointF(0, accessory_header.height())).y()
            assert accessory_tabs.mapToScene(QPointF(0, 0)).y() - header_bottom >= 12
            for button in descendants(fixed_controls):
                if not button.isVisible() or not button.objectName().startswith("accessoryOperation-"):
                    continue
                bottom = button.mapToItem(fixed_controls, QPointF(0, button.height())).y()
                assert bottom <= fixed_controls.height() + 1, "Fixed controls must fit without scrolling"
                if button.property("text") in ("On", "Off"):
                    assert button.property("font").pixelSize() >= 20
                    caption = next(
                        item
                        for item in descendants(button)
                        if item != button and item.property("text") == button.property("text")
                    )
                    caption_bottom = caption.mapToItem(button, QPointF(0, caption.height())).y()
                    assert caption_bottom <= button.height() - 6, "Caption ink must stay clear of the button border"
            window.setHeight(1280)
            pump_events(70)
            artwork = named("accessoryArtwork", fixed_controls)
            controls_frame = named("accessoryOperationFrame", fixed_controls)
            image_bottom = artwork.mapToItem(fixed_controls, QPointF(0, artwork.height())).y()
            controls_top = controls_frame.mapToItem(fixed_controls, QPointF(0, 0)).y()
            assert 0 <= controls_top - image_bottom <= 20, "Controls must sit directly below the image"
            acc = next(item for item in descendants(pane) if item.property("text") == "ACC" and item.isVisible())
            click(acc)
            acc_page = named("layoutOperatingAcc", pane)
            keypad = named("accessoryCabKey_1", acc_page)
            throttle = named("tmccAccessoryThrottle", acc_page)
            assert evaluate("font.pixelSize", keypad) >= 32
            assert keypad.property("iconSize") >= 80
            viewport = named("accessoryKeypadViewport", acc_page)
            assert not evaluate("this instanceof Flickable", viewport)
            assert keypad.height() >= 150
            last_key = named("accessoryCabKey_AUX2_OPT_ONE", acc_page)
            bottom = last_key.mapToItem(viewport, QPointF(0, last_key.height())).y()
            assert bottom <= viewport.height() + 1, "All keypad rows must fit without scrolling"
            brake_key = named("accessoryCabKey_BRAKE", acc_page)
            caption = named("functionButtonLabel", brake_key)
            assert caption.property("truncated") is False
            coupler_key = named("accessoryCabKey_FRONT_COUPLER", acc_page)
            coupler_caption = named("functionButtonLabel", coupler_key)
            assert coupler_caption.property("truncated") is False
            assert abs(coupler_key.width() - keypad.width()) <= 1
            assert abs(coupler_key.height() - keypad.height()) <= 1
            key_face = named("buttonBevel", coupler_key)
            surface = named("raisedButtonSurface", coupler_key)
            assert key_face.property("lowerDepth") >= 8
            surface_bottom = surface.mapToItem(coupler_key, QPointF(0, surface.height())).y()
            caption_bottom = coupler_caption.mapToItem(coupler_key, QPointF(0, coupler_caption.height())).y()
            caption_top = coupler_caption.mapToItem(coupler_key, QPointF(0, 0)).y()
            assert caption_top >= surface_bottom - 1, "Captions belong on the lower bevel"
            assert caption_bottom <= coupler_key.height() - 4
            assert key_face.property("sideBevelWidth") == 0
            assert surface.x() <= 2
            assert surface.width() >= coupler_key.width() - 4
            assert coupler_caption.property("perspectiveTilt") == 30
            top_right = coupler_caption.mapToItem(coupler_key, QPointF(coupler_caption.width(), 0))
            top_left = coupler_caption.mapToItem(coupler_key, QPointF(0, 0))
            bottom_right = coupler_caption.mapToItem(
                coupler_key, QPointF(coupler_caption.width(), coupler_caption.height())
            )
            bottom_left = coupler_caption.mapToItem(coupler_key, QPointF(0, coupler_caption.height()))
            ratio = (bottom_right.x() - bottom_left.x()) / (top_right.x() - top_left.x())
            # A 30-degree tilt projects the bottom edge at half the caption height over a 220-pixel distance.
            expected_ratio = 220 / (220 + coupler_caption.height() * 0.5)
            assert abs(ratio - expected_ratio) < 0.001, "Captions must use the shared 30-degree projection"
            assert abs(bottom_right.x() + bottom_left.x() - top_right.x() - top_left.x()) < 0.01, (
                "Perspective must keep captions centered on their keys"
            )
            assert any(
                item.property("source") and str(item.property("source").toString()).endswith("front-coupler-relief.png")
                for item in descendants(coupler_key)
            )
            surface_top = surface.mapToItem(coupler_key, QPointF(0, 0)).y()
            key_size = (coupler_key.width(), coupler_key.height())
            border_color = evaluate("this.border.color.toString()", key_face)
            border_width = evaluate("this.border.width", key_face)
            assert coupler_caption.opacity() == 1
            sample = coupler_key.mapToScene(QPointF(coupler_key.width() * 0.25, coupler_key.height() * 0.45)).toPoint()
            normal_pixel = window.grabWindow().pixelColor(sample)

            point = coupler_key.mapToScene(coupler_key.boundingRect().center()).toPoint()
            QTest.mousePress(window, Qt.LeftButton, pos=point)
            pump_events(20)
            assert key_face.property("depressed")
            assert coupler_caption.opacity() == 0.6
            assert evaluate("this.border.color.toString()", key_face) == border_color
            assert evaluate("this.border.width", key_face) == border_width
            pressed_pixel = window.grabWindow().pixelColor(sample)
            assert pressed_pixel.lightnessF() < normal_pixel.lightnessF(), "Pressing must remove the center glow"
            assert surface.mapToItem(coupler_key, QPointF(0, 0)).y() > surface_top
            assert (coupler_key.width(), coupler_key.height()) == key_size
            QTest.mouseRelease(window, Qt.LeftButton, pos=point)
            pump_events(180)
            assert not key_face.property("depressed")
            assert coupler_caption.opacity() == 1
            assert keypad.width() >= 70, "ACC keys must retain a useful touch width"
            assert 108 <= throttle.width() <= 164, "The throttle must stay in its own bounded column"
            slider = named("tmccAccessoryThrottleSlider", acc_page)
            assert slider.height() >= 70
            window.setHeight(480)
            pump_events(70)
            bottom = last_key.mapToItem(viewport, QPointF(0, last_key.height())).y()
            assert bottom <= viewport.height() + 1, "Short screens must fit all keypad rows"
            assert last_key.height() > 0
            assert not evaluate("this instanceof Flickable", viewport)
            assert throttle.mapToScene(QPointF(0, 0)).x() > keypad.mapToScene(QPointF(0, 0)).x() + keypad.width()
            info = next(item for item in descendants(pane) if item.property("text") == "Info" and item.isVisible())
            click(info)
            pump_events(80)
            assert controller.info.model["tmccId"] == 29
            assert not any(item.isVisible() and item.property("text") == "Close" for item in descendants(pane))
            # PyControls displays identity information but delegates editing to PyCab.
            number_button = next(
                item
                for item in descendants(pane)
                if str(item.property("text") or "").startswith("Road Number\n") and item.isVisible()
            )
            assert not number_button.isEnabled()
            before = len(sent)
            click(number_button)
            assert not any(
                item.isVisible() and item.objectName() == "stateInfoFieldEntry"
                for item in descendants(window.contentItem())
            )
            assert not any(
                item.isVisible() and item.objectName() in {"stateInfoClearButton", "saveAccessoryIdentity"}
                for item in descendants(pane)
            )
            assert len(sent) == before, "Read-only information must not send identity edits or Clear"
            click(named("layoutAccessoryBack", pane))
            assert not controller.detail
            controller.selectPanel("routes")
            controller.selectPanel("launch")
            pump_events(80)
            assert named("layoutLaunchCountdown", pane).property("text") == "-00:00"
            status = named("layoutLaunchStatus", pane)
            toolbar = named("layoutLaunchToolbar", pane)
            launch_key = named("layoutLaunchButton", pane)
            assert status.height() >= 84
            assert evaluate("font.pixelSize", status) == 60
            assert launch_key.width() >= 185
            assert named("layoutAbortButton", pane).width() >= 185
            power_key = named("layoutLaunchPower", pane)
            assert power_key.width() >= 106 and power_key.height() >= 104
            for artwork_key in descendants(toolbar):
                if artwork_key.objectName().startswith("layoutLaunchArtwork"):
                    picture = named("launchArtworkImage", artwork_key)
                    top_left = picture.mapToItem(artwork_key, QPointF(0, 0))
                    assert top_left.x() >= 3.99 and top_left.y() >= 3.99
                    assert top_left.x() + picture.width() <= artwork_key.width() - 3.99
                    assert top_left.y() + picture.height() <= artwork_key.height() - 3.99
            assert toolbar.mapToScene(QPointF(0, 0)).y() > status.mapToScene(QPointF(0, status.height())).y()
            window.setWidth(720 * len(panes))
            pump_events(70)
            row_keys = [
                named(name, pane)
                for name in [
                    "layoutLaunchPower",
                    "layoutLaunchLights",
                    "layoutLaunchArtworksiren",
                    "layoutLaunchArtworkklaxon",
                    "layoutLaunchArtworkleft",
                    "layoutLaunchArtworkright",
                ]
            ]
            row_top = row_keys[0].mapToScene(QPointF(0, 0)).y()
            for key_button in row_keys:
                assert abs(key_button.mapToScene(QPointF(0, 0)).y() - row_top) <= 1
                left_edge = key_button.mapToItem(toolbar, QPointF(0, 0)).x()
                assert left_edge >= -0.01 and left_edge + key_button.width() <= toolbar.width() + 1
                assert key_button.width() >= 100, "The Pi row must retain large control buttons"
            window.setWidth(800 * len(panes))
            pump_events(70)
            window.setHeight(900)
            pump_events(70)
            assert status.height() >= 84
            assert evaluate("font.pixelSize", status) == 60
            launch_viewport = named("layoutLaunchViewport", pane)
            assert not evaluate("this instanceof Flickable", launch_viewport)
            toolbar_bottom = toolbar.mapToItem(launch_viewport, QPointF(0, toolbar.height())).y()
            assert toolbar_bottom <= launch_viewport.height() + 1
            assert (
                toolbar.mapToScene(QPointF(0, 0)).y() - launch_key.mapToScene(QPointF(0, launch_key.height())).y()
                <= status.height() + 14
            )
            window.setHeight(480)
            pump_events(70)
            controller.launch.togglePower()
            pump_events(40)
            assert controller.launch.model["powered"]
            controller.launch.commandReceived.emit(CommandReq.build(TMCC1EngineCommandEnum.REAR_COUPLER, 39))
            pump_events(40)
            assert status.property("text") == "All Systems Nominal"
            assert status.property("truncated") is False
            assert toolbar.mapToScene(QPointF(0, 0)).y() >= status.mapToScene(QPointF(0, status.height())).y()
            controller.launch.commandReceived.emit(CommandReq.build(TMCC1EngineCommandEnum.BLOW_HORN_ONE, 39))
            pump_events(40)
            siren = named("layoutLaunchArtworksiren", pane)
            assert siren.property("flashing")
            pump_events(270)
            assert not siren.property("flashOn"), "The active beacon must visibly alternate frames"
            assert named("launchArtworkImage", siren).property("source").toString().endswith("red_light_off.jpg")
            controller.launch.commandReceived.emit(CommandReq.build(TMCC1EngineCommandEnum.RING_BELL, 39))
            pump_events(40)
            assert named("layoutLaunchArtworkklaxon", pane).property("flashing")
            assert any(
                request.command.name == "START_UP_IMMEDIATE" for request in sent if isinstance(request, CommandReq)
            )
            for panel in PANELS:
                controller.selectPanel(panel)
                pump_events(30)
                assert evaluate("String(border.color)", pane) == PANELS[panel][1]
                if panel in ["power", "switches", "routes", "accessories", "operating"]:
                    assert named("layoutShowUnnamed", pane).isVisible() == (
                        panel in ["power", "switches", "accessories"]
                    )
                    for state_label in [
                        item
                        for item in descendants(pane)
                        if item.isVisible() and item.objectName().startswith("layoutTileStatus:")
                    ]:
                        badge = state_label.parentItem()
                        assert badge.objectName().startswith("layoutTileBadge:")
                        assert state_label.property("truncated") is False
                        assert state_label.y() + state_label.height() <= badge.height() - 5
                if panel in ("operating", "admin"):
                    assert header.property("contentItem").property("truncated") is False
                if panel == "admin":
                    assert header.property("currentText") == "Manage PyTrain"
                    reload_button = named("layoutAdminRESYNC", pane)
                    assert reload_button.property("text") == "Reload Database"
                    assert reload_button.property("holdThreshold") == 1000
                    quit_button = named("layoutAdminQUIT", pane)
                    assert quit_button.property("text") == "Quit"
                    assert quit_button.property("holdThreshold") == 3000
                    assert quit_button.property("deferForHold") is True
                    actions = named("layoutAdminActions", pane)
                    assert actions.property("columns") == 2
                    body = named("managePyTrainBody", pane)
                    scroll = named("managePyTrainScroll", pane)
                    local_scope = named("managePyTrainScopeLocal", pane)
                    all_scope = named("managePyTrainScopeAll", pane)
                    hold_hint = named("managePyTrainHoldHint", pane)
                    database_status = named("managePyTrainDatabaseStatus", pane)
                    database_card = named("managePyTrainDatabaseStatusCard", pane)
                    assert database_status.property("text") == controller.admin.databaseStatus
                    assert local_scope.property("selected") and not all_scope.property("selected")
                    assert not any(item.objectName() == "layoutAllNodes" for item in descendants(pane))
                    assert named("managePyTrainServerVersion", pane).property("text") == controller.admin.serverVersion
                    captions = {item.property("text") for item in descendants(pane) if item.isVisible()}
                    assert {
                        "Reload Accessories",
                        "Refresh Images",
                        "Logging",
                        "Debugging",
                        "Maintenance Scope",
                    } <= captions
                    sync_state = store.get_state(CommandScope.SYNC, 99)
                    for start_command in (Sync.SYNCHRONIZING, Sync.RESYNC):
                        before = len(sent)
                        sync_state.update(CommandReq.build(start_command))
                        for _ in range(50):
                            pump_events(10)
                            if database_card.property("flashing") and not reload_button.isEnabled():
                                break
                        assert database_status.property("text") == "Reloading…"
                        assert database_card.property("flashing") and not reload_button.isEnabled()
                        color = database_card.property("color")
                        pump_events(120)
                        assert database_card.property("color") != color, "Reloading must visibly flash during sync"
                        controller.admin.run("RESYNC", False)
                        assert len(sent) == before, "A second reload must be blocked throughout sync"
                        sync_state.update(CommandReq.build(Sync.SYNCHRONIZED))
                        for _ in range(50):
                            pump_events(10)
                            if not database_card.property("flashing") and reload_button.isEnabled():
                                break
                        assert database_status.property("text") == "Loaded"
                        assert not database_card.property("flashing") and reload_button.isEnabled()
                        assert evaluate("String(color)", database_card) == "#16376b"
                    for pane_width, pane_height, factor in [
                        (800, 480, 1.0),
                        (480, 800, 1.0),
                        (720, 1280, 1.0),
                        (800, 480, 1.25),
                        (480, 800, 1.25),
                        (720, 1280, 1.25),
                    ]:
                        controller.admin.finished.emit("PyTrain administration request completed")
                        context.setContextProperty("layoutScaleBy", factor)
                        window.setWidth(pane_width * len(panes))
                        window.setHeight(pane_height)
                        pump_events(60)
                        flick = scroll.property("contentItem")
                        if pane_height == 1280 and factor == 1:
                            assert not evaluate("root.contentOverflows", scroll)
                            assert not flick.property("interactive"), "Tall windows must keep administration fixed"
                        elif pane_height == 480:
                            assert evaluate("root.contentOverflows", scroll)
                            assert flick.property("interactive"), "Short windows must allow scrolling to every action"
                        assert evaluate("font.pixelSize", named("layoutAdminVersion", pane)) == 24 * factor
                        assert abs(local_scope.width() - all_scope.width()) <= 1
                        assert local_scope.height() == all_scope.height() >= 60 * factor
                        assert evaluate("font.pixelSize", all_scope) == 20 * factor
                        scope_bottom = all_scope.mapToItem(body, QPointF(0, all_scope.height())).y()
                        assert hold_hint.mapToItem(body, QPointF(0, 0)).y() > scope_bottom
                        for button, expected in ((all_scope, True), (local_scope, False)):
                            y = button.mapToItem(body, QPointF(0, 0)).y()
                            flick.setProperty("contentY", max(0, min(y, body.height() - flick.height())))
                            pump_events(20)
                            click(button)
                            assert evaluate("root.allNodes", button) is expected
                            assert all_scope.property("selected") is expected
                            assert local_scope.property("selected") is (not expected)
                        admin_buttons = [
                            item for item in descendants(actions) if item.metaObject().indexOfSignal("held()") >= 0
                        ]
                        assert len(admin_buttons) == 6
                        for button in [reload_button, *admin_buttons]:
                            label = named("functionButtonLabel", button)
                            assert button.height() >= 60
                            assert evaluate("font.pixelSize", label) >= 20
                            assert label.property("truncated") is False
                            y = button.mapToItem(body, QPointF(0, 0)).y()
                            flick.setProperty("contentY", max(0, min(y, body.height() - flick.height())))
                            pump_events(20)
                            top = button.mapToItem(scroll, QPointF(0, 0))
                            bottom = button.mapToItem(scroll, QPointF(button.width(), button.height()))
                            assert top.x() >= -1 and top.y() >= -1
                            assert bottom.x() <= scroll.width() + 1
                            assert bottom.y() <= scroll.height() + 1, "Every administration action must be reachable"
                        stop = named("layoutAllStop", pane)
                        assert stop.property("contentItem").property("truncated") is False
                    controller.admin.finished.emit("")
                    context.setContextProperty("layoutScaleBy", 1.0)
                    window.setWidth(800 * len(panes))
                    window.setHeight(480)
                    pump_events(60)
            for layout_name in ["Sprucewood Lines", "North Valley Railroad", "A Very Long Railroad Layout Name"]:
                layout_name_value.return_value = layout_name
                controller.applyStateChanges(frozenset({StateChange(CommandScope.BASE, 0)}))
                wait_until(lambda: title.property("text") == layout_name)
                for pane_width in [720, 480, 440, 400, 360, 800]:
                    window.setWidth(pane_width * len(panes))
                    pump_events(30)
                    assert header.height() > 0 and title.height() > 0
                    assert title.property("text") == layout_name
            assert not qml_warnings, "\n".join(qml_warnings)
            print("LAYOUT_NATIVE_OK")
        except Exception as error:
            traceback.print_exc()
            failures.append(error)
        finally:
            app.exit(1 if failures else 0)

    QTimer.singleShot(120, checks)
    return app


panes = [tuple(PANELS)] * int(sys.argv[1])
with (
    patch.object(type(base_state), "base_name", layout_name_value),
    patch(
        "pytrain_ui.qt.tile_view_preferences.QSettings",
        lambda: QSettings(settings_directory.name + "/tile-view.ini", QSettings.Format.IniFormat),
    ),
    patch("PySide6.QtGui.QGuiApplication", side_effect=app_factory),
    patch(
        "pytrain_ui.qt.admin_controller.PyTrain.current",
        return_value=SimpleNamespace(
            is_server=False,
            server_version=None,
            admin_exit_requested=False,
            is_synchronized=lambda: True,
            echo=False,
            debug=False,
        ),
    ),
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch("pytrain.pdi.pdi_listener.PdiDispatcher.is_built", return_value=False),
    patch(
        "pytrain.gui.accessories.configured_accessory.ConfiguredAccessorySet.from_file",
        return_value=SimpleNamespace(configured_all=lambda: [configured]),
    ),
    patch.object(CommandReq, "send", capture),
    patch.object(PdiReq, "send", capture),
):
    code = run_layout(
        panes,
        width=800 * len(panes),
        height=480,
        full_screen=len(sys.argv) > 2,
        columns=3 if len(sys.argv) > 2 else None,
    )
assert not failures, failures
assert code == 0, code
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("panes,fullscreen", [(1, False), (2, False), (1, True)])
def test_layout_host_at_pi_resolution_preserves_controls_and_pane_independence(panes, fullscreen):
    result = subprocess.run(
        [sys.executable, "-c", LAYOUT_CHILD, str(panes), *(["fullscreen"] if fullscreen else [])],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=35,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "LAYOUT_NATIVE_OK" in result.stdout
