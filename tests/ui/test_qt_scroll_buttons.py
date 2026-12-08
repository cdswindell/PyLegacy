"""Scrolling over command buttons must not activate them or lose held releases."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


# Embedded Qt type and property names retain their public API spelling.
# noinspection SpellCheckingInspection
SCROLL_CHILD = r'''
import sys
from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(
    b"""
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    id: win
    width: 400; height: 380; visible: true
    property string calls: ""
    property int replacementCount: 0
    QtObject {
        id: backend
        function holdQuickAction(address, active) { win.calls += address + (active ? "+;" : "-;") }
        function quickAction(action, address, kind) { win.calls += action + ";" }
    }
    CabButton { objectName: "outside"; width: 120; height: 60; onClicked: win.calls += "outside;" }
    FunctionButton {
        objectName: "outsideFunction"
        x: 140; width: 120; height: 60
        onClicked: win.calls += "outsideFunction;"
    }
    Flickable {
        id: scroll
        objectName: "scroll"
        y: 70; width: parent.width; height: parent.height-y
        contentWidth: width; contentHeight: 1400
        clip: true
        CabButton { objectName: "cab"; y: 80; width: 330; height: 70; onClicked: win.calls += "cab;" }
        CabButton {
            objectName: "repeatCab"
            y: 180
            width: 330
            height: 70
            repeatWhileHeld: true
            repeatInterval: 60
            onClicked: win.calls += "repeatCab;"
        }
        FunctionButton { objectName: "function"; y: 280; width: 330; height: 70; onClicked: win.calls += "function;" }
        FunctionButton {
            objectName: "repeatFunction"
            y: 380
            width: 330
            height: 70
            repeatWhileHeld: true
            repeatInterval: 60
            onClicked: win.calls += "repeatFunction;"
        }
        FunctionButton {
            objectName: "longHold"
            text: "Hold"
            beveled: true
            y: 480
            width: 330
            height: 70
            deferForHold: true
            holdThreshold: 280
            onClicked: win.calls += "short;"
            onHeld: win.calls += "held;"
        }
        AccessoryActionButton {
            objectName: "hold"
            y: 580
            width: 330
            height: 70
            controller: backend
            tmccId: 24
            deviceKind: "ASC2"
            action: "HOLD"
        }
        CabButton {
            objectName: "release"
            y: 680
            width: 330
            height: 70
            activateOnRelease: true
            onClicked: win.calls += "release;"
        }
        CabButton {
            objectName: "double"
            y: 780
            width: 330
            height: 70
            distinguishDoubleClick: true
            onClicked: win.calls += "single;"
            onDoubleClicked: win.calls += "double;"
        }
        CabButton {
            objectName: "scrollHold"
            y: 880; width: 330; height: 70
            holdWithinBounds: true
            onClicked: win.calls += "press;"
            onReleased: win.calls += "release;"
            onPressCanceled: win.calls += "release;"
        }
        Repeater {
            model: win.replacementCount
            CabButton {
                objectName: "replaceOnClick"
                y: 980; width: 330; height: 70
                onClicked: {
                    win.calls += "replace;"
                    win.replacementCount = 0
                }
                onReleased: win.calls += "release;"
                onPressCanceled: win.calls += "release;"
            }
        }
    }
}
""",
    QUrl.fromLocalFile(sys.argv[1] + "/scroll_button_validation.qml"),
)
assert component.isReady(), [error.toString() for error in component.errors()]
window = component.create()
window.requestActivate()
QTest.qWait(80)
scroll = window.findChild(QQuickItem, "scroll")
touch = QTest.createTouchDevice()
use_touch = sys.argv[2] == "touch"


def press(point):
    if use_touch:
        QTest.touchEvent(window, touch).press(0, point, window).commit()
    else:
        QTest.mousePress(window, Qt.LeftButton, pos=point)


def move(point):
    if use_touch:
        QTest.touchEvent(window, touch).move(0, point, window).commit()
    else:
        QTest.mouseMove(window, point)


def release(point):
    if use_touch:
        QTest.touchEvent(window, touch).release(0, point, window).commit()
    else:
        QTest.mouseRelease(window, Qt.LeftButton, pos=point)


def reset(name):
    scroll.setProperty("interactive", False)
    scroll.setProperty("interactive", True)
    button = next(child for child in scroll.property("contentItem").childItems() if child.objectName() == name)
    scroll.setProperty("contentY", max(0, button.y() - 40))
    window.setProperty("calls", "")
    QTest.qWait(30)
    return button, button.mapToScene(button.boundingRect().center()).toPoint()


for name in ("cab", "repeatCab", "function", "repeatFunction", "longHold", "hold", "release", "double", "scrollHold"):
    button, point = reset(name)
    before = scroll.property("contentY")
    press(point)
    assert window.property("calls") == "", name + " fired before the scroll gesture was resolved"
    QTest.qWait(20)
    move(point - QPoint(0, 35))
    QTest.qWait(20)
    move(point - QPoint(0, 70))
    release(point - QPoint(0, 70))
    QTest.qWait(450)
    assert window.property("calls") == "", name + " fired during or after a flick"
    assert scroll.property("contentY") > before, name + " prevented scrolling"

for name in ("cab", "function", "repeatCab", "repeatFunction", "release"):
    button, point = reset(name)
    press(point)
    assert button.property("visualPressed"), name + " must show the physical press"
    release(point)
    assert not button.property("visualPressed"), name + " must release visually without a flash timer"
    QTest.qWait(30)
    assert not button.property("visualPressed")
    assert window.property("calls") == name + ";", name + " lost its short tap"

button, point = reset("release")
button.setProperty("activateOnHold", True)
button.setProperty("gestureHoldThreshold", 0.2)
button.gestureHeld.connect(lambda: window.setProperty("calls", window.property("calls") + "gesture;"))
press(point)
QTest.qWait(350)
release(point)
assert window.property("calls") == "gesture;", "A completed gesture hold must suppress its release action"
button.setProperty("activateOnHold", False)
button.setProperty("gestureHoldThreshold", -1)

button, point = reset("hold")
press(point)
release(point)
assert window.property("calls") == "24+;24-;", "A quick momentary tap must remain balanced"

for name in ("repeatCab", "repeatFunction"):
    button, point = reset(name)
    press(point)
    QTest.qWait(360)
    assert window.property("calls").count(name + ";") >= 3, name + " lost its repeat cadence"
    release(point)
    stopped = window.property("calls")
    QTest.qWait(160)
    assert window.property("calls") == stopped, name + " repeated after release"

button, point = reset("hold")
press(point)
QTest.qWait(220)
assert window.property("calls") == "24+;", "A settled hold must energize the original port"
button.setProperty("tmccId", 25)
release(point)
assert window.property("calls") == "24+;24-;", "Release must use the captured address"
button.setProperty("tmccId", 24)

button, point = reset("hold")
press(point)
QTest.qWait(220)
move(point - QPoint(0, 60))
release(point - QPoint(0, 60))
assert window.property("calls") == "24+;24-;", "Canceling an established hold must release exactly once"

button, point = reset("scrollHold")
press(point)
QTest.qWait(220)
assert window.property("calls") == "press;"
move(point - QPoint(0, 60))
release(point - QPoint(0, 60))
assert window.property("calls") == "press;release;", "A touch hold inside a scroll area must cancel on a drag"

for hide_after_commit in (False, True):
    button, point = reset("hold")
    press(point)
    if hide_after_commit:
        QTest.qWait(220)
    button.setVisible(False)
    release(point)
    QTest.qWait(220)
    assert window.property("calls") == ("24+;24-;" if hide_after_commit else ""), (
        "Hiding a control lost its release guard"
    )
    button.setVisible(True)

button, point = reset("longHold")
content = button.property("contentItem")
geometry = (button.width(), button.height(), content.x(), content.y(), content.width(), content.height(),
            button.property("topPadding"), button.property("bottomPadding"))
press(point)
QTest.qWait(100)
bar = button.findChild(QQuickItem, "functionHoldProgressBar")
assert bar is not None and bar.isVisible() and bar.width() > 0
assert bar.mapToItem(button, QPointF(0, 0)).y() == 0, "Hold progress must run across the top of the key"
assert bar.height() == 10
assert (button.width(), button.height(), content.x(), content.y(), content.width(), content.height(),
        button.property("topPadding"), button.property("bottomPadding")) == geometry, (
    "Showing hold progress must not change key or caption geometry")
QTest.qWait(240)
assert not bar.isVisible(), "The progress bar must finish when the hold action fires"
release(point)
assert window.property("calls") == "held;", "The long-hold action must fire once without a short action"

button, point = reset("double")
press(point)
release(point)
assert not button.property("visualPressed")
QTest.qWait(430)
assert window.property("calls") == "single;"
assert not button.property("visualPressed"), "A delayed tap action must not flash a released key"

button, point = reset("double")
press(point)
release(point)
QTest.qWait(30)
press(point)
release(point)
QTest.qWait(450)
assert window.property("calls") == "double;", "Completed double taps must retain their existing behavior"

# Plain header keys and action keys must have identical immediate feedback.
for name in ("outside", "outsideFunction"):
    outside = window.findChild(QQuickItem, name)
    point = outside.mapToScene(outside.boundingRect().center()).toPoint()
    window.setProperty("calls", "")
    press(point)
    assert outside.property("visualPressed"), name + " must depress on the physical press"
    assert window.property("calls") == name + ";", "Controls outside scroll areas must remain immediate"
    release(point)
    assert not outside.property("visualPressed"), name + " must spring back on release"
    outside.forceActiveFocus()
    for key in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
        window.setProperty("calls", "")
        QTest.keyPress(window, key)
        assert outside.property("visualPressed")
        assert window.property("calls") == name + ";"
        QTest.keyRelease(window, key)
        assert not outside.property("visualPressed")
    window.setProperty("calls", "")
    press(point)
    outside.setEnabled(False)
    assert not outside.property("visualPressed")
    release(point)
    assert window.property("calls") == name + ";", "Disabling a pressed key must cancel without a second action"
    outside.setEnabled(True)
for scrolling, settled_hold in ((False, False), (True, False), (True, True)):
    window.setProperty("replacementCount", 1)
    QTest.qWait(30)
    button, point = reset("replaceOnClick")
    scroll.setProperty("interactive", scrolling)
    press(point)
    if settled_hold:
        QTest.qWait(220)
    release(point)
    QTest.qWait(30)
    assert window.property("replacementCount") == 0
    assert window.property("calls") == "replace;release;", (
        "Replacing a button during activation must finish its press exactly once")
print("SCROLL_BUTTONS_OK")
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize("device", ["mouse", "touch"])
@pytest.mark.parametrize("button_type", ["CabButton", "FunctionButton"])
def test_scroll_gestures_do_not_send_commands_and_preserve_button_lifecycle(device, button_type):
    qml = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    # Run the same real gestures against the appearance wrapper and the direct
    # FunctionButton API, including double taps, release actions, and momentary keys.
    scenario = SCROLL_CHILD.replace("CabButton {", button_type + " {")
    result = subprocess.run(
        [sys.executable, "-c", scenario, str(qml), device],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "invalid context" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "SCROLL_BUTTONS_OK" in result.stdout
