import os
from pathlib import Path
import subprocess
import sys

import pytest


# The embedded Qt API identifiers retain their exact spelling.
# noinspection SpellCheckingInspection
DECK_ROSTER_CHILD = r"""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from pytrain_ui.qt.row_height_preferences import RowHeightPreferences

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
engine = QQmlEngine()
directory = TemporaryDirectory(prefix="pycab-deck-accessory-roster-")
preferences = RowHeightPreferences(QSettings(directory.name + "/rows.ini", QSettings.Format.IniFormat))
engine.rootContext().setContextProperty("rowHeightPreferences", preferences)
component = QQmlComponent(engine)
component.setData(br'''
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: win
    width: 639; height: 800
    visible: true
    property bool deck: true
    property bool pi: false
    property string filterKey: "ALL"
    property string calls: ""
    property string opened: ""
    property string operatingArtwork: ""
    property int powerState: 0
    QtObject {
        id: backend
        readonly property var rows: ["OPERATING", "BPC2", "ASC2", "AMC2", "SENSOR", "TMCC"].map((kind, index) => ({
            kind: kind, key: kind, primaryTmccId: index + 10, tmccIds: [index + 10],
            roadName: ({OPERATING: "Coal Loader", BPC2: "Yard Track", ASC2: "Platform Lights",
                AMC2: "Motors", SENSOR: "Mainline Sensor", TMCC: "Announcement"})[kind],
            roadNumber: "9999", imageSource: kind === "OPERATING" ? win.operatingArtwork : "", uncoupler: false,
            categoryAccent: ({BPC2: "#b28aff", ASC2: "#e5ac45", AMC2: "#9fe9e2",
                SENSOR: "#c1ccd8", OPERATING: "", TMCC: "#e5ac45"})[kind],
            lcsAssociations: kind === "TMCC" ? "" : kind === "SENSOR" ? "Sensor Track 14" : "ASC2 10 Port 1",
            stateSummary: kind === "OPERATING" ? "Power: Off \u00b7 Load/Unload: Off" :
                kind === "SENSOR" ? "R \u2192 L: Journey Begin \u00b7 L \u2192 R: Journey End" :
                kind === "AMC2" ? "Motor 1: 0% \u00b7 Motor 2: 0% \u00b7 Lights 1-4: Off" : "",
            sensorOption: "Begin Run R\u279fL/End Run L\u279fR", sensorActivity: "",
            userDefined: true, availableViews: [],
            quickActions: kind === "BPC2" || kind === "ASC2" ? [
                {key: "ON", label: "On", selected: win.powerState === 1},
                {key: "OFF", label: "Off", selected: win.powerState === 0}
            ].concat(kind === "ASC2" ? [{key: "HOLD", label: "Hold", selected: false}] : []) : []
        }))
        function holdQuickAction(address, pressed) { win.calls += address + (pressed ? "+" : "-") }
        function quickAction(action, address, kind) { win.calls += action + address + kind }
        function toggleQuickAction(address, kind) { win.calls += "TOGGLE" + address + kind }
    }
    AccessoryCatalog {
        id: roster
        objectName: "accessoryCatalogPanel"
        anchors.fill: parent
        controller: backend
        deckLayout: win.deck
        compactRows: win.deck || win.pi
        compactTabs: win.deck
        typeFilter: win.filterKey
        onAccessoryRequested: key => win.opened = key
        onInfoRequested: key => win.calls += "INFO" + key
        onEditRequested: (address, kind) => win.calls += "EDIT" + address + kind
    }
}
''', QUrl.fromLocalFile(str(Path(sys.argv[1]) / "deck-accessory-roster-test.qml")))
window = component.create()
assert window is not None, component.errors()
profile = sys.argv[2]
window.setProperty("deck", profile == "deck")
window.setProperty("pi", profile == "pi")
artwork = Path(directory.name) / "operating.svg"
artwork.write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80">'
    '<rect width="120" height="80" fill="white"/></svg>')
window.setProperty("operatingArtwork", QUrl.fromLocalFile(str(artwork)).toString())
assert QTest.qWaitForWindowExposed(window)

def descendants(item):
    for child in item.childItems():
        yield child
        yield from descendants(child)

def named(parent, name):
    matches = [item for item in descendants(parent) if item.objectName() == name]
    return next((item for item in matches if item.isVisible()), matches[0])

viewport = window.findChild(QQuickItem, "accessoryRoster")
assert viewport is not None

def row_for(kind):
    window.setProperty("filterKey", kind)
    QTest.qWait(25)
    viewport.setProperty("currentIndex", -1)
    return named(viewport, "accessoryRosterRow-" + kind)

def scene_center(item):
    return item.mapToScene(item.boundingRect().center()).toPoint()

def evaluate(item, source):
    expression = QQmlExpression(engine.rootContext(), item, source)
    value = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    return value[0] if isinstance(value, tuple) else value

def inside_row(item, row):
    top = item.mapToItem(row, QPointF(0, 0))
    bottom = item.mapToItem(row, QPointF(item.width(), item.height()))
    assert top.x() >= 1 and top.y() >= 1, (item.objectName(), top)
    assert bottom.x() <= row.width() - 1 and bottom.y() <= row.height() - 1, (item.objectName(), bottom)

def relay_button(row, action):
    return next(item for item in descendants(row) if item.isVisible() and item.property("action") == action)

def assert_power_preview(row, on):
    assert row.property("color").name() == ("#264c40" if on else "#51442f")
    assert bool(relay_button(row,"ON").property("selected")) is on
    assert bool(relay_button(row,"OFF").property("selected")) is not on

def check_hold_feedback(device):
    window.setProperty("powerState", 0)
    row = row_for("ASC2")
    hold = relay_button(row,"HOLD")
    point = scene_center(hold)
    window.setProperty("calls", "")
    QTest.touchEvent(window,device).press(0,point,window).commit()
    QTest.qWait(220)  # Preserve the shared scroll-versus-press guard.
    assert window.property("calls") == "12+", window.property("calls")
    assert_power_preview(row,True)
    window.setProperty("powerState",1)
    QTest.qWait(30)
    assert named(viewport,"accessoryRosterRow-ASC2") is row, "Feedback must preserve the pressed row"
    assert relay_button(row,"HOLD") is hold and hold.property("heldAddress") == 12
    assert_power_preview(row,True)
    QTest.qWait(600)
    QTest.touchEvent(window,device).release(0,point,window).commit()
    QTest.qWait(30)
    assert window.property("calls") == "12+12-", "Release the original momentary owner once"
    row = named(viewport,"accessoryRosterRow-ASC2")
    assert_power_preview(row,False)
    window.setProperty("powerState",0)
    QTest.qWait(30)
    row = named(viewport,"accessoryRosterRow-ASC2")
    assert_power_preview(row,False)
    catalog = named(window.contentItem(),"accessoryCatalogPanel")
    assert evaluate(catalog,"Object.keys(momentaryPreviews).length") == 0, "Off feedback confirms the preview"

for size, plain_height in (("small", 62), ("large", 156)):
    preferences.setPreferredSize(size)
    for width in (480, 639, 720):
        window.resize(width, 800)
        for kind in ("TMCC", "OPERATING", "BPC2", "ASC2", "AMC2", "SENSOR"):
            row = row_for(kind)
            if kind == "TMCC":
                assert row.height() == plain_height, (size, width, row.height())
                edit = named(row,"tmccAccessoryEditButton")
                assert edit.isVisible() and edit.width() >= (64 if size == "large" else 70) and edit.height() >= 56
                inside_row(edit,row)
            elif size == "small":
                assert row.height() <= 90, (kind, width, row.height())
            badge = named(row, "accessoryIdBadge")
            inside_row(badge, row)
            road = named(badge, "rosterBadgeRoadNumber")
            assert road.property("text") == "#9999" and road.isVisible()
            inside_row(road, badge)
            expected_accent = {"TMCC":"#e5ac45", "BPC2":"#b28aff", "ASC2":"#e5ac45",
                               "AMC2":"#9fe9e2", "SENSOR":"#c1ccd8", "OPERATING":"#596574"}[kind]
            assert evaluate(badge, "border.color").name() == expected_accent
            associations = named(row, "accessoryAssociations")
            summary = named(row, "accessoryStateSummary")
            if kind == "OPERATING":
                image = named(row, "accessoryRosterArtwork")
                for _ in range(100):
                    if evaluate(image, "Number(status)") == 1:
                        break
                    QTest.qWait(10)
                assert evaluate(image, "Number(status)") == 1
                tile = named(row, "accessoryRosterArtworkTile")
                assert abs(tile.height() - badge.height()) <= 0.5
                assert abs(tile.width() - round(badge.width()*1.6)) <= 0.5
                assert tile.property("color").name() == "#ffffff"
                assert abs(image.height() - tile.height() + 8) <= 0.5
                assert abs(image.width() - tile.width() + 8) <= 0.5
                assert abs(image.property("paintedWidth") / image.property("paintedHeight") - 1.5) <= 0.02
                inside_row(image, row)
                assert not associations.isVisible(), "Keep operating state below the title without LCS details"
                assert summary.property("text") == "Power: Off · Load/Unload: Off"
                assert summary.isVisible() and not summary.property("truncated")
                inside_row(summary, row)
                title_left = named(row, "accessoryRoadNameLabel").mapToItem(row, QPointF(0, 0)).x()
                tall_artwork = Path(directory.name) / "operating-tall.svg"
                tall_artwork.write_text(
                    '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="80">'
                    '<rect width="40" height="80" fill="white"/></svg>')
                window.setProperty("operatingArtwork", QUrl.fromLocalFile(str(tall_artwork)).toString())
                row = row_for("OPERATING")
                image = named(row, "accessoryRosterArtwork")
                for _ in range(100):
                    if evaluate(image, "Number(status)") == 1:
                        break
                    QTest.qWait(10)
                assert evaluate(image, "Number(status)") == 1
                badge = named(row, "accessoryIdBadge")
                tile = named(row, "accessoryRosterArtworkTile")
                assert abs(tile.height()-badge.height()) <= 0.5
                assert abs(tile.width()-round(badge.width()*1.6)) <= 0.5
                assert tile.property("color").name() == "#ffffff"
                assert abs(image.property("paintedWidth")/image.property("paintedHeight")-0.5) <= 0.02
                assert abs(named(row,"accessoryRoadNameLabel").mapToItem(row,QPointF(0,0)).x()-title_left) <= 0.5
                window.setProperty("operatingArtwork", QUrl.fromLocalFile(str(artwork)).toString())
            if kind == "SENSOR":
                assert associations.property("text") == "Begin Run R➟L/End Run L➟R"
                assert not associations.property("truncated")
                inside_row(associations, row)
                assert not summary.isVisible(), "Do not repeat configuration below the configured option"
            if kind in ("BPC2", "ASC2"):
                actions = named(row, "accessoryQuickActions")
                identity = named(row, "accessoryIdentityRow")
                assert (actions.parentItem() == identity) is (size == "small")
                assert actions.property("spacing") == (24 if size == "large" else 10)
                for button in actions.childItems():
                    if button.metaObject().indexOfSignal("clicked()") < 0:
                        continue
                    assert button.width() >= (64 if size == "large" else 70) and button.height() >= 56
                    inside_row(button, row)
                    if button.property("action"):
                        group = named(button, "accessoryActionCaption")
                        center = group.mapToItem(button, QPointF(group.width()/2,group.height()/2))
                        assert abs(center.x()-button.width()/2) <= 0.5, "Center icon and caption together"
                    caption = button.property("contentItem")
                    for label in descendants(caption):
                        if label.property("text") == button.property("text"):
                            assert not label.property("truncated"), "Compact button captions must fit"
                assert named(row,"accessoryEditButton").width() >= (64 if size == "large" else 70)
                assert named(row,"accessoryEditButton").property("font").pixelSize() == (36 if size == "large" else 24)
                assert row.property("color").name() == "#51442f"
                assert evaluate(row, "border.color").name() == "#8b7652"

            if kind == "AMC2":
                assert not associations.isVisible() and not summary.isVisible(), "Configuration belongs on Info"
            if size == "large":
                # Artwork feedback replaces delegates; reacquire their current children.
                row = row_for(kind)
                badge = named(row,"accessoryIdBadge")
                road = named(badge,"rosterBadgeRoadNumber")
                associations = named(row,"accessoryAssociations")
                assert row.height() == 156
                assert badge.width() == 68 and badge.height() == 84
                assert named(badge,"rosterBadgeId").property("font").pixelSize() == 33
                assert named(badge,"rosterBadgeCategory").property("font").pixelSize() == 15
                assert road.property("font").pixelSize() == 16
                title = named(row,"accessoryRoadNameLabel")
                assert title.property("font").pixelSize() == 36
                inside_row(title,row)
                if kind in ("BPC2","ASC2"):
                    assert associations.isVisible() and associations.property("font").pixelSize() == 13
                    assert associations.mapToItem(row,QPointF(0,0)).x() >= title.mapToItem(row,QPointF(0,0)).x()
                    assert named(row,"largeAccessoryPowerState").property("text") == "Off"
                    if kind == "BPC2":
                        title.setProperty("text","W" * 32)
                        QTest.qWait(30)
                        flow = named(title,"wrappedRosterText")
                        title_top = flow.mapToItem(row,QPointF(0,0)).y()
                        detail_top = associations.mapToItem(row,QPointF(0,0)).y()
                        assert detail_top >= title_top + flow.property("contentHeight") + 2.5
                        assert title.property("contentHeight") <= title.height() + 0.5
                        assert not flow.property("truncated")
                        assert flow.property("lineCount") >= 2, "Wrap a long road name before its port details"
                    else:
                        title.setProperty("text","W" * 32)
                        QTest.qWait(30)
                        assert title.property("overflowing"), "ASC2 keeps its full Large font and scrolls"
                        assert associations.mapToItem(row,QPointF(0,0)).y() >= (
                            title.mapToItem(row,QPointF(0,title.height())).y() + 2.5)
                if kind not in ("BPC2","ASC2","OPERATING"):
                    edit = named(row,"tmccAccessoryEditButton" if kind == "TMCC" else "accessoryEditButton")
                    assert edit.isVisible() and edit.width() == edit.height() == 64
                    assert edit.property("font").pixelSize() == 36
                    inside_row(edit,row)

preferences.setPreferredSize("small")
window.resize(720 if profile == "pi" else 639, 1280 if profile == "pi" else 800)
window.setProperty("filterKey", "ALL")
QTest.qWait(50)
visible_rows = [item for item in descendants(viewport) if item.objectName().startswith("accessoryRosterRow-")
                and item.mapToItem(viewport, QPointF(0,0)).y() >= 0
                and item.mapToItem(viewport, QPointF(0,item.height())).y() <= viewport.height()]
assert len(visible_rows) >= 5, "Small compact rows must fit more entries in the roster"
viewport.setProperty("currentIndex", 0)
if profile == "deck":
    active = next(row for row in visible_rows if row.property("controllerHighlighted"))
    assert evaluate(active, "border.color").name() == "#55c7ff"
    assert evaluate(active, "border.width") == 3
else:
    assert not any(row.property("controllerHighlighted") for row in visible_rows)
if os.environ.get("PYTRAIN_ROSTER_SCREENSHOT"):
    assert window.grabWindow().save(os.environ["PYTRAIN_ROSTER_SCREENSHOT"])
viewport.setProperty("currentIndex", -1)

for gesture_size in ("small", "large"):
    preferences.setPreferredSize(gesture_size)
    device = QTest.createTouchDevice()
    for kind, address in (("BPC2",11), ("ASC2",12)):
        row = row_for(kind)
        window.setProperty("calls", "")
        on = next(item for item in descendants(row) if item.property("action") == "ON")
        point = scene_center(on)
        QTest.touchEvent(window, device).press(0, point, window).commit()
        QTest.qWait(20)
        window.setProperty("powerState", 1)
        QTest.qWait(25)
        assert window.property("calls") == "", "Feedback must preserve release activation"
        QTest.touchEvent(window, device).release(0, point, window).commit()
        QTest.qWait(35)
        assert window.property("calls") == f"ON{address}{kind}", "A touch action must run once on the captured row"
        row = row_for(kind)
        assert row.property("color").name() == "#264c40"
        assert evaluate(row, "border.color").name() == "#567d69"
        window.setProperty("powerState", -1)
        QTest.qWait(30)
        row = row_for(kind)
        assert row.property("color").name() == "#27343f"
        assert evaluate(row, "border.color").name() == "#5b6c7d"

    row = row_for("ASC2")
    for action in ("ON", "OFF", "HOLD", "EDIT"):
        if action == "HOLD":
            check_hold_feedback(device)
            continue
        window.setProperty("calls", "")
        row = row_for("ASC2")
        button = next(item for item in descendants(row) if item.property("action") == action or
                      (action == "EDIT" and item.objectName() == "accessoryEditButton"))
        point = scene_center(button)
        QTest.touchEvent(window, device).press(0, point, window).commit()
        QTest.qWait(650)
        assert window.property("calls") == ("12+" if action == "HOLD" else ""), action
        QTest.touchEvent(window, device).release(0, point, window).commit()
        QTest.qWait(40)
        assert window.property("calls") == ("12+12-" if action == "HOLD" else action + "12ASC2"), action

    row = row_for("ASC2")
    point = scene_center(named(row,"accessoryIdBadge"))
    window.setProperty("calls", "")
    QTest.mousePress(window, Qt.LeftButton, pos=point)
    QTest.qWait(650)
    assert window.property("calls") == "12+", "ASC2 row-body hold must remain available"
    assert_power_preview(row,True)
    QTest.mouseRelease(window, Qt.LeftButton, pos=point)
    assert window.property("calls") == "12+12-"
    QTest.qWait(40)
    row = row_for("ASC2")
    point = scene_center(named(row,"accessoryIdBadge"))
    window.setProperty("calls", "")
    QTest.mouseClick(window, Qt.LeftButton, pos=point)
    QTest.qWait(60)
    QTest.mouseClick(window, Qt.LeftButton, pos=point + QPoint(8,0))
    QTest.qWait(450)
    assert window.property("calls") == "TOGGLE12ASC2", "Two taps on the row body must still toggle once"

    row = row_for("ASC2")
    point = scene_center(named(row,"accessoryIdBadge"))
    window.setProperty("calls", "")
    QTest.touchEvent(window, device).press(0, point, window).commit()
    QTest.touchEvent(window, device).move(0, point + QPoint(0,100), window).commit()
    QTest.touchEvent(window, device).release(0, point + QPoint(0,100), window).commit()
    QTest.qWait(650)
    assert window.property("calls") == "", "A scroll must not start an ASC2 hold or toggle"

    row = row_for("TMCC")
    window.setProperty("calls", "")
    window.setProperty("opened", "")
    point = scene_center(named(row,"tmccAccessoryEditButton"))
    QTest.touchEvent(window, device).press(0,point,window).commit()
    QTest.touchEvent(window, device).release(0,point,window).commit()
    QTest.qWait(40)
    assert window.property("calls") == "INFOTMCC"
    assert window.property("opened") == "", "Edit must not also open the row's Controls page"

    if gesture_size == "large":
        for direct_kind in ("AMC2", "SENSOR"):
            row = row_for(direct_kind)
            window.setProperty("calls", "")
            window.setProperty("opened", "")
            point = scene_center(named(row,"accessoryEditButton"))
            QTest.mouseClick(window,Qt.LeftButton,pos=point)
            QTest.qWait(40)
            assert window.property("calls") == "INFO" + direct_kind
            assert window.property("opened") == "", "Info owns the pencil gesture"

    row = row_for("OPERATING")
    window.setProperty("opened", "")
    QTest.touchEvent(window, device).press(0, scene_center(row), window).commit()
    QTest.touchEvent(window, device).release(0, scene_center(row), window).commit()
    QTest.qWait(40)
    assert window.property("opened") == "OPERATING"

# Switching back to an ordinary profile restores its approved sizes and placement.
window.setProperty("deck", False)
window.setProperty("pi", False)
for size, normal_height, relay_height, action_height in (
        ("small",112,146,60),("large",156,156,64)):
    preferences.setPreferredSize(size)
    for kind in ("TMCC","BPC2","ASC2","SENSOR","OPERATING"):
        row = row_for(kind)
        if kind != "SENSOR":
            assert row.height() == (relay_height if kind in ("BPC2","ASC2") else normal_height)
        associations = named(row,"accessoryAssociations")
        if kind == "SENSOR":
            expected_option = "Begin Run R➟L/End Run L➟R" if size == "large" else "Sensor Track 14"
            assert associations.property("text") == expected_option
            if size == "small":
                assert named(row,"accessoryStateSummary").property("text").startswith("R → L:")
        if kind in ("BPC2","ASC2"):
            actions = named(row,"accessoryQuickActions")
            assert actions.parentItem() != named(row,"accessoryIdentityRow")
            assert actions.property("spacing") == (24 if size == "large" else 12)
            for button in actions.childItems():
                if button.metaObject().indexOfSignal("clicked()") >= 0:
                    assert abs(button.height() - action_height) < 1
                    inside_row(button,row)
            edit = named(row,"accessoryEditButton")
            assert edit.property("text") == "✎" and edit.width() >= (64 if size == "large" else 70)
            first_action = next(item for item in descendants(actions) if item.property("action") == "ON")
            if size == "small":
                assert edit.width() > first_action.width(), "Enlarge Edit in the ordinary Mac layout too"
            else:
                assert edit.width() == 64 and first_action.width() >= 70
            inside_row(edit,row)
for size in ("small","large"):
    preferences.setPreferredSize(size)
    check_hold_feedback(device)
# Exercise delayed/coalesced feedback and stale release timers without hardware delivery.
row_for("ASC2")
window.setProperty("powerState",0)
QTest.qWait(30)
catalog = named(window.contentItem(),"accessoryCatalogPanel")
evaluate(catalog,'previewMomentary("ASC2", "old", true); previewMomentary("ASC2", "old", false)')
QTest.qWait(400)
evaluate(catalog,'previewMomentary("ASC2", "new", true)')
QTest.qWait(1250)
assert_power_preview(row_for("ASC2"),True)
evaluate(catalog,'previewMomentary("ASC2", "old", false)')
assert_power_preview(row_for("ASC2"),True)
evaluate(catalog,'previewMomentary("ASC2", "new", false)')
window.setProperty("powerState",1)
QTest.qWait(30)
assert_power_preview(row_for("ASC2"),False), "Late On feedback must not flash after release"
window.setProperty("powerState",0)
QTest.qWait(30)
assert evaluate(catalog,"Object.keys(momentaryPreviews).length") == 0
# A short hold can be coalesced into an unchanged Off report; its preview must expire.
evaluate(catalog,'previewMomentary("ASC2", "short", true); previewMomentary("ASC2", "short", false)')
QTest.qWait(1650)
assert evaluate(catalog,"Object.keys(momentaryPreviews).length") == 0
assert_power_preview(row_for("ASC2"),False)
window.close()
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["deck", "pi"])
def test_compact_accessory_rows_preserve_touch_targets_gestures_colors_and_mac_layout(profile):
    qml_directory = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    environment = dict(os.environ)
    environment.setdefault("QT_QPA_PLATFORM", "offscreen")
    result = subprocess.run(
        [sys.executable, "-c", DECK_ROSTER_CHILD, str(qml_directory), profile],
        env=environment,
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Error:" not in result.stderr, result.stderr
    assert "Binding loop" not in result.stderr, result.stderr
