"""Deck popups isolate their pane while preserving other-pane input and defaults."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


# Embedded QML/Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
PANE_POPUP_CHILD = r'''
from pathlib import Path
import sys
from PySide6.QtCore import QObject, QPointF, Qt, QUrl, Slot
from PySide6.QtGui import QGuiApplication, QInputDevice
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtQuickControls2 import QQuickStyle
QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
engine = QQmlEngine()
class FocusController(QObject):
    def __init__(self):
        super().__init__()
        self.calls = []
    @Slot(str)
    def focusPane(self, pane):
        self.calls.append(pane)
focus_controller = FocusController()
engine.rootContext().setContextProperty('deckController', focus_controller)
component = QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    id: window
    width: 1000; height: 620; visible: true
    property real editorWidth: 700
    property bool editorModal: true
    property int leftCalls: 0
    property int rightCalls: 0
    property int editorCalls: 0
    property int leftStops: 0
    property int rightStops: 0
    property bool deckMode: true
    property bool physicalDeck: true
    property string validationMessage: "Ready"
    property real previewScale: 1
    Rectangle {
        id: leftPane; objectName: "leftWorkspace"
        x: 10; y: 10; width: 480; height: 600
        scale: window.previewScale; transformOrigin: Item.TopLeft
        property bool deckPane: window.physicalDeck
        property bool steamDeckLayout: window.deckMode
        color: "#172138"
        Item { id: leftBounds; objectName: "leftBounds"; x: 20; y: 100
            width: parent.width - 40; height: parent.height - 200 }
        Button { objectName: "leftButton"; x: 20; y: 510; width: 150; height: 60
            text: "Left"; onClicked: window.leftCalls++ }
        AllStopButton { objectName: "leftStop"; x: 20; y: 20; width: 106; height: 72; compact: true
            onClicked: window.leftStops++ }
    }
    Rectangle {
        id: rightPane; objectName: "rightWorkspace"
        x: 510; y: 10; width: 480; height: 600
        property bool deckPane: window.physicalDeck
        property bool steamDeckLayout: window.deckMode
        color: "#172138"
        Button { objectName: "rightButton"; x: 20; y: 510; width: 150; height: 60
            text: "Right"; focusPolicy: Qt.StrongFocus; onClicked: window.rightCalls++ }
        TextField { objectName: "rightInput"; x: 20; y: 420; width: 220; height: 60 }
        AllStopButton { objectName: "rightStop"; x: 20; y: 20; width: 106; height: 72; compact: true
            onClicked: window.rightStops++ }
    }
    Popup {
        id: editor; objectName: "editor"
        parent: Overlay.overlay; anchors.centerIn: parent
        // Keep the outside-dismiss button exposed below the reserved halt header.
        width: window.editorWidth; height: 300
        modal: window.editorModal; focus: true
        z: 17
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        PanePopupScope { objectName: "editorScope"; popup: editor; owner: leftPane }
        Button { objectName: "editorButton"; x: 10; y: 10; width: 150; height: 55
            text: "Edit"; onClicked: window.editorCalls++ }
        TextField { objectName: "editorInput"; x: 10; y: 90; width: 200; height: 50 }
    }
    Popup {
        id: nested; objectName: "nested"
        parent: Overlay.overlay; width: 300; height: 150; modal: true; focus: true
        closePolicy: Popup.CloseOnEscape
        PanePopupScope { popup: nested; owner: leftPane }
        TextField { objectName: "nestedInput"; x: 10; y: 10; width: 240; height: 50 }
        Button { objectName: "nestedClose"; x: 10; y: 75; text: "Close"; onClicked: nested.close() }
    }
    Popup {
        id: growingEditor; objectName: "growingEditor"
        parent: Overlay.overlay; width: 600; modal: true
        PanePopupScope { popup: growingEditor; owner: leftPane; boundsOwner: leftBounds }
        contentItem: Column {
            spacing: 12
            Label { width: parent.width; text: window.validationMessage; wrapMode: Text.WordWrap; font.pixelSize: 20 }
            Button { objectName: "growingClose"; text: "Close"; onClicked: growingEditor.close() }
        }
    }
    Popup {
        id: rightEditor; objectName: "rightEditor"
        parent: Overlay.overlay; x: 540; y: 100; width: 300; height: 180
        modal: true; focus: true; closePolicy: Popup.CloseOnEscape
        PanePopupScope { popup: rightEditor; owner: rightPane; centerPopup: false }
        Button { objectName: "rightClose"; text: "Close"; onClicked: rightEditor.close() }
    }
}
""", QUrl.fromLocalFile(str(Path('src/pytrain_ui/qt/qml/PanePopupProbe.qml').resolve())))
assert not component.isError(), component.errors()
window = component.create()
assert window is not None, component.errors()
QTest.qWait(100)
def control(name):
    found = window.findChild(QObject, name)
    assert found is not None, name
    return found
def click_item(item, touch=False):
    assert item.isVisible() and item.width() > 0 and item.height() > 0
    position = item.mapToScene(item.boundingRect().center()).toPoint()
    if touch:
        QTest.touchEvent(window, device).press(0, position, window).commit()
        QTest.qWait(20)
        QTest.touchEvent(window, device).release(0, position, window).commit()
    else:
        QTest.mouseClick(window, Qt.LeftButton, pos=position)
    QTest.qWait(40)
def show(popup):
    popup.setProperty('visible', True)
    QTest.qWait(100)
def inside(popup, pane, centered=True):
    first = pane.mapToScene(QPointF(0,0))
    last = pane.mapToScene(QPointF(pane.width(),pane.height()))
    origin = popup.property('contentItem').mapToScene(
        QPointF(-popup.property('leftPadding'),-popup.property('topPadding')))
    width, height = popup.property('width'), popup.property('height')
    clear_top=first.y()
    for key in window.findChildren(QObject,'allStopButton'):
        if not key.isVisible():
            continue
        start=key.mapToScene(QPointF(0,0))
        end=key.mapToScene(QPointF(key.width(),key.height()))
        if start.x()<last.x() and end.x()>first.x() and start.y()<last.y() and end.y()>first.y():
            clear_top=max(clear_top,end.y())
    first=QPointF(first.x(),clear_top)
    assert first.x() <= origin.x() and origin.x()+width <= last.x(), (first,last,origin,width)
    assert first.y() <= origin.y() and origin.y()+height <= last.y(), (first,last,origin,height)
    if centered:
        assert abs(origin.x()+width/2 - (first.x()+last.x())/2) < 1
        assert abs(origin.y()+height/2 - (first.y()+last.y())/2) < 1
editor, nested, right_editor = control('editor'), control('nested'), control('rightEditor')
left, right = control('leftWorkspace'), control('rightWorkspace')
device = QTest.createTouchDevice(QInputDevice.DeviceType.TouchScreen)
touch = sys.argv[1] == 'preview'
if touch:
    window.setProperty('previewScale', .8)
    window.setProperty('physicalDeck',False)
show(editor)
inside(editor,left)
assert not editor.property('modal') and editor.property('z') >= 1000
click_item(control('rightButton'), touch)
assert window.property('rightCalls') == 1 and editor.property('visible')
click_item(control('rightInput'), touch)
for character in 'independent':
    QTest.keyClick(window, Qt.Key(ord(character.upper())))
assert control('rightInput').property('text') == 'independent'
assert editor.property('visible')
for side in ('left','right'):
    stop = control(side+'Stop').findChild(QObject,'allStopButton')
    click_item(stop, touch)
assert window.property('leftStops') == window.property('rightStops') == 1
assert editor.property('visible')
show(nested)
inside(nested,left)
assert nested.property('z') > editor.property('z')
click_item(control('editorButton'), touch)
assert window.property('editorCalls') == 0 and nested.property('visible')
click_item(control('nestedInput'), touch)
for character in '42':
    QTest.keyClick(window, Qt.Key(ord(character)))
assert control('nestedInput').property('text') == '42'
click_item(control('rightButton'), touch)
assert window.property('rightCalls') == 2 and nested.property('visible') and editor.property('visible')
click_item(control('nestedClose'), touch)
assert not nested.property('visible') and editor.property('visible')
focus_controller.focusPane('right')
focus_calls = len(focus_controller.calls)
click_item(control('editorButton'), touch)
assert window.property('editorCalls') == 1
assert len(focus_controller.calls) == focus_calls + (0 if touch else 1), focus_controller.calls
assert focus_controller.calls[-1] == ('right' if touch else 'left')
show(right_editor)
inside(right_editor,right,False)
assert right_editor.property('x') == 540
stop=control('rightStop')
assert right_editor.property('y') == stop.mapToScene(QPointF(0,stop.height())).y()+12
click_item(control('rightClose'), touch)
assert not right_editor.property('visible') and editor.property('visible')
click_item(control('leftButton'), touch)
assert window.property('leftCalls') == 0 and not editor.property('visible'), 'Outside close must consume its gesture'
click_item(control('leftButton'), touch)
assert window.property('leftCalls') == 1
show(editor)
click_item(control('editorInput'), touch)
QTest.keyClick(window,Qt.Key_Escape)
QTest.qWait(70)
assert not editor.property('visible')
# Original property bindings and the anchor must survive closing and profile changes.
assert editor.property('modal') and editor.property('z') == 17
growing = control('growingEditor')
show(growing)
initial_height = growing.property('height')
window.setProperty('validationMessage','Validation problem. ' * 12)
QTest.qWait(100)
assert growing.property('height') > initial_height + 40
inside(growing,control('leftBounds'))
close = control('growingClose')
close_bottom = close.mapToScene(QPointF(close.width(),close.height()))
popup_bottom = growing.property('contentItem').mapToScene(
    QPointF(growing.property('availableWidth'),growing.property('availableHeight')))
assert close_bottom.y() <= popup_bottom.y()
click_item(close,touch)
left_calls = window.property('leftCalls')
show(growing)
click_item(control('leftButton'),touch)
assert not growing.property('visible') and window.property('leftCalls') == left_calls
window.setProperty('editorWidth',650)
assert editor.property('width') == 650
window.setProperty('editorModal',False)
assert not editor.property('modal')
window.setProperty('deckMode',False)
show(editor)
assert editor.property('width') == 650 and not editor.property('modal')
assert editor.property('z') == 17
origin = editor.property('contentItem').mapToScene(
    QPointF(-editor.property('leftPadding'),-editor.property('topPadding')))
anchor_check = QQmlExpression(QQmlEngine.contextForObject(editor), editor, 'anchors.centerIn === parent')
assert abs(origin.x()+325-window.width()/2) < 1, (
    origin, editor.property('width'), editor.property('parent').width(), anchor_check.evaluate())
editor.setProperty('visible',False)
QTest.qWait(40)
window.close()
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["deck", "preview"])
def test_pane_scoped_editors_preserve_independent_input_nested_popups_and_original_bindings(mode):
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-c", PANE_POPUP_CHILD, mode],
        cwd=root,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr
