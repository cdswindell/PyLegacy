"""On-screen actions acknowledge accepted pointer input across navigation and editors."""

import pytest

from tests.ui.native_deck_support import run_native_program


# The native scenario retains exact public Qt and QML identifiers.
# noinspection SpellCheckingInspection
WIDGET_COVERAGE = r'''
import json
import os
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt, QUrl, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
app.styleHints().setMousePressAndHoldInterval(120)

class Feedback(QObject):
    def __init__(self):
        super().__init__()
        self.calls = 0

    @Slot()
    def press(self):
        self.calls += 1

feedback = Feedback()
engine = QQmlEngine()
engine.rootContext().setContextProperty("hapticFeedback", feedback)
profile = os.environ["COVERAGE_PROFILE"]
width, height = {"pi": (720, 1280), "deck": (639, 800), "pycab": (800, 1280)}[profile]
component = QQmlComponent(engine)
component.setData(r"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: window
    visible: true
    property int actions: 0
    property bool backVisible: true
    CabButton {
        objectName: "add"; x: 20; y: 20; width: 140; height: 70; text: "Add…"
        onClicked: { window.actions++; visible = false }
    }
    CabButton {
        objectName: "back"; x: 180; y: 20; width: 140; height: 70; text: "Back"
        visible: window.backVisible
        onClicked: { window.actions++; window.backVisible = false }
    }
    Loader {
        id: lcsLoader; x: 340; y: 20
        sourceComponent: CabButton {
            objectName: "lcs"; width: 140; height: 70; text: "LCS…"
            onClicked: { window.actions++; lcsLoader.active = false }
        }
    }
    Loader {
        id: nativeLoader; x: 20; y: 110
        sourceComponent: Button {
            objectName: "native"; width: 140; height: 70; text: "Close"
            ButtonHaptics {}
            onClicked: { window.actions++; nativeLoader.active = false }
        }
    }
    FeedbackCheckBox {
        objectName: "checkbox"; x: 180; y: 110; width: 140; height: 70; text: "Option"
        onClicked: window.actions++
    }
    FeedbackComboBox {
        id: combo; objectName: "combo"; x: 340; y: 110; width: 200; height: 70
        model: ["Alpha", "Beta"]
        onActivated: window.actions++
    }
    QtObject {
        id: rowPreferences
        property string preferredSize: "small"
        function setPreferredSize(size) { preferredSize = size }
    }
    RosterRowHeightControl {
        x: 20; y: 210; objectPrefix: "coverage"; preferences: rowPreferences
    }
    TextField { id: nativeEntry; x: 20; y: 280; width: 220; text: "ABC" }
    RosterBackspaceButton {
        objectName: "backspace"; x: 260; y: 280; width: 100; height: 70; field: nativeEntry
    }
    CabPageTab {
        objectName: "tab"; x: 380; y: 280; width: 160; height: 70; text: "Tab"
        onClicked: window.actions++
    }
    Rectangle {
        id: row; x: 20; y: 380; width: 220; height: 70
        ControlTapHandler { hapticsEnabled: true; acceptsTap: position => position.x < 100 }
        CabButton {
            objectName: "nested"; x: 110; width: 110; height: 70; text: "Nested"
            onClicked: window.actions++
        }
    }
    SearchKeyboard { id: keyboard }
    TmccKeypad { id: keypad; onSubmitted: { window.actions++; close() } }
}
""".encode(), QUrl.fromLocalFile(str(Path("src/pytrain_ui/qt/qml/CoverageProbe.qml").resolve())))
assert component.isReady(), [error.toString() for error in component.errors()]
window = component.create()
assert window is not None
window.setWidth(width)
window.setHeight(height)
QTest.qWait(80)
device = QTest.createTouchDevice()

def value(expression, scope=None):
    target = window if scope is None else scope
    query = QQmlExpression(QQmlEngine.contextForObject(target), target, expression)
    result = query.evaluate()
    assert not query.hasError(), query.error().toString()
    return result[0] if isinstance(result, tuple) else result

def named(name):
    pending = [window.contentItem()]
    while pending:
        item = pending.pop()
        if item.objectName() == name and item.isVisible():
            return item
        pending.extend(item.childItems())
    raise AssertionError(name)

def point(item):
    return item.mapToScene(item.boundingRect().center()).toPoint()

def event(action, position, touch):
    if touch:
        getattr(QTest.touchEvent(window, device), action)(0, position, window).commit()
    elif action == "move":
        QTest.mouseMove(window, position)
    else:
        getattr(QTest, "mouse" + action.title())(window, Qt.LeftButton, pos=position)
    QTest.qWait(25)

def popup_key(popup, label):
    source = (
        "(function visit(item){if(item.text===" + json.dumps(label)
        + " && item.clicked!==undefined && item.visible)return item;"
        "for(var i=0;i<item.children.length;i++){var found=visit(item.children[i]);"
        "if(found)return found;}return null;})(" + popup + ".contentItem)"
    )
    coordinates = json.loads(value(
        "(function(){var b=" + source + ";var p=b.mapToItem(null,b.width/2,b.height/2);"
        "return JSON.stringify([p.x,p.y]);})()"
    ))
    return QPoint(round(coordinates[0]), round(coordinates[1]))

# Accepted navigation must acknowledge before hiding or destroying its source.
for touch, name in ((False, "add"), (True, "lcs"), (True, "back")):
    position = point(named(name))
    before = feedback.calls
    event("press", position, touch)
    assert feedback.calls == before + 1, (name, profile)
    event("release", position, touch)
    assert feedback.calls == before + 1
position = point(named("native"))
before = feedback.calls
event("press", position, False)
assert feedback.calls == before
event("release", position, False)
assert feedback.calls == before + 1, "A native accepted action must survive its source being destroyed"

for touch in (False, True):
    check = named("checkbox")
    position = point(check)
    before = feedback.calls
    event("press", position, touch)
    assert feedback.calls == before
    event("release", position, touch)
    assert feedback.calls == before + 1
    check.setEnabled(False)
    event("press", position, touch)
    event("release", position, touch)
    assert feedback.calls == before + 1
    check.setEnabled(True)
    before = feedback.calls
    event("press", position, touch)
    outside = position + QPoint(180, 0)
    event("move", outside, touch)
    event("release", outside, touch)
    assert feedback.calls == before, "Canceled native clicks must not pulse"

# Both default and custom ComboBox delegates keep one pulse for opening and one for selection.
for name in ("combo", "coverageRowHeightPicker"):
    picker = named(name)
    position = point(picker)
    before = feedback.calls
    event("press", position, False)
    event("release", position, False)
    assert feedback.calls == before + 1, (name, "open", profile)
    assert value("popup.visible", picker)
    coordinates = json.loads(value(
        "(function(){var option=popup.contentItem.itemAtIndex(1);"
        "var p=option.mapToItem(null,option.width/2,option.height/2);return JSON.stringify([p.x,p.y]);})()",
        picker,
    ))
    position = QPoint(round(coordinates[0]), round(coordinates[1]))
    event("press", position, True)
    event("release", position, True)
    assert picker.property("currentIndex") == 1
    assert feedback.calls == before + 2, (name, "selection", profile, before, feedback.calls)

# Observing a native tab must not add a hold action or suppress its normal release click.
tab = named("tab")
position = point(tab)
before, actions = feedback.calls, window.property("actions")
event("press", position, False)
QTest.qWait(160)
assert feedback.calls == before
event("release", position, False)
assert feedback.calls == before + 1 and window.property("actions") == actions + 1

position = point(named("backspace"))
before = feedback.calls
event("press", position, True)
QTest.qWait(160)
assert value("nativeEntry.text") == ""
assert feedback.calls == before + 1
event("release", position, True)
assert feedback.calls == before + 1

position = point(named("nested"))
before = feedback.calls
event("press", position, True)
event("release", position, True)
assert feedback.calls == before + 1, "A nested key must not also acknowledge through its row"

for popup, opening, key in (
    ("keyboard", "keyboard.openWithText('')", "a"),
    ("keypad", "keypad.openFor('')", "4"),
):
    for touch in (False, True):
        value(opening)
        QTest.qWait(40)
        position = popup_key(popup, key)
        before = feedback.calls
        event("press", position, touch)
        assert feedback.calls == before
        event("release", position, touch)
        assert feedback.calls == before + 1, (popup, touch, profile)
        assert value(popup + ".entryText") == key
        position = popup_key(popup, "×")
        before = feedback.calls
        event("press", position, touch)
        event("release", position, touch)
        assert not value(popup + ".visible")
        assert feedback.calls == before + 1, (popup, "close", profile)
before = feedback.calls
tab.forceActiveFocus()
QTest.keyClick(window, Qt.Key_Space)
tab.clicked.emit()
value("combo.popup.open();combo.popup.close()")
QTest.qWait(40)
assert feedback.calls == before, "Keyboard and programmatic actions must remain silent"
window.close()
print("HAPTIC_COVERAGE_OK", profile)
'''


# This real application scenario uses public controls and an output-only fake.
# noinspection SpellCheckingInspection
ROSTER_COVERAGE = r"""
from unittest.mock import patch

from PySide6.QtCore import QPointF, QSettings, QTemporaryDir, Qt
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest
from pytrain_ui.qt import haptics as haptics_module
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks

class Output:
    available = True

    def __init__(self):
        self.calls = 0
        self.callback = None

    def press(self):
        self.calls += 1

    def close(self):
        pass

    def set_availability_callback(self, callback):
        self.callback = callback

    def set_available(self, available):
        self.available = available
        if self.callback:
            self.callback()

output = Output()
temporary = QTemporaryDir()
settings = QSettings(temporary.path() + "/feedback.ini", QSettings.Format.IniFormat)
original_feedback = haptics_module.HapticFeedback

def create_feedback(*args, **kwargs):
    kwargs.update(headless=False, output_factory=lambda: output)
    return original_feedback(settings, *args, **kwargs)

def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)

def checks(_app, window, deck):
    pane = deck.left
    pane.workspace.setProperty("deckPane", False)
    feedback = QQmlEngine.contextForObject(window).contextProperty("hapticFeedback")

    def find(predicate, owner=None):
        return next(item for item in descendants(owner or window.contentItem())
                    if item.isVisible() and predicate(item))

    def tap(item, expected=1):
        position = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
        before = output.calls
        QTest.mouseClick(window, Qt.LeftButton, pos=position)
        QTest.qWait(85)
        assert output.calls == before + expected, (item.objectName(), before, output.calls, expected)

    def show_roster():
        pane.evaluate('window.changeScope("ACCESSORY",false);'
                      'window.accessoryOperatingVisible=false;window.stateInfoVisible=false')
        QTest.qWait(120)

    for profile, width, height in (("pi",720,1280),("deck",639,800),("pycab",800,1280)):
        pane.workspace.setProperty("previewProfile", profile)
        pane.workspace.setProperty("previewWidth", width)
        pane.workspace.setProperty("previewHeight", height)
        show_roster()
        tap(find(lambda item: item.property("text") == "Add…" and item.property("enabled")))
        tap(find(lambda item: item.objectName() == "closeStateInfoButton"))
        tap(find(lambda item: item.objectName() == "accessoryLcsButton"))
        footer = find(lambda item: item.objectName() == "lcsConfigurationFooter")
        tap(find(lambda item: item.property("text") == "My Modules", footer))
        tap(find(lambda item: item.property("text") == "Back", footer))
        tap(find(lambda item: item.property("text") == "Cancel", footer))
        assert not footer.isVisible()
        feedback.setEnabled(False)
        show_roster()
        tap(find(lambda item: item.objectName() == "accessoryLcsButton"), expected=0)
        footer = find(lambda item: item.objectName() == "lcsConfigurationFooter")
        tap(find(lambda item: item.property("text") == "Cancel", footer), expected=0)
        feedback.setEnabled(True)
        output.set_available(False)
        QTest.qWait(25)
        assert not feedback.available
        show_roster()
        tap(find(lambda item: item.objectName() == "accessoryLcsButton"), expected=0)
        footer = find(lambda item: item.objectName() == "lcsConfigurationFooter")
        tap(find(lambda item: item.property("text") == "Cancel", footer), expected=0)
        output.set_available(True)
        QTest.qWait(25)
        assert feedback.available

populate_deck_store()
with patch.object(haptics_module, "HapticFeedback", side_effect=create_feedback):
    run_deck_checks(checks)
print("ROSTER_HAPTIC_COVERAGE_OK")
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["pi", "deck", "pycab"])
def test_all_button_families_acknowledge_only_accepted_pointer_actions(profile: str) -> None:
    pytest.importorskip("PySide6")
    result = run_native_program(WIDGET_COVERAGE, environment={"COVERAGE_PROFILE": profile}, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "HAPTIC_COVERAGE_OK " + profile in result.stdout
    assert "TypeError:" not in result.stderr
    assert "ReferenceError:" not in result.stderr
    assert "Binding loop" not in result.stderr


@pytest.mark.qt_gui
def test_real_roster_add_lcs_and_back_respect_feedback_settings_and_support() -> None:
    pytest.importorskip("PySide6")
    result = run_native_program(ROSTER_COVERAGE, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ROSTER_HAPTIC_COVERAGE_OK" in result.stdout
    assert "TypeError:" not in result.stderr
    assert "ReferenceError:" not in result.stderr
