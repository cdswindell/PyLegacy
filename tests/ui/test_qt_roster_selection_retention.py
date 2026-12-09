"""Accessory feedback must preserve the physical controller's selected target."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


# The isolated scene uses exact Qt API and production component identifiers.
# noinspection SpellCheckingInspection
SELECTION_CHILD = r'''
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from PySide6.QtCore import QSettings, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from pytrain_ui.qt.row_height_preferences import RowHeightPreferences
QQuickStyle.setStyle("Basic")
app=QGuiApplication([])
engine=QQmlEngine()
directory=TemporaryDirectory()
preferences=RowHeightPreferences(QSettings(directory.name+"/rows.ini",QSettings.IniFormat))
preferences.setPreferredSize(sys.argv[3])
engine.rootContext().setContextProperty("rowHeightPreferences",preferences)
component=QQmlComponent(engine)
component.setData(br"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: win
    visible: true; width: 639; height: 800
    property int feedback: 0
    property bool deck: true
    property bool pi: false
    property bool reverseNames: false
    property int removed: -1
    property var deliveries: []
    QtObject {
        id: backend
        readonly property var rows: Array.from({length: 30}, (_,index) => ({
            key: "port:"+index, kind: "ASC2", primaryTmccId:index+1, tmccIds:[index+1],
            roadName: win.reverseNames ? "Port "+String(30-index).padStart(2,"0") :
                "Port "+String(index).padStart(2,"0"),
            roadNumber:"", categoryAccent:"#e5ac45", lcsAssociations:"ASC2 Port "+index,
            userDefined:true, uncoupler:false, availableViews:[], imageSource:"", stateSummary:"",
            quickActions:[{key:"ON",label:"On",selected:win.feedback%2===1},
                          {key:"OFF",label:"Off",selected:win.feedback%2===0},
                          {key:"HOLD",label:"Hold",selected:false}]
        })).filter(row => row.primaryTmccId !== win.removed)
        function quickAction(action,address,kind) {
            win.deliveries=win.deliveries.concat(address)
            ++win.feedback
        }
        function holdQuickAction(address,active) {
            win.deliveries=win.deliveries.concat(address)
            ++win.feedback
        }
    }
    AccessoryCatalog {
        id: roster
        anchors.fill: parent
        controller: backend
        deckLayout: win.deck
        compactRows: win.deck || win.pi
    }
    function selectRow(index) {
        roster.inputRoster.currentIndex=index
        roster.inputRoster.positionViewAtIndex(index,ListView.Beginning)
        roster.inputRoster.forceLayout()
    }
    function restoreKey(key) { roster.restoreRosterPosition(key) }
    function selectedKey() {
        const list=roster.inputRoster
        return list.currentIndex>=0 && list.currentIndex<list.model.length
            ? list.model[list.currentIndex].key : ""
    }
    function operate(action) {
        const list=roster.inputRoster
        const entry=list.model[list.currentIndex]
        if (!entry) return
        if (action==="HOLD" || action==="RELEASE") {
            roster.previewMomentary(entry.key,roster,action==="HOLD")
            backend.holdQuickAction(entry.primaryTmccId,action==="HOLD")
        }
        else backend.quickAction(action,entry.primaryTmccId,entry.kind)
    }
    function refreshFeedback() { ++feedback }
    function navigate(delta) {
        const list=roster.inputRoster
        list.currentIndex=Math.max(0,Math.min(list.count-1,list.currentIndex+delta))
        list.positionViewAtIndex(list.currentIndex,ListView.Contain)
    }
    function sortByName() { roster.sortMode="NAME"; reverseNames=true }
}
""",QUrl.fromLocalFile(str(Path(sys.argv[1])/"selection-retention.qml")))
window=component.create()
assert window is not None,component.errors()
profile=sys.argv[2]
window.setProperty("deck",profile=="deck")
window.setProperty("pi",profile=="pi")
assert QTest.qWaitForWindowExposed(window)
QTest.qWait(40)
viewport=window.findChild(QQuickItem,"accessoryRoster")
assert window.selectedKey()=="port:0", "A newly populated roster retains its first-entry default"
window.restoreKey("port:12")
QTest.qWait(30)
selected=window.selectedKey()
assert selected=="port:12"
position=viewport.property("contentY")
def hold_key():
    row=viewport.property("currentItem")
    assert row is not None, "The selected visible tile must retain its delegate"
    def find(item):
        if item.property("action")=="HOLD" and item.isVisible(): return item
        for child in item.childItems():
            found=find(child)
            if found is not None: return found
        return None
    result=find(row)
    assert result is not None
    return result
for action in ("ON","OFF","HOLD","RELEASE","ON","OFF"):
    window.operate(action)
    QTest.qWait(40)
    assert window.selectedKey()==selected, (action,window.selectedKey(),viewport.property("currentIndex"))
    assert abs(viewport.property("contentY")-position)<1, "Feedback must not move the viewport"
    assert bool(hold_key().property("visualPressed")) is (action=="HOLD"), "Physical Hold needs matching key feedback"
assert list(window.property("deliveries").toVariant())==[13]*6
# Explicit controller navigation remains effective after feedback refreshes.
window.navigate(1)
QTest.qWait(20)
assert window.selectedKey()=="port:13"
window.refreshFeedback()
QTest.qWait(30)
assert window.selectedKey()=="port:13"
# A finger/scrollbar movement may change the viewport without changing the selected target.
viewport.setProperty("contentY",viewport.property("contentY")+24)
position=viewport.property("contentY")
window.refreshFeedback()
QTest.qWait(30)
assert abs(viewport.property("contentY")-position)<1
assert window.selectedKey()=="port:13"
# Reordering must retain identity rather than the old numerical index.
window.sortByName()
QTest.qWait(40)
assert window.selectedKey()=="port:13"
# Removal must clear the selected target rather than silently arm its neighbor.
window.setProperty("removed",14)
QTest.qWait(40)
assert window.selectedKey()==""
window.close()
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["deck", "pi", "mac"])
@pytest.mark.parametrize("size", ["small", "large"])
def test_accessory_feedback_preserves_selection_viewport_and_subsequent_action_target(profile, size):
    qml = os.environ.get("PYTRAIN_PRIORITY_QML_ROOT") or str(
        Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml"
    )
    result = subprocess.run(
        [sys.executable, "-c", SELECTION_CHILD, qml, profile, size],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
