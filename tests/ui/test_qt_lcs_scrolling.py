"""Exercise pointer scrolling and persistent overflow cues in Deck LCS editors."""

import os
import subprocess
import sys

import pytest

from tests.ui.test_qt_deck import DECK_CHILD


# Run real QML and both Deck panes in the existing hardware-isolated window.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
LCS_SCROLL_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from PySide6.QtCore import QMetaObject, QPoint
from PySide6.QtQml import QQmlEngine, QQmlExpression
from pytrain.pdi.pdi_req import PdiReq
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
    point = item.mapToScene(item.boundingRect().center()).toPoint()
    QTest.touchEvent(window, device).press(0, point, window).commit()
    QTest.touchEvent(window, device).release(0, point, window).commit()
    QTest.qWait(60)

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
                for use_touch, start_on_button in ((False, False), (False, True), (True, False), (True, True)):
                    top(flick)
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
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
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
