"""Characterize slider gestures before sharing their interaction foundation."""

import importlib.util
import os

import pytest

from tests.ui.native_deck_support import run_native_program


# The isolated native scenario retains exact Qt and existing QML API names.
# noinspection SpellCheckingInspection
SLIDER_LIFECYCLE_CHILD = r'''
import json
import os
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])

class Backend(QObject):
    stopped = Signal()

    def __init__(self):
        super().__init__()
        self.deliveries = []

    @Slot(str, int, str, int)
    def tmccCommand(self, key, address, command, data):
        self.deliveries.append((key, address, command, data))

    @Slot(str, str, int)
    def sendAnalogOperation(self, key, operation, data):
        self.deliveries.append((key, operation, data))

    @Slot(str)
    def releaseConfiguredHolds(self, _key):
        pass

    @Slot(str, str, str, result=bool)
    def activateConfiguredOperation(self, _key, _operation, _action):
        return True

backend = Backend()
engine = QQmlEngine()
engine.rootContext().setContextProperty("backend", backend)
engine.rootContext().setContextProperty("emergencyStopController", backend)
profile = os.environ["SLIDER_PROFILE"]
width, height = {"pi": (720, 1280), "deck": (639, 800), "pycab": (800, 1280)}[profile]
source = r"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: window
    visible: true; color: "#102858"
    property string mode: "absolute"
    property var commits: []
    property var moves: []
    property int starts: 0
    property int finishes: 0
    property bool deckProfile: false
    property string lifecycle: ""
    function configureAnalog(key, direction) {
        operating.accessory = {key: key, kind: "OPERATING", operations: [{
            key: "boom", label: "Boom", enabled: true,
            analogInput: {minimum: -5, maximum: 5, neutral: 0,
                springReturn: true, orientation: direction, repeat: 100}
        }]}
    }
    FunctionButton {
        objectName: "pointerLifecycle"
        visible: window.mode === "lifecycle"
        x: 30; y: 30; width: 200; height: 90
        onClicked: window.lifecycle += "down;"
        onReleased: window.lifecycle += "up;"
    }
    VerticalThrottle {
        id: absolute; objectName: "absolute"
        visible: window.mode === "absolute"
        x: 40; y: 30; width: 160; height: Math.min(520, window.height - 60)
        value: 40; currentSpeed: 35
        onValueCommitted: v => window.commits.push(v)
        onValueMoved: v => window.moves.push(v)
        onGestureStarted: window.starts++
        onGestureFinished: window.finishes++
    }
    VerticalCabControl {
        id: variable; objectName: "variable"
        visible: window.mode === "variable"
        x: 40; y: 30; width: 100; height: Math.min(420, window.height - 60)
        value: 2
        onValueCommitted: v => window.commits.push(v)
        onValueMoved: v => window.moves.push(v)
        onReleased: window.finishes++
    }
    AccessoryThrottle {
        id: accessory; objectName: "accessory"
        visible: window.mode === "accessory"
        x: 40; y: 30; width: 220; height: Math.min(620, window.height - 60)
        deckLayout: window.deckProfile
        controller: backend
        accessory: ({key: "acc:12", tmccId: 12})
    }
    AccessoryOperatingView {
        id: operating; objectName: "operating"
        visible: window.mode === "operating"
        anchors.fill: parent
        controlsOnly: true
        deckLayout: window.deckProfile
        controller: backend
        infoController: null
        accessory: ({key: "configured:first", kind: "OPERATING", operations: [{
            key: "boom", label: "Boom", enabled: true,
            analogInput: {minimum: -5, maximum: 5, neutral: 0,
                springReturn: true, orientation: "horizontal", repeat: 100}
        }]})
    }
}
"""
component = QQmlComponent(engine)
component.setData(source.encode(), QUrl.fromLocalFile(str(Path("src/pytrain_ui/qt/qml/SliderLifecycle.qml").resolve())))
assert component.status() == QQmlComponent.Ready, [error.toString() for error in component.errors()]
window = component.create()
assert isinstance(window, QQuickWindow)
window.setWidth(width)
window.setHeight(height)
window.setProperty("deckProfile", profile == "deck")
QTest.qWait(80)
device = QTest.createTouchDevice()
artifacts = Path(os.environ["SLIDER_ARTIFACTS"]) if os.environ.get("SLIDER_ARTIFACTS") else None
if artifacts:
    artifacts.mkdir(parents=True, exist_ok=True)
geometry = {}

def value(expression):
    query = QQmlExpression(QQmlEngine.contextForObject(window), window, expression)
    result = query.evaluate()
    assert not query.hasError(), query.error().toString()
    return result[0] if isinstance(result, tuple) else result

def named(name, parent=None):
    pending = [parent if parent is not None else window.contentItem()]
    while pending:
        item = pending.pop()
        if item.objectName() == name:
            return item
        pending.extend(item.childItems())
    raise AssertionError(name)

def activate(mode):
    window.setProperty("mode", mode)
    QTest.qWait(40)
    backend.deliveries.clear()
    value("window.commits=[];window.moves=[];window.starts=0;window.finishes=0")

def thumb_point(slider, thumb_name):
    thumb = named(thumb_name, slider)
    return thumb, thumb.mapToScene(thumb.boundingRect().center()).toPoint()

def pointer(action, point, touch):
    if touch:
        sequence = QTest.touchEvent(window, device)
        getattr(sequence, action)(0, point, window).commit()
    elif action == "move":
        QTest.mouseMove(window, point)
    else:
        getattr(QTest, "mouse" + action.title())(window, Qt.LeftButton, pos=point)
    app.processEvents()
    QTest.qWait(20)

def snapshot(label, control, thumb):
    geometry[label] = {
        "control": [control.x(), control.y(), control.width(), control.height()],
        "thumb": [thumb.x(), thumb.y(), thumb.width(), thumb.height()],
    }
    if artifacts:
        window.grabWindow().save(str(artifacts / (profile + "-" + label + ".png")))

# Immediate activation must keep the semantic press until the actual pointer release.
activate("lifecycle")
button = named("pointerLifecycle")
position = button.mapToScene(button.boundingRect().center()).toPoint()
for touch in (False, True):
    window.setProperty("lifecycle", "")
    pointer("press", position, touch)
    assert window.property("lifecycle") == "down;", "The pressed binding must not finish a live pointer gesture"
    assert button.property("commandPressed")
    pointer("release", position, touch)
    assert window.property("lifecycle") == "down;up;"
    assert not button.property("commandPressed")

# Absolute speed increases upward and waits for matching feedback or a 900 ms timeout.
activate("absolute")
absolute = named("absolute")
thumb, point = thumb_point(absolute, "throttleThumb")
snapshot("absolute-idle", absolute, thumb)
for touch in (False, True):
    absolute.setProperty("value", 40)
    point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
    end = point - QPoint(0, 100)
    before = value("window.commits.length")
    pointer("press", point, touch)
    pointer("move", end, touch)
    assert absolute.property("pendingValue") > 40
    assert value("window.commits.length") == before
    snapshot("absolute-pressed", absolute, thumb)
    pointer("release", end, touch)
    pending = absolute.property("pendingValue")
    assert absolute.property("awaitingConfirmation")
    assert value("window.commits.length") == before + 1
    absolute.setProperty("value", 15)
    assert value("absolute.displayValue()") == pending
    absolute.setProperty("value", pending)
    assert not absolute.property("awaitingConfirmation")
value("absolute.commit(150)")
absolute.setProperty("value", 20)
QTest.qWait(950)
assert not absolute.property("awaitingConfirmation")
assert absolute.property("pendingValue") == 20
assert value("absolute.displayValue()") == 20
point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
end = point - QPoint(0, 80)
before = value("window.commits.length")
pointer("press", point, False)
pointer("move", end, False)
backend.stopped.emit()
absolute.setProperty("value", 10)
assert value("absolute.displayValue()") == 20, "A canceled held pointer retains the previous display until release"
pointer("release", end, False)
assert value("absolute.displayValue()") == 10
assert value("window.commits.length") == before

# The variable cab control runs in the opposite visual direction and confirms on release.
activate("variable")
variable = named("variable")
thumb, point = thumb_point(variable, "variableControlThumb")
snapshot("variable-idle", variable, thumb)
for touch in (False, True):
    variable.setProperty("value", 2)
    point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
    end = point + QPoint(0, 120)
    before = value("window.commits.length")
    pointer("press", point, touch)
    pointer("move", end, touch)
    assert variable.property("pendingValue") > 2
    assert value("window.commits.length") == before
    snapshot("variable-pressed", variable, thumb)
    pointer("release", end, touch)
    pending = variable.property("pendingValue")
    assert variable.property("awaitingConfirmation")
    variable.setProperty("value", 1)
    assert value("variable.displayValue()") == pending
    variable.setProperty("value", pending)
    assert not variable.property("awaitingConfirmation")
    assert value("window.commits.length") == before + 1

# Both custom sliders return to neutral immediately, including cancellation and late feedback.
for mode, thumb_name, positive_direction in (
    ("absolute", "throttleThumb", -1), ("variable", "variableControlThumb", 1)
):
    activate(mode)
    control = named(mode)
    control.setProperty("minimumValue", -5)
    control.setProperty("maximumValue", 5)
    control.setProperty("springReturn", True)
    control.setProperty("value", 0)
    thumb = named(thumb_name, control)
    neutral_y = thumb.y()
    for touch in (False, True):
        for sign in (-1, 1):
            point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
            end = point + QPoint(0, sign * positive_direction * 100)
            pointer("press", point, touch)
            pointer("move", end, touch)
            assert control.property("pendingValue") * sign > 0
            pointer("release", end, touch)
            assert control.property("pendingValue") == 0
            assert abs(thumb.y() - neutral_y) < 1
            control.setProperty("value", sign * 4)
            assert abs(thumb.y() - neutral_y) < 1
        point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
        end = point + QPoint(0, positive_direction * 100)
        pointer("press", point, touch)
        pointer("move", end, touch)
        backend.stopped.emit()
        assert control.property("interactionCanceled")
        assert abs(thumb.y() - neutral_y) < 1
        before = len(json.loads(value("JSON.stringify(window.moves)")))
        pointer("move", end + QPoint(0, positive_direction * 20), touch)
        assert value("window.moves.length") == before
        pointer("release", end, touch)

# Accessory holds capture their target, deduplicate polls, and repeat only on their timer.
activate("accessory")
accessory = named("accessory")
slider = named("tmccAccessoryThrottleSlider", accessory)
thumb, point = thumb_point(slider, "throttleThumb")
snapshot("accessory-idle", accessory, thumb)
value("accessory.controllerMove(3)")
assert backend.deliveries == [("acc:12", 12, "RELATIVE_SPEED", 3)]
for _ in range(8):
    value("accessory.controllerMove(3)")
assert len(backend.deliveries) == 1
QTest.qWait(230)
assert len(backend.deliveries) == 2
value("accessory.controllerMove(-2)")
assert backend.deliveries[-1] == ("acc:12", 12, "RELATIVE_SPEED", -2)
value("accessory.controllerMove(0)")
assert accessory.property("step") == 0 and accessory.property("heldAddress") == 0
assert backend.deliveries[-1][-1] == -2, "Release must not send a neutral relative command"
for touch, delta in ((False, 1), (True, -1)):
    value("accessory.accessory=({key:'acc:12',tmccId:12})")
    key = named("accessoryRelativePlusButton" if delta > 0 else "accessoryRelativeMinusButton", accessory)
    point = key.mapToScene(key.boundingRect().center()).toPoint()
    center = thumb.y()
    for taps in (0, 1, 2):
        # A canceled gesture clears the previous streak before this independent sequence.
        key.cancelInteraction()
        for _ in range(taps):
            pointer("press", point, touch)
            pointer("release", point, touch)
        backend.deliveries.clear()
        pointer("press", point, touch)
        QTest.qWait(220)
        shifted = point + QPoint(18, 0)
        pointer("move", shifted, touch)
        QTest.qWait(1400)
        expected = delta * (taps + 1)
        assert accessory.property("step") == expected, (
            touch, delta, taps, accessory.property("step"), key.property("pressed"), backend.deliveries)
        assert abs(thumb.y() - center) > 5, "Step keys must move the visible slider away from center"
        assert len(backend.deliveries) >= 7 and backend.deliveries[-1][-1] == expected
        assert all(delivery[-1] != 0 for delivery in backend.deliveries), "A held key must not send neutral"
        count = len(backend.deliveries)
        pointer("release", shifted, touch)
        assert accessory.property("step") == 0 and abs(thumb.y() - center) < 1
        QTest.qWait(230)
        assert len(backend.deliveries) == count, "Release must stop repeats without adding a packet"

for touch in (False, True):
    value("accessory.accessory=({key:'acc:12',tmccId:12})")
    backend.deliveries.clear()
    point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
    end = point - QPoint(0, 90)
    pointer("press", point, touch)
    pointer("move", end, touch)
    assert accessory.property("step") > 0
    snapshot("accessory-pressed", accessory, thumb)
    before = len(backend.deliveries)
    value("accessory.controllerMove(-5)")
    assert len(backend.deliveries) == before, "A joystick must not replace the finger's hold"
    before = len(backend.deliveries)
    value("accessory.accessory=({key:'acc:29',tmccId:29})")
    assert len(backend.deliveries) == before, "Retiring a relative throttle must stop repeats without a neutral packet"
    pointer("move", end - QPoint(0, 20), touch)
    pointer("release", end, touch)
    assert not any(delivery[0] == "acc:29" for delivery in backend.deliveries)
    assert slider.property("pendingValue") == 0

# Operating controls keep native horizontal/vertical ranges, repeat ownership, and spring return.
activate("operating")
for orientation in ("horizontal", "vertical"):
    value("window.configureAnalog('configured:first','" + orientation + "')")
    QTest.qWait(40)
    slider = named("accessoryAnalogSlider-boom")
    assert slider.property("from") == -5 and slider.property("to") == 5
    assert slider.property("orientation") == (Qt.Horizontal if orientation == "horizontal" else Qt.Vertical)
    thumb = slider.property("handle")
    snapshot("analog-" + orientation + "-idle", slider, thumb)
    value("operating.controllerMoveAnalog(0)")
    backend.deliveries.clear()
    value("operating.controllerMoveAnalog(3)")
    assert backend.deliveries == [("configured:first", "boom", 3)]
    for _ in range(8):
        value("operating.controllerMoveAnalog(3)")
    assert len(backend.deliveries) == 1
    QTest.qWait(130)
    assert len(backend.deliveries) == 2
    value("operating.controllerMoveAnalog(-2)")
    assert backend.deliveries[-1] == ("configured:first", "boom", -2)
    value("operating.controllerMoveAnalog(0)")
    assert slider.property("value") == 0
    assert backend.deliveries[-1][-1] == -2, "Controller release must not add a neutral command"
    value("operating.controllerMoveAnalog(3)")
    backend.stopped.emit()
    assert slider.property("value") == 0
    before = len(backend.deliveries)
    value("operating.controllerMoveAnalog(0)")
    value("operating.controllerMoveAnalog(3)")
    assert len(backend.deliveries) == before + 1, "Recenter and a new joystick gesture must rearm without touching"
    assert backend.deliveries[-1] == ("configured:first", "boom", 3)
    value("operating.controllerMoveAnalog(0)")
    if orientation == "horizontal":
        backend.stopped.emit()
        arrow = named("accessoryAnalogStep1-configured:first/boom")
        position = arrow.mapToScene(arrow.boundingRect().center()).toPoint()
        before = len(backend.deliveries)
        pointer("press", position, False)
        assert len(backend.deliveries) == before + 1, "A fresh arrow press must rearm after stop"
        assert backend.deliveries[-1] == ("configured:first", "boom", 1)
        pointer("release", position, False)
        assert slider.property("value") == 0
        before = len(backend.deliveries)
        pointer("press", position, False)
        QTest.qWait(250)
        pointer("move", position + QPoint(15, 0), False)
        QTest.qWait(1100)
        assert slider.property("value") == 2, "A tap followed by a hold must repeat the second fluid-loader rate"
        assert backend.deliveries[-1][-1] == 2
        count = len(backend.deliveries)
        pointer("release", position + QPoint(15, 0), False)
        assert len(backend.deliveries) == count, "Fluid-loader release must not send a neutral command"
        assert len(backend.deliveries) >= before + 10, "Held arrows must continue repeating until released"
        assert slider.property("value") == 0
    for touch in (False, True):
        backend.deliveries.clear()
        point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
        delta = QPoint(70, 0) if orientation == "horizontal" else QPoint(0, -70)
        end = point + delta
        pointer("press", point, touch)
        pointer("move", end, touch)
        assert slider.property("value") > 0
        snapshot("analog-" + orientation + "-pressed", slider, thumb)
        assert backend.deliveries[-1][-1] > 0
        pointer("release", end, touch)
        assert slider.property("value") == 0
        assert backend.deliveries[-1][-1] > 0, "Dragging release must return visually without an added neutral"
        point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
        end = point + delta
        pointer("press", point, touch)
        pointer("move", end, touch)
        before = len(backend.deliveries)
        value("window.configureAnalog('configured:replacement','" + orientation + "')")
        pointer("move", end + delta / 4, touch)
        pointer("release", end, touch)
        assert len(backend.deliveries) == before, "An existing finger hold must not command a replacement target"
        assert slider.property("value") == 0
        value("window.configureAnalog('configured:first','" + orientation + "')")
        point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
        end = point + delta
        pointer("press", point, touch)
        pointer("move", end, touch)
        backend.stopped.emit()
        before = len(backend.deliveries)
        assert slider.property("value") == 0
        pointer("move", end + delta / 4, touch)
        pointer("release", end, touch)
        assert len(backend.deliveries) == before, "Canceled analog movement must not restart before a new gesture"

if artifacts:
    (artifacts / (profile + "-geometry.json")).write_text(json.dumps(geometry, sort_keys=True, indent=2))
window.close()
print("SLIDER_LIFECYCLE_OK", profile)
'''


@pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="Install the qt-gui extra to test slider gestures"
)
@pytest.mark.parametrize("profile", ["pi", "deck", "pycab"])
@pytest.mark.qt_gui
def test_slider_gestures_preserve_ranges_confirmation_targets_and_repeat_ownership(profile: str) -> None:
    environment = {"SLIDER_PROFILE": profile}
    if artifacts := os.environ.get("SLIDER_ARTIFACTS"):
        environment["SLIDER_ARTIFACTS"] = artifacts
    result = run_native_program(SLIDER_LIFECYCLE_CHILD, environment=environment, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SLIDER_LIFECYCLE_OK " + profile in result.stdout
