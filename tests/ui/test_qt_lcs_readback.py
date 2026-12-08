"""Verify Qt LCS configuration readback without hardware or wall-clock delays."""

import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from pytrain.comm.command_listener import Channel
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.gui.controller.lcs_device_registry import ASC2
from pytrain.gui.controller.lcs_id_map import LcsOccupant
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Asc2Action, PdiCommand
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq


@pytest.fixture
def lcs_readback(monkeypatch):
    module = pytest.importorskip("pytrain_ui.qt.lcs_controller")
    # The Qt extra is optional, and the imported class name is part of its API.
    # noinspection PyPackageRequirements,SpellCheckingInspection
    from PySide6.QtCore import QCoreApplication, QTimer as Timer

    app = QCoreApplication.instance() or QCoreApplication([])
    channel = Channel()
    monkeypatch.setattr(ComponentStateStore, "get_state", Mock(return_value=None))
    dispatcher = Mock(spec=PdiDispatcher)
    dispatcher.subscribe.side_effect = lambda subscriber, *_args, **_kwargs: channel.subscribe(subscriber)
    dispatcher.unsubscribe.side_effect = lambda subscriber, *_args, **_kwargs: channel.unsubscribe(subscriber)
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: True)
    monkeypatch.setattr(PdiDispatcher, "get", lambda: dispatcher)
    monkeypatch.setattr(CommandReq, "send", Mock())
    send = Mock()
    monkeypatch.setattr(PdiReq, "send", send)
    single_shot = Mock()
    monkeypatch.setattr(Timer, "singleShot", single_shot)

    controller = module.LcsConfigController()
    controller.selectDevice("asc2")
    controller.selectMode("sw_momentary")
    controller.setBaseId(20)
    yield controller, app, channel, dispatcher, send, single_shot
    controller.clearConfigureStatus()


def asc2_config_reply(address: int) -> Asc2Req:
    packet = Asc2Req(address, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=2)
    return Asc2Req(packet.as_bytes)


def test_polling_status_puts_sent_and_waiting_sentences_on_separate_lines(lcs_readback) -> None:
    controller, _, _, _, _, _ = lcs_readback
    assert controller.configure() == ""
    assert controller.configureState == "polling"
    assert controller.configureStatus.splitlines() == [
        "Configuration request sent.",
        "Polling the ASC2 to verify its configuration matches what was sent...",
    ]


def test_first_config_reply_is_verified_without_an_existing_switch_state(lcs_readback) -> None:
    controller, app, channel, dispatcher, send, single_shot = lcs_readback
    reply = asc2_config_reply(20)

    def respond_to_first_request(**_kwargs) -> None:
        channel.publish(reply)
        send.side_effect = None

    send.side_effect = respond_to_first_request
    assert controller.configure() == ""
    app.processEvents()
    assert controller.configureState == "success"

    subscriber = dispatcher.subscribe.call_args.args[0]
    dispatcher.subscribe.assert_called_once_with(subscriber, PdiCommand.ASC2_RX, action=Asc2Action.CONFIG)
    dispatcher.unsubscribe.assert_called_once_with(subscriber, PdiCommand.ASC2_RX, command=Asc2Action.CONFIG)
    single_shot.call_args.args[1]()
    assert controller.configureState == "success"


def test_reply_from_another_address_does_not_confirm_configuration(lcs_readback) -> None:
    controller, app, channel, dispatcher, _, single_shot = lcs_readback
    assert controller.configure() == ""
    channel.publish(asc2_config_reply(21))
    app.processEvents()
    assert controller.configureState == "polling"

    single_shot.call_args.args[1]()
    assert controller.configureState == "error"
    assert "no configuration reported" in controller.configureStatus
    dispatcher.unsubscribe.assert_called_once()


def test_queued_reply_from_previous_attempt_does_not_confirm_retry(lcs_readback) -> None:
    controller, app, channel, dispatcher, _, _ = lcs_readback
    assert controller.configure() == ""
    channel.publish(asc2_config_reply(20))

    assert controller.configure() == ""
    app.processEvents()
    assert controller.configureState == "polling"
    dispatcher.unsubscribe.assert_called_once()

    channel.publish(asc2_config_reply(20))
    app.processEvents()
    assert controller.configureState == "success"
    assert dispatcher.unsubscribe.call_count == 2


def test_reply_in_other_switch_mode_reports_mode_mismatch(lcs_readback) -> None:
    controller, app, channel, dispatcher, _, _ = lcs_readback
    controller.selectMode("sw_latching")
    assert controller.configure() == ""

    channel.publish(asc2_config_reply(20))
    app.processEvents()
    assert controller.configureState == "error"
    assert "not set as sent: Mode" in controller.configureStatus
    dispatcher.unsubscribe.assert_called_once()


# Embedded Qt identifiers retain their API spelling.
# noinspection SpellCheckingInspection
LIVE_ADDRESS_CHILD = r"""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from PySide6.QtCore import QMetaObject, QObject, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain.gui.controller.lcs_device_registry import ASC2, BPC2
from pytrain.gui.controller.lcs_id_map import LcsOccupant
from pytrain_ui.qt import lcs_controller as module
from pytrain_ui.qt.row_height_preferences import RowHeightPreferences

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
devices = (
    LcsOccupant(1, BPC2, BPC2.mode_for_pdi_mode(2), 8, scope=CommandScope.ACC),
    LcsOccupant(20, ASC2, ASC2.mode_for_pdi_mode(0), 8, scope=CommandScope.ACC),
)

def occupants(address, scope):
    return [item for item in devices if item.base_id <= address <= item.last_id and item.effective_scope == scope]

def overlaps(address, count, scope):
    return [item for item in devices
            if item.base_id <= address + count - 1 and address <= item.last_id and item.effective_scope == scope]

with (
    TemporaryDirectory(prefix="pycab-lcs-rows-") as settings_directory,
    patch.object(module, "occupants", return_value=devices),
    patch.object(module, "occupants_of", occupants),
    patch.object(module, "overlaps", overlaps),
    patch.object(ComponentStateStore, "get_state", Mock(return_value=None)),
    patch.object(module.PdiDispatcher, "is_built", return_value=False),
    patch("pytrain.protocol.command_req.CommandReq.send") as command_send,
    patch("pytrain.pdi.pdi_req.PdiReq.send") as pdi_send,
):
    controller = module.LcsConfigController()
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("lcsController", controller)
    preferences = RowHeightPreferences(QSettings(str(Path(settings_directory) / "rows.ini"), QSettings.IniFormat))
    engine.rootContext().setContextProperty("rowHeightPreferences", preferences)
    component = QQmlComponent(engine)
    component.setData(b'''
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    width: 720
    height: 1280
    visible: true
    LcsConfig { controller: lcsController }
}
''', QUrl.fromLocalFile(str(Path(sys.argv[1]) / "LiveLcsAddress.qml")))
    window = component.create()
    assert window is not None, component.errorString()
    panel = window.findChild(QObject, "lcsDeviceManager")
    assert panel is not None
    assert QMetaObject.invokeMethod(panel, "open", Qt.DirectConnection)
    controller.selectDevice("asc2")
    controller.selectMode("acc_8")
    panel.setProperty("page", 1)
    app.processEvents()
    field = window.findChild(QQuickItem, "lcsBaseTmccId")
    assert field is not None
    field.forceActiveFocus()
    assert controller.assignments == [{"text": "BPC2 ACC 1 - 8"}]

    field.setProperty("text", "17")
    assert field.hasActiveFocus()
    assert controller.baseId == 17
    assert controller.assignments == []
    assert controller.conflicts == [{"text": "ASC2 ACC 20 - 27"}]

    field.setProperty("text", "22")
    assert field.hasActiveFocus()
    assert controller.baseId == 22
    assert controller.assignments == [{"text": "ASC2 ACC 20 - 27"}]
    assert controller.conflicts == []

    field.setProperty("text", "")
    assert controller.baseId == 22
    panel.setProperty("baseIdText", "40")
    assert controller.baseId == 40
    assert controller.assignments == [] and controller.conflicts == []

    def evaluate(source, target):
        expression = QQmlExpression(QQmlEngine.contextForObject(target), target, source)
        result = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        return result[0] if isinstance(result, tuple) else result

    def descendants(item):
        for child in item.childItems():
            yield child
            yield from descendants(child)

    def click(item):
        QTest.mouseClick(window, Qt.LeftButton, pos=item.mapToScene(item.boundingRect().center()).toPoint())
        QTest.qWait(40)

    panel.setProperty("page", 0)
    panel.setProperty("showingModules", True)
    QTest.qWait(60)
    inventory = window.findChild(QQuickItem, "lcsModuleRoster")
    picker = window.findChild(QQuickItem, "lcsModulesRowHeightPicker")
    header = window.findChild(QQuickItem, "lcsModulesHeader")
    title = window.findChild(QQuickItem, "lcsModulesTitle")
    sort_row = window.findChild(QQuickItem, "lcsModuleSortControls")
    assert inventory is not None and inventory.property("count") == 2
    assert not any(item.property("text") == "Sort:" for item in descendants(sort_row))
    for width, height in ((720, 1280), (639, 800), (480, 800)):
        window.resize(width, height)
        QTest.qWait(60)
        for size, row_height in (("Small", 76), ("Medium", 104), ("Large", 132)):
            click(picker)
            choice = next(item for item in descendants(window.contentItem())
                          if item.objectName() == "lcsModulesRowHeightOption" + size and item.isVisible())
            click(choice)
            assert preferences.preferredSize == size.lower()
            assert panel.property("showingModules"), "Changing row height must keep My LCS Modules open"
            right = picker.mapToItem(header, QPointF(picker.width(), 0)).x()
            assert abs(right - header.width()) <= 1, "Row Height must align with the right edge of the heading row"
            center = picker.mapToItem(header, picker.boundingRect().center()).y()
            assert abs(center - title.mapToItem(header, title.boundingRect().center()).y()) <= 1
            assert not title.property("truncated")
            rows = [item for item in descendants(inventory) if item.objectName() == "lcsModuleRow"]
            assert len(rows) == 2
            for row in rows:
                assert row.height() == row_height
                for label in descendants(row):
                    if label.metaObject().indexOfProperty("text") < 0:
                        continue
                    bottom = label.mapToItem(row, QPointF(label.width(), label.height()))
                    assert bottom.x() <= row.width() + 1 and bottom.y() <= row.height() + 1
                    assert label.property("contentHeight") <= label.height() + 1
            buttons = [item for item in sort_row.childItems()
                       if item.isVisible() and item.metaObject().indexOfSignal("clicked()") >= 0]
            assert len(buttons) == 3
            assert max(button.width() for button in buttons) - min(button.width() for button in buttons) <= 1
    assert not command_send.called and not pdi_send.called, "Display settings must not send hardware commands"
    preferences.setPreferredSize("small")
    panel.setProperty("showingModules", False)

    for device, address in (("bpc2", 1), ("asc2", 20)):
        controller.selectConfiguredModule(device, address, "ACC")
        panel.setProperty("page", 1)
        for width, height in ((720, 1280), (639, 800)):
            window.resize(width, height)
            QTest.qWait(60)
            content = panel.property("contentItem")
            heading = window.findChild(QQuickItem, "lcsCurrentConfigurationHeading")
            assert evaluate("font.pixelSize", heading) == 18
            assert evaluate("font.pixelSize", window.findChild(QQuickItem, "lcsInlineOptionsHeading")) == 20
            assigned = window.findChild(QQuickItem, "lcsAssignedHeading")
            assert evaluate("font.pixelSize", assigned) == 18
            for item in descendants(content):
                if item.isVisible() and item.objectName() in ("lcsCurrentConfigurationLine", "lcsAssignedLine"):
                    assert evaluate("font.pixelSize", item) == 16
                    assert not item.property("truncated")
            details = window.findChild(QQuickItem, "lcsDeviceDetailsScroll")
            if height == 1280:
                assert details.property("contentHeight") <= details.height() + 1, (
                    "The larger configuration text must fit on the portrait Pi screen", device)

    for device in ("amc2", "asc2", "bpc2"):
        controller.selectDevice(device)
        panel.setProperty("page", 3)
        # Seed hardware feedback without sending a configuration to a real module.
        # noinspection PyProtectedMember
        controller._set_configure_status("success", "Success - the module reported the requested configuration.")
        for width, height, body_size, button_height in ((720, 1280, 24, 72), (639, 800, 20, 72)):
            window.resize(width, height)
            QTest.qWait(60)
            content = panel.property("contentItem")
            footer = window.findChild(QQuickItem, "lcsConfigurationFooter")
            assert footer is not None
            footer_top = footer.mapToItem(content, QPointF(0, 0)).y()
            footer_bottom = footer.mapToItem(content, QPointF(0, footer.height())).y()
            assert footer_bottom <= content.height() + 1, "Configuration actions must stay inside the panel"
            steps = [item for item in descendants(content) if item.objectName() == "lcsManualStep"]
            assert len(steps) == len(controller.review) and steps
            for step in steps:
                assert evaluate("font.pixelSize", step) == body_size
                assert not step.property("truncated")
                bottom = step.mapToItem(content, QPointF(0, step.height())).y()
                assert bottom < footer_top, "Every manual step must remain above the actions"
            status = window.findChild(QQuickItem, "lcsConfigureStatus")
            assert evaluate("font.pixelSize", status) >= 18
            assert status.mapToItem(content, QPointF(0, status.height())).y() < footer_top
            buttons = [child for child in footer.childItems()
                       if child.isVisible() and child.metaObject().indexOfSignal("clicked()") >= 0]
            assert len(buttons) == 3
            assert all(button.height() >= button_height for button in buttons)
    assert QMetaObject.invokeMethod(panel, "close", Qt.DirectConnection)
    controller.clearConfigureStatus()
    window.close()
"""


@pytest.mark.qt_gui
def test_lcs_assignments_and_overlaps_refresh_while_editing_the_address() -> None:
    pytest.importorskip("PySide6")
    qml_directory = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = subprocess.run(
        [sys.executable, "-c", LIVE_ADDRESS_CHILD, str(qml_directory)],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("mode_number", "expected_key", "scope_label"),
    [(0, "acc_8", "ACC"), (1, "acc_1", "ACC"), (2, "sw_momentary", "SW")],
)
def test_select_configured_asc2_preserves_reported_mode(
    lcs_readback, monkeypatch, mode_number, expected_key, scope_label
):
    module = pytest.importorskip("pytrain_ui.qt.lcs_controller")
    controller, _, _, _, _, _ = lcs_readback
    mode = ASC2.mode_for_pdi_mode(mode_number)
    occupant = LcsOccupant(20, ASC2, mode, mode.ports, scope=mode.scope)
    monkeypatch.setitem(vars(module), "occupants_of", lambda address, **_: [occupant] if address == 20 else [])
    controller.selectConfiguredModule("asc2", 20, scope_label)
    assert controller.baseId == 20
    assert controller.deviceKey == "asc2"
    assert controller.modeKey == expected_key


@pytest.fixture
def queued_lcs_readback(lcs_readback):
    module = pytest.importorskip("pytrain_ui.qt.lcs_controller")
    _, app, _, _, send, single_shot = lcs_readback
    sender = Mock()
    controller = module.LcsConfigController(command_sender=sender)
    controller.selectDevice("asc2")
    controller.selectMode("sw_momentary")
    controller.setBaseId(20)
    yield controller, app, send, single_shot, sender
    controller.close()


def test_queued_configuration_starts_its_response_budget_after_transport_finishes(queued_lcs_readback):
    controller, app, send, single_shot, sender = queued_lcs_readback
    assert controller.configure() == ""
    send.assert_not_called()
    single_shot.assert_not_called()
    sender.submit.call_args.args[0].send()
    assert send.called
    single_shot.assert_not_called(), "Worker completion must return to Qt before starting a timer"
    app.processEvents()
    single_shot.assert_called_once()
    assert controller.configureState == "polling"


def test_queued_configuration_reports_delivery_failure_on_qt(queued_lcs_readback, monkeypatch):
    controller, app, _, single_shot, sender = queued_lcs_readback
    assert controller.configure() == ""
    monkeypatch.setattr(CommandReq, "send", Mock(side_effect=OSError("transport unavailable")))
    sender.submit.call_args.args[0].send()
    app.processEvents()
    assert controller.configureState == "error"
    assert "transport unavailable" in controller.configureStatus
    single_shot.assert_not_called()


def test_closing_configuration_ignores_late_delivery_and_closes_without_waiting(queued_lcs_readback):
    controller, app, _, single_shot, sender = queued_lcs_readback
    assert controller.configure() == ""
    delivery = sender.submit.call_args.args[0]
    controller.close()
    sender.close.assert_called_once_with()
    delivery.send()
    app.processEvents()
    assert controller.configureState == ""
    single_shot.assert_not_called()
