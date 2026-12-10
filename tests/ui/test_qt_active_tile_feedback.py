"""Deck Active/Car tiles acknowledge accepted actions before delegate replacement."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Embedded Qt/QML identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
ACTIVE_TILE_CHILD = r'''
from pathlib import Path
from PySide6.QtCore import QObject, QPoint, Qt, QUrl, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

QQuickStyle.setStyle("Basic")
app=QGuiApplication([])
class Feedback(QObject):
    def __init__(self):
        super().__init__()
        self.calls=0
    @Slot()
    def press(self): self.calls+=1
feedback=Feedback()
engine=QQmlEngine()
engine.rootContext().setContextProperty("hapticFeedback",feedback)
component=QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: window
    width: 639; height: 800; visible: true
    property int selections: 0
    property int dismissals: 0
    property bool train: false
    property bool bars: false
    property var rememberedTrains: []
    function chooseTrain(address) {
        rememberedTrains=[address].concat(rememberedTrains.filter(item=>item!==address))
        selection.activeTrains=rememberedTrains.filter(item=>item!==address).map(item=>({
            scope:"TRAIN",tmccId:item,roadName:"Train "+item,roadNumber:"0020",direction:"F",speed:0}))
        cars.rows=[{tmccId:address+100,roadName:"Car for train "+address,roadNumber:"0020",engineType:"Passenger"}]
    }
    QtObject {
        id: selection
        property var selectedEngines: []
        property var activeTrains: []
        function dismissEngine(address) { window.dismissals++; selectedEngines=[] }
        function dismissTrain(address) { window.dismissals++; selectedEngines=[] }
    }
    QtObject {
        id: cars
        property var rows: []
        property int selectedId: 0
    }
    function reset(scope) {
        window.train=scope==="TRAIN"
        selection.selectedEngines=Array.from({length:10},(_,index)=>({scope:scope,tmccId:index+1,
            roadName:"Active target "+index,roadNumber:"0001",direction:"F",speed:0,current:false,
            smoke:"-",momentum:"-",brake:"-"}))
        selection.activeTrains=scope==="TRAIN"?selection.selectedEngines:[]
    }
    DeckTargetSidebar {
        id: sidebar
        objectName: "testedActiveTiles"
        visible: !window.bars
        x: 420; y: 10; width: 130; height: 700
        selection: selection
        links: window.train ? cars : null
        onEngineRequested: { window.selections++; selection.selectedEngines=[] }
        onTrainRequested: { window.selections++; selection.selectedEngines=[];selection.activeTrains=[] }
        onCarRequested: { window.selections++; cars.rows=[] }
    }
    TrainLinkedCarBar {
        id: trainBar
        visible: window.bars
        x: 10; y: 20; width: window.width-20; height: 120
        links: cars; selection: selection
        onTrainRequested: address => { window.selections++; window.chooseTrain(address) }
    }
    SelectedEngineBar {
        id: engineBar
        visible: window.bars
        x: 10; y: 170; width: window.width-20; height: 120
        selection: selection
    }
}
""",QUrl.fromLocalFile(str(Path("src/pytrain_ui/qt/qml/ActiveTilesProbe.qml").resolve())))
assert component.isReady(),component.errors()
window=component.create()
assert window is not None
QTest.qWait(60)
device=QTest.createTouchDevice()
def value(source):
    query=QQmlExpression(QQmlEngine.contextForObject(window),window,source)
    result=query.evaluate()
    assert not query.hasError(),query.error().toString()
    return result[0] if isinstance(result,tuple) else result
def named(name):
    pending=[window.contentItem()]
    while pending:
        item=pending.pop()
        if item.isVisible() and item.objectName()==name: return item
        pending.extend(item.childItems())
    raise AssertionError(name)
def event(action,position,touch):
    if touch: getattr(QTest.touchEvent(window,device),action)(0,position,window).commit()
    elif action=="move": QTest.mouseMove(window,position)
    else: getattr(QTest,"mouse"+action.title())(window,Qt.LeftButton,pos=position)
    QTest.qWait(20)
for touch in (False,True):
    for scope in ("ENGINE","TRAIN"):
        for dismiss in (False,True):
            value("window.reset('"+scope+"')")
            QTest.qWait(40)
            row=named("deckTarget-"+scope+"-1")
            item=named("deckDismiss-"+scope+"-1") if dismiss else row
            position=item.mapToScene(item.boundingRect().center()).toPoint()
            if not dismiss: position+=QPoint(0,25)
            before,selected,removed=feedback.calls,window.property("selections"),window.property("dismissals")
            event("press",position,touch)
            assert feedback.calls==before
            event("release",position,touch)
            assert feedback.calls==before+1, (scope,touch,dismiss,"one pulse before the delegate disappears")
            assert window.property("selections")==selected+(not dismiss)
            assert window.property("dismissals")==removed+dismiss
    value("window.reset('ENGINE')")
    QTest.qWait(40)
    row=named("deckTarget-ENGINE-1")
    position=row.mapToScene(row.boundingRect().center()).toPoint()+QPoint(0,25)
    before,selected=feedback.calls,window.property("selections")
    event("press",position,touch)
    end=position-QPoint(0,100)
    event("move",end,touch)
    event("release",end,touch)
    assert feedback.calls==before and window.property("selections")==selected, (
        "Scrolling must not acknowledge a selection")
    value("window.reset('ENGINE');cars.rows=[{tmccId:12,roadName:'Diner',engineType:'Passenger'}];window.train=true")
    QTest.qWait(40)
    assert value("sidebar.targets.length")==1 and value("sidebar.targets[0].linkedCar")
    row=named("deckTarget-CAR-12")
    before,selected=feedback.calls,window.property("selections")
    position=row.mapToScene(row.boundingRect().center()).toPoint()+QPoint(0,20)
    event("press",position,touch)
    event("release",position,touch)
    assert feedback.calls==before+1 and window.property("selections")==selected+1
    assert value("sidebar.targets.length")==0, "An empty train must not fall back to unrelated active engines"
# Pi and Mac share the horizontal list, with cars first and purple trains afterward.
for width in (720,800):
    window.setWidth(width)
    value("window.bars=true;window.rememberedTrains=[];window.chooseTrain(20)")
    QTest.qWait(40)
    assert value("trainBar.targetRows.length")==1
    value("window.chooseTrain(53)")
    QTest.qWait(40)
    assert value("trainBar.targetRows[0].tmccId")==153
    assert value("trainBar.targetRows[1].scope")=="TRAIN"
    train=named("activeTile-TRAIN-20")
    assert train.property("color").name()=="#37334e"
    before=feedback.calls
    position=train.mapToScene(train.boundingRect().center()).toPoint()
    event("press",position,False)
    event("release",position,False)
    assert feedback.calls==before+1
    assert value("trainBar.targetRows[0].tmccId")==120
    assert value("trainBar.targetRows[1].tmccId")==53
    assert value("trainBar.targetRows.length")==2
    value("selection.selectedEngines=[{scope:'TRAIN',tmccId:20},"
          "{scope:'ENGINE',tmccId:99,roadName:'Engine',roadNumber:'0099',direction:'F',speed:0,"
          "smoke:'-',momentum:'-',brake:'-',current:false}]")
    QTest.qWait(40)
    assert value("engineBar.engineRows.length")==1
    assert value("engineBar.engineRows[0].scope")=="ENGINE"
window.close()
print("ACTIVE_TILES_OK")
'''


@pytest.mark.qt_gui
def test_active_engine_train_and_car_actions_pulse_once_and_exclude_other_train_targets():
    result = run_native_program(ACTIVE_TILE_CHILD, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ACTIVE_TILES_OK" in result.stdout
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert diagnostic not in result.stderr, result.stderr
