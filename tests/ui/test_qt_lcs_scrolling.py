"""Exercise pointer scrolling and persistent overflow cues in Deck LCS editors."""

import os
import subprocess
import sys

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP


# Run real QML and both Deck panes in the existing hardware-isolated window.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
LCS_CHOOSER_SETUP = (
    DECK_SETUP
    + r"""
from time import monotonic, sleep
from PySide6.QtCore import QMetaObject, QPoint
from PySide6.QtQml import QQmlEngine, QQmlExpression
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import Bpc2Action, PdiCommand
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.protocol.command_req import CommandReq

packet = PdiReq.from_bytes(bytes.fromhex("d1461a031a0000000202020303010100000000000000000075df"))
PdiStateStore().register_pdi_device(packet)
state = store.get_state(CommandScope.ACC, 26)
state.update(packet)
state.initialize(CommandScope.ACC, 26)
state.comp_data.road_name = "Wind Turbine #3"

def descendants(item):
    for child in item.childItems():
        yield child
        yield from descendants(child)

def evaluate(item, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(item), item, source)
    result = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    return result[0] if isinstance(result, tuple) else result

def top(flick):
    assert QMetaObject.invokeMethod(flick, "cancelFlick", Qt.DirectConnection)
    flick.setProperty("contentY", 0)
    QTest.qWait(40)

def tap(window, device, item):
    # Resize and asynchronous metadata can finish polishing this popup later.
    # Hit a stable control; a key moving during touch correctly cancels its tap.
    point = item.mapToScene(item.boundingRect().center()).toPoint()
    deadline = monotonic() + 2
    stable_since = monotonic()
    while monotonic() < deadline and monotonic() - stable_since < .08:
        QGuiApplication.processEvents()
        sleep(.002)
        current = item.mapToScene(item.boundingRect().center()).toPoint()
        if current != point:
            point = current
            stable_since = monotonic()
    assert monotonic() - stable_since >= .08, "The touched control did not settle"
    QTest.touchEvent(window, device).press(0, point, window).commit()
    # Deliver a real touch frame and let Python snapshot workers run before release.
    deadline = monotonic() + .016
    while monotonic() < deadline:
        QGuiApplication.processEvents()
        sleep(.002)
    QTest.touchEvent(window, device).release(0, point, window).commit()
    deadline = monotonic() + .06
    while monotonic() < deadline:
        QGuiApplication.processEvents()
        sleep(.002)

"""
)

# noinspection SpellCheckingInspection
LCS_SCROLL_CHILD = (
    LCS_CHOOSER_SETUP
    + r"""
def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            device = QTest.createTouchDevice()
            CommandReq.send.reset_mock()
            PdiReq.send.reset_mock()
            for target, pane, other in (("left", deck.left, deck.right), ("right", deck.right, deck.left)):
                deck.focusPane(target)
                pane.evaluate('window.changeScope("ACCESSORY", false)')
                catalog = pane.controllers["accessoryCatalogController"]
                key = next(row["key"] for row in catalog.rows
                           if row["primaryTmccId"] == 26 and row["kind"] == "AMC2")
                pane.workspace.setProperty("activeAccessoryKey", key)
                pane.workspace.setProperty("accessoryOperatingVisible", True)
                QTest.qWait(80)
                configure = visual_named(pane.workspace, "configureAccessoryDeviceInTabs")
                assert configure and configure.isVisible()
                tap(window, device, configure)
                panel = pane.evaluate("accessoryLcsConfig")
                assert panel.property("visible") and panel.property("page") == 2
                controller = pane.controllers["lcsConfigController"]
                scroll = panel.findChild(QObject, "lcsDeviceOptionsScroll")
                flick = scroll.property("contentItem")
                assert flick.property("contentHeight") > flick.height()
                hint = panel.findChild(QObject, "lcsConfigurationScrollHint")
                bar = evaluate(scroll, "ScrollBar.vertical")
                top(flick)
                assert hint.isVisible() and hint.property("text") == "More below ▼"
                QTest.qWait(800)
                assert bar.isVisible() and bar.property("contentItem").opacity() >= .7, (
                    "The scrollbar must remain visible while idle")
                assert evaluate(scroll, "ScrollBar.vertical.policy === ScrollBar.AlwaysOn")
                evaluate(panel, "controllerMove(1)")
                highlight = panel.findChild(QObject, "lcsControllerHighlight")
                selected = panel.property("controllerHighlight")
                assert highlight.isVisible() and selected is not None

                def check_highlight():
                    actual = highlight.mapToScene(QPointF(0, 0))
                    expected = selected.mapToScene(QPointF(0, 0))
                    assert abs(actual.x() - expected.x()) < .5 and abs(actual.y() - expected.y()) < .5, (
                        "The controller highlight must follow its selected field during pointer scrolling")
                    assert abs(highlight.width() - selected.width()) < .5
                    assert abs(highlight.height() - selected.height()) < .5

                for use_touch, start_on_button in ((False, False), (False, True), (True, False), (True, True)):
                    top(flick)
                    check_highlight()
                    if start_on_button:
                        buttons = [item for item in descendants(flick)
                                   if item.property("controllerChoice") and item.isVisible()
                                   and (80 < item.mapToItem(flick, item.boundingRect().center()).y()
                                        < flick.height() - 30)]
                        assert buttons
                        point = buttons[-1].mapToScene(buttons[-1].boundingRect().center()).toPoint()
                    else:
                        point = flick.mapToScene(QPointF(flick.width() - 30, flick.height() * .8)).toPoint()
                    before = controller.options
                    if use_touch:
                        QTest.touchEvent(window, device).press(0, point, window).commit()
                    else:
                        QTest.mousePress(window, Qt.LeftButton, pos=point)
                    QTest.qWait(20)
                    for distance in (25, 55, 90, 130):
                        position = point - QPoint(0, distance)
                        if use_touch:
                            QTest.touchEvent(window, device).move(0, position, window).commit()
                        else:
                            QTest.mouseMove(window, position)
                        QTest.qWait(20)
                    position = point - QPoint(0, 130)
                    if use_touch:
                        QTest.touchEvent(window, device).release(0, position, window).commit()
                    else:
                        QTest.mouseRelease(window, Qt.LeftButton, pos=position)
                    QTest.qWait(200)
                    assert flick.property("contentY") > 20, (target, use_touch, start_on_button)
                    assert controller.options == before, "Dragging across an option must not change it"
                    check_highlight()
                assert QMetaObject.invokeMethod(flick, "cancelFlick", Qt.DirectConnection)
                maximum_scroll = flick.property("contentHeight") - flick.height()
                flick.setProperty("contentY", maximum_scroll / 2)
                QTest.qWait(40)
                assert hint.property("text") == "More below ▼", "Keep one forward cue while mid-scroll"
                flick.setProperty("contentY", maximum_scroll)
                QTest.qWait(40)
                assert hint.property("text") == "▲ More above"
                top(flick)
                with patch.object(pane.cab, "setControllerTargetSpeed") as speed:
                    deck._router.clear()
                    deck._router.handle(DeckAction("throttle", target, -1.0, "changed"))
                    deck._router.tick(100.0)
                    deck._router.tick(100.25)
                    deck._router.handle(DeckAction("throttle", target, 0.0, "changed"))
                    assert flick.property("contentY") > 0, "The joystick must still scroll LCS options"
                    speed.assert_not_called()
                top(flick)
                option = next(item for item in descendants(flick)
                              if item.property("controllerChoice") and item.isVisible()
                              and not item.property("selected")
                              and 0 < item.mapToItem(flick, item.boundingRect().center()).y() < flick.height())
                before = controller.options
                tap(window, device, option)
                assert controller.options != before, "An ordinary option tap must still select it"
                # Other-pane touch input stays available while the editor is open.
                switch = visual_named(other.workspace, "scopeButton-SWITCH")
                tap(window, device, switch)
                assert other.workspace.property("activeScope") == "SWITCH" and panel.property("visible")
                for page, name in ((1, "lcsDeviceDetailsScroll"), (3, "lcsDeviceReviewScroll")):
                    panel.setProperty("page", page)
                    QTest.qWait(80)
                    other_scroll = panel.findChild(QObject, name)
                    assert other_scroll.isVisible()
                    overflow = other_scroll.property("contentHeight") > other_scroll.property("availableHeight") + .5
                    assert hint.isVisible() == overflow
                    if overflow:
                        assert evaluate(other_scroll, "ScrollBar.vertical.policy === ScrollBar.AlwaysOn")
                panel.setProperty("page", 0)
                QTest.qWait(80)
                selection = panel.findChild(QObject, "lcsDeviceSelection")
                footer = panel.findChild(QObject, "lcsConfigurationFooter")
                content = panel.property("contentItem")
                footer_top = footer.mapToItem(content, QPointF(0, 0)).y()
                footer_bottom = footer.mapToItem(content, QPointF(0, footer.height())).y()
                assert footer_bottom <= content.height() + 1, "The first-page actions must stay inside the editor"
                assert selection.mapToItem(content, QPointF(0, selection.height())).y() <= footer_top
                assert not hint.isVisible(), "All module types must fit without a scrolling hint"
                choices = [item for item in descendants(selection)
                           if item.objectName().startswith("lcsDeviceChoice-") and item.isVisible()]
                assert len(choices) == 5
                positions = [item.mapToItem(selection, QPointF(0, 0)).y() for item in choices]
                for button, position in zip(choices, positions):
                    assert button.height() >= 44, "Keep every module choice large enough for touch"
                    assert position >= 0 and position + button.height() <= selection.height() + 1, (
                        "All five module choices must stay visible above the footer")
                pane.scroll_lcs_config(100)
                pane.move_lcs_config(True)
                assert positions == [item.mapToItem(selection, QPointF(0, 0)).y() for item in choices], (
                    "Controller navigation must not pan the fixed module choices")
                for button in choices:
                    tap(window, device, button)
                    expected_key = button.property("modelData")["key"]
                    wait_until(lambda: controller.deviceKey == expected_key,
                               "Every visible module type must be selectable without scrolling")
                    for choice in choices:
                        bottom = choice.mapToItem(selection, QPointF(0, choice.height())).y()
                        assert choice.height() >= 44 and bottom <= selection.height() + 1, (
                            "Module warnings must leave all five touch targets visible")
                # Mode changes must update the shown ID; incomplete typed edits stay intact.
                controller.selectDevice("asc2")
                controller.selectMode("acc_1")
                controller.setBaseId(98)
                evaluate(panel, "showDeviceDetails()")
                field = panel.findChild(QObject, "lcsBaseTmccId")
                assert field.property("text") == "98"
                controller.selectMode("acc_8")
                QTest.qWait(40)
                assert controller.baseId == 91 and field.property("text") == "91"
                field.forceActiveFocus()
                QTest.keyClick(window, Qt.Key_A, Qt.ControlModifier)
                QTest.keyClick(window, Qt.Key_Backspace)
                assert field.property("text") == ""
                controller.refreshModules()
                QTest.qWait(80)
                assert field.property("text") == "", "Late metadata must preserve an unfinished typed ID"
                pane.evaluate("accessoryLcsConfig.close()")
                # Untouched controls discovered after opening become the initial draft.
                address = 60 if target == "left" else 70
                pane.evaluate('accessoryLcsConfig.openForModule("bpc2", ' + str(address) + ', "ACC")')
                QTest.qWait(80)
                assert not panel.property("hasUnsavedChanges")
                packet = Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=2, restore=True)
                PdiStateStore().register_pdi_device(Bpc2Req(packet.as_bytes))
                controller.refreshModules()
                wait_until(lambda: next(option for option in controller.options
                                        if option["key"] == "restore")["checked"])
                assert not panel.property("hasUnsavedChanges"), "Initial discovery must not count as a user edit"
                assert field.property("text") == str(address)
                pane.evaluate("accessoryLcsConfig.close()")
            CommandReq.send.assert_not_called()
            PdiReq.send.assert_not_called()
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_RUN
)


@pytest.mark.qt_gui
def test_deck_lcs_editor_scrolls_by_touch_mouse_and_joystick_with_visible_overflow_cues() -> None:
    result = subprocess.run(
        [sys.executable, "-c", LCS_SCROLL_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr


# Block an actual request.send boundary while the real Qt application stays live.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
LCS_DELIVERY_CHILD = (
    LCS_CHOOSER_SETUP
    + r"""
from threading import Event

started, unblock, expired, other_command, delivered = (Event() for _ in range(5))

def send(request, **_kwargs):
    if request.scope == CommandScope.ACC and not started.is_set():
        started.set()
        if not unblock.wait(3):
            expired.set()
    elif request.scope == CommandScope.ENGINE:
        other_command.set()

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane, other = deck.left, deck.right
            pane.evaluate('window.changeScope("ACCESSORY", false); accessoryLcsConfig.openForModule("amc2",26,"ACC")')
            panel = pane.evaluate("accessoryLcsConfig")
            controller = pane.controllers["lcsConfigController"]
            controller.configurationDelivered.connect(lambda *_args: delivered.set())
            panel.setProperty("page", 3)
            window.resize(1280, 600)
            QTest.qWait(100)
            footer = panel.findChild(QObject, "lcsConfigurationFooter")
            configure = next(item for item in footer.childItems()
                             if item.isVisible() and item.property("text") == "Configure")
            device = QTest.createTouchDevice()
            with patch.object(CommandReq, "send", send):
                tap(window, device, configure)
                assert not expired.is_set(), "Configure must return before its transport acknowledgment arrives"
                wait_until(started.is_set)
                assert not unblock.is_set() and controller.configureState == "polling"
                scroll = panel.findChild(QObject, "lcsDeviceReviewScroll")
                flick = scroll.property("contentItem")
                assert flick.property("contentHeight") > flick.height(), "Exercise an overflowing review page"
                top(flick)
                point = flick.mapToScene(QPointF(flick.width() / 2, flick.height() * .8)).toPoint()
                QTest.touchEvent(window, device).press(0, point, window).commit()
                for distance in (25, 55, 90):
                    QTest.touchEvent(window, device).move(0, point - QPoint(0, distance), window).commit()
                    QTest.qWait(20)
                QTest.touchEvent(window, device).release(0, point - QPoint(0, 90), window).commit()
                QTest.qWait(80)
                assert flick.property("contentY") > 20, "Review scrolling must work while the transport waits"
                other.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                QTest.qWait(60)
                bell = visual_named(other.workspace, "actionControl_bell")
                tap(window, device, bell)
                wait_until(other_command.is_set)
                assert not unblock.is_set() and not expired.is_set(), "Other-pane commands must have their own sender"
                controller.close()
                assert not unblock.is_set() and not expired.is_set(), "Closing must never wait for the transport"
                unblock.set()
                wait_until(delivered.is_set)
                assert controller.configureState == "", "A late send completion must not reopen closed feedback"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            unblock.set()
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_RUN
)


@pytest.mark.qt_gui
def test_lcs_configuration_transport_wait_keeps_scroll_other_pane_and_shutdown_responsive() -> None:
    result = subprocess.run(
        [sys.executable, "-c", LCS_DELIVERY_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr
