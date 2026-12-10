"""Popup footers remain reachable without shrinking their touch targets."""

from pathlib import Path

import pytest

from tests.ui.native_deck_support import run_native_program


# Embedded Qt identifiers and production object names retain their exact spelling.
# noinspection SpellCheckingInspection
POPUP_BOUNDS_CHILD = r"""
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import delete

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
engine = QQmlEngine()
profile, width, height, qml_directory = sys.argv[1:]
component = QQmlComponent(engine)
component.setData(b'''
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: window
    visible: true
    property int stopHits: 0
    Item {
        id: pane
        anchors.fill: parent
        property bool deckPane: false
        property bool steamDeckLayout: false
        property var controllerPopupScopes: []
        AllStopButton {
            objectName: "popupTestStopSlot"
            x: parent.width - width - 12
            y: 8
            width: 106; height: 72
            compact: true
            onClicked: window.stopHits += 1
        }
    }
    QtObject {
        id: cab
        property bool isSteam: false
        property int assetRevision: 0
        function assetSource(name) { return "" }
        function panelModel(name) { return [
            {section:"Bell", command:"RING_BELL", label:"Bell"},
            {section:"Bell", command:"CYCLE_BELL_TONE", label:"Cycle Tone"},
            {section:"Horn", command:"BLOW_HORN_ONE", label:"Horn"},
            {section:"Horn", command:"CYCLE_HORN_TONE", label:"Cycle Tone"}
        ] }
        function triggerPanelCommand(command) {}
    }
    SpeedLimitDialog { id: speedLimit; popupOwner: pane }
    StateValueDialog { id: stateValue; popupOwner: pane }
    SearchKeyboard { id: keyboard; popupOwner: pane }
    BellHornPopup {
        id: bellHorn
        popupOwner: pane
        parent: Overlay.overlay
        cab: cab
        operatingButtonWidth: 150
        operatingButtonHeight: pane.steamDeckLayout ? 72 : 112
    }
}
''', QUrl.fromLocalFile(str(Path(qml_directory) / "popup_footer_validation.qml")))
assert component.status() == QQmlComponent.Ready, component.errors()
window = component.create()
assert window is not None, component.errors()
window.resize(int(width), int(height))


def value(source):
    expression = QQmlExpression(QQmlEngine.contextForObject(window), window, source)
    result = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    result = result[0] if isinstance(result, tuple) else result
    return result.toVariant() if hasattr(result, "toVariant") else result


def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)


def buttons(popup):
    return [item for item in descendants(popup.property("contentItem"))
            if item.isVisible() and item.metaObject().indexOfSignal("clicked()") >= 0]


def check(popup_name, labels):
    popup = value(popup_name)
    assert popup.property("visible"), popup_name
    background = popup.property("background")
    found = [item for item in buttons(popup) if item.property("text") in labels]
    assert {item.property("text") for item in found} == labels, (popup_name, labels, found)
    for item in found:
        origin = item.mapToItem(background, QPointF(0, 0))
        assert origin.x() >= 1 and origin.y() >= 1, (popup_name, item.property("text"), origin)
        assert origin.x() + item.width() <= background.width() - .5, (
            popup_name, item.property("text"), origin.x(), item.width(), background.width())
        assert origin.y() + item.height() <= background.height() - .5, (
            popup_name, item.property("text"), origin.y(), item.height(), background.height())
        assert item.height() >= 44, (popup_name, item.property("text"), item.height())
    if profile == "deck":
        stop = window.findChild(QObject, "popupTestStopSlot")
        previous = window.property("stopHits")
        QTest.mouseClick(window, Qt.LeftButton, pos=stop.mapToScene(stop.boundingRect().center()).toPoint())
        QTest.qWait(20)
        assert window.property("stopHits") == previous + 1
        assert popup.property("visible"), "Emergency halt must not dismiss the editor"
    close = next(item for item in found if item.property("text") in {"Close", "Cancel"})
    QTest.mouseClick(window, Qt.LeftButton, pos=close.mapToScene(close.boundingRect().center()).toPoint())
    QTest.qWait(20)
    assert not popup.property("visible"), (popup_name, "Footer Close/Cancel must remain clickable")


value('pane.deckPane=' + str(profile == "deck").lower() + ';pane.steamDeckLayout=pane.deckPane')
QTest.qWait(60)
value('speedLimit.openFor(10,199,"ENGINE 31",199)')
QTest.qWait(60)
for item in buttons(value("speedLimit")):
    assert item.height() >= 44, ("Speed Limit", item.property("text"), item.height())
check("speedLimit", {"Clear", "Close"})
for kind in ("Mom", "Smoke", "Brake", "Effort", "RPM"):
    value('stateValue.openFor("' + kind + '",true,3,"ENGINE 31",3)')
    QTest.qWait(45)
    labels = {"Close"} if kind in {"Mom", "Smoke"} else {
        "Close", "Set", "Off" if kind == "Brake" else "Default"}
    check("stateValue", labels)
value("bellHorn.openOptions()")
QTest.qWait(45)
check("bellHorn", {"Close"})
value('keyboard.openWithText("Thirty-two-character roster name");'
      'keyboard.errorText="Please review this name before saving the current record."')
QTest.qWait(60)
check("keyboard", {"Clear", "Cancel", "Done"})
delete(window)
delete(engine)
print("POPUP_FOOTERS_OK", flush=True)
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("height", [1280, 800, 640])
@pytest.mark.parametrize("profile,width", [("deck", 639), ("pi", 720), ("pycab", 800)])
def test_popup_footers_stay_inside_each_profile_at_normal_and_constrained_sizes(profile, width, height):
    pytest.importorskip("PySide6")
    qml_directory = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = run_native_program(
        POPUP_BOUNDS_CHILD, arguments=(profile, str(width), str(height), str(qml_directory)), timeout=20
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "POPUP_FOOTERS_OK" in result.stdout
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to assign"):
        assert error not in result.stderr, result.stderr
