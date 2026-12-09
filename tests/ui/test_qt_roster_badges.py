import os
import subprocess
import sys

import pytest

from tests.ui.test_qt_switch_filters import FILTER_CHILD


# Reuse the real hardware-free cab scene; Qt identifiers keep their API spelling.
# noinspection SpellCheckingInspection
BADGE_CHILD = (
    FILTER_CHILD[: FILTER_CHILD.index("def app_factory(argv):")]
    + r"""
from unittest.mock import PropertyMock
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QFontMetricsF
from pytrain.db.component_state import ComponentState

title = "W" * 32
# Exercise the presentation limit independently of Base memory serialization.
identity_patches = (
    patch.object(ComponentState,"road_name",new_callable=PropertyMock,return_value=title),
    patch.object(ComponentState,"road_number",new_callable=PropertyMock,return_value="9999"),
)
for identity_patch in identity_patches:
    identity_patch.start()
# Switch edits intentionally read CompData before a Base state refresh.
for switch in store.get_all(CommandScope.SWITCH):
    switch.comp_data.road_name = title
    switch.comp_data.road_number = "9999"

applications = []
def app_factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.property("activeScope") is not None)
            workspace = window.property("workspace")
            context = QQmlEngine.contextForObject(workspace.childItems()[0])
            preferences = context.engine().rootContext().contextProperty("rowHeightPreferences")

            def evaluate(source, target=workspace):
                expression = QQmlExpression(context,target,source)
                value = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return value[0] if isinstance(value,tuple) else value

            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)

            def inside(item, parent):
                top = item.mapToItem(parent,QPointF(0,0))
                bottom = item.mapToItem(parent,QPointF(item.width(),item.height()))
                assert top.x() >= 1 and top.y() >= 1, (item.objectName(),top)
                assert bottom.x() <= parent.width()-1 and bottom.y() <= parent.height()-1, (
                    item.objectName(),bottom,parent.width(),parent.height())

            before_commands = command_sender.call_count
            for profile,width,height in (("pi",720,1280),("pycab",720,1280),("deck",639,800)):
                window.resize(width,height+44)
                workspace.setProperty("previewProfile",profile)
                workspace.setProperty("previewWidth",width)
                workspace.setProperty("previewHeight",height)
                for scope,row_name,badge_name,title_name,roster_name in (
                    ("ENGINE","engineRosterRow","engineRosterIdBadge","engineRosterRoadName","engineRoster"),
                    ("TRAIN","engineRosterRow","engineRosterIdBadge","engineRosterRoadName","engineRoster"),
                    ("SWITCH","operationsRosterRow","operationsIdBadge","operationsRoadName","operationsRoster"),
                    ("ROUTE","operationsRosterRow","operationsIdBadge","operationsRoadName","operationsRoster"),
                    ("ACCESSORY","accessoryRosterRow-acc:8","accessoryIdBadge",
                     "accessoryRoadNameLabel","accessoryRoster"),
                ):
                    evaluate('window.changeScope("'+scope+'",false);window.engineCatalogVisible=true;'
                             'window.accessoryOperatingVisible=false')
                    if scope == "ACCESSORY":
                        evaluate('accessoryCatalog.typeFilter="TMCC"')
                    for size,index in (("small",0),("large",2)):
                        preferences.setPreferredSize(size)
                        QTest.qWait(60)
                        roster = next(item for item in descendants(workspace)
                                      if item.isVisible() and item.objectName()==roster_name)
                        expected_height = ((64 if profile=="deck" else 94) if scope in ("ENGINE","TRAIN")
                            else 156 if scope=="ACCESSORY" and size=="large"
                            else [62,86,112][index] if scope=="ACCESSORY" and profile in ("deck","pi")
                            else [112,140,168][index] if scope=="ACCESSORY"
                            else 156 if scope in ("SWITCH","ROUTE") and size=="large" else [76,104,132][index])
                        def matching_rows():
                            return [item for item in descendants(roster)
                                    if item.isVisible() and item.objectName()==row_name]
                        def row_ready(item):
                            badge = next((child for child in descendants(item)
                                          if child.objectName()==badge_name),None)
                            return (item.height()==expected_height and badge is not None and
                                    badge.width()>0 and badge.height()>0 and
                                    badge.mapToItem(item,QPointF(0,0)).x()>=1 and
                                    badge.mapToItem(item,QPointF(0,0)).y()>=1)
                        # Background captures may replace delegates before their child layout is polished.
                        roster.forceLayout()
                        wait_until(lambda: bool(matching_rows()) and all(row_ready(item) for item in matching_rows()))
                        rows = matching_rows()
                        assert rows, (profile,scope,size)
                        for row in rows:
                            assert row.height()==expected_height, (profile,scope,size,row.height())
                            badge = next(item for item in descendants(row) if item.objectName()==badge_name)
                            inside(badge,row)
                            labels = {item.objectName():item for item in descendants(badge)
                                      if item.objectName().startswith("rosterBadge")}
                            road = labels["rosterBadgeRoadNumber"]
                            category = labels["rosterBadgeCategory"]
                            tight = badge.height() < 60
                            large_operations = scope in ("SWITCH","ROUTE") and size=="large"
                            large_badge = large_operations or (scope=="ACCESSORY" and size=="large")
                            assert category.property("font").pixelSize()==(
                                15 if large_badge else 11 if tight else 12)
                            assert road.property("font").pixelSize()==(16 if large_badge else 12 if tight else 13)
                            assert labels["rosterBadgeId"].property("font").pixelSize()==(
                                33 if large_badge else 20 if tight else 22)
                            if large_badge:
                                assert badge.width()==68 and badge.height()==84
                            assert category.mapToItem(badge,QPointF(0,0)).y() >= 3, (
                                profile,scope,size,badge.height(),category.mapToItem(badge,QPointF(0,0)).y())
                            assert road.isVisible() and road.property("text")=="#9999", (
                                profile,scope,size,road.property("text"))
                            for label in labels.values():
                                inside(label,badge)
                                assert label.property("contentWidth") <= label.width()+1
                            visible_road_text = [item for item in descendants(row)
                                                 if item.isVisible() and item.property("text")=="#9999"]
                            assert visible_road_text==[road], "Road number belongs only inside the ID badge"
                            if scope in ("SWITCH","ROUTE","ACCESSORY"):
                                edit = next(item for item in descendants(row)
                                            if item.property("text")=="✎" and
                                            item.metaObject().indexOfSignal("clicked()")>=0)
                                assert edit.width()>=48 and edit.height()>=48
                                assert edit.property("font").pixelSize()==(36 if large_badge else 24)
                                inside(edit,row)
                                if scope=="ROUTE":
                                    align = next(item for item in descendants(row)
                                                 if item.property("text")=="Align" and
                                                 item.metaObject().indexOfSignal("clicked()")>=0)
                                    assert abs(edit.width()-align.width())<=0.5, (
                                        profile,size,edit.width(),align.width())
                                    assert align.width()>=48 and align.height()>=48
                                    inside(align,row)
                            name = next(item for item in descendants(row) if item.objectName()==title_name)
                            assert name.property("text")==title, "Keep the complete 32-character title"
                            if large_operations:
                                align = next(item for item in descendants(row)
                                             if item.property("text")==("Align" if scope=="ROUTE" else "Thru")
                                             and item.metaObject().indexOfSignal("clicked()")>=0)
                                status = next(item for item in descendants(row)
                                              if item.objectName()=="largeOperationsAlignment")
                                inside(status,row)
                                assert status.parentItem() is not badge, "Status belongs outside the badge"
                                badge_top = badge.mapToItem(row,QPointF(0,0))
                                status_top = status.mapToItem(row,QPointF(0,0))
                                name_top = name.mapToItem(row,QPointF(0,0))
                                align_top = align.mapToItem(row,QPointF(0,0))
                                edit_top = edit.mapToItem(row,QPointF(0,0))
                                assert abs(badge_top.x()-6)<=0.5, "Keep the badge flush left"
                                assert status_top.y()>=badge_top.y()+badge.height()+4
                                assert abs(status_top.x()+status.width()/2-badge_top.x()-badge.width()/2)<=0.5, (
                                    profile,status_top.x(),status.width(),badge_top.x(),badge.width())
                                assert status.property("contentWidth")<=status.width()+1
                                assert name.property("font").pixelSize()==36
                                assert name_top.x()>=badge_top.x()+badge.width()+12
                                assert abs(name_top.x()+name.width()-edit_top.x()-edit.width())<=0.5
                                inside(name,row)
                                flow = name.findChild(QObject,"wrappedRosterText")
                                assert flow is not None and not flow.property("truncated")
                                assert flow.property("contentHeight")<=name.height()+0.5
                                assert 22<=name.property("renderedPixelSize")<=36
                                assert flow.property("lineCount")>=2
                                source = '''(function() {
                                    let lines = [];
                                    const record = function(line) {
                                        lines.push({y:line.y,height:line.height,width:line.width});
                                    };
                                    lineLaidOut.connect(record);
                                    forceLayout();
                                    lineLaidOut.disconnect(record);
                                    return JSON.stringify(lines);
                                })()'''
                                for line in json.loads(evaluate(source,flow)):
                                    assert line["y"]+line["height"]<=name.height()+1
                                    if line["y"]+line["height"]+12>align_top.y()-name_top.y():
                                        assert line["width"]<=align_top.x()-name_top.x()-12+1
                                assert align.height()==edit.height()==64
                                assert abs(align.width()-108)<=0.5
                                expected_gap = 24 if scope=="ROUTE" else align.width()+48
                                assert abs(edit_top.x()-align_top.x()-align.width()-expected_gap)<=0.5
                                assert row.width()-edit_top.x()-edit.width()==10
                                assert status.property("text") in ("Aligned","Unset","Thru","Out","")
                                for sample in ("I-12- To Launch Pad 39A Apollo", "North Main to Passenger Terminal"):
                                    name.setProperty("text",sample)
                                    QTest.qWait(20)
                                    assert name.property("renderedPixelSize")==36, "Ordinary names retain Large type"
                                    font_metrics = QFontMetricsF(flow.property("font"))
                                    required_lines = 2 if font_metrics.horizontalAdvance(sample)>name.width() else 1
                                    assert flow.property("lineCount")>=required_lines
                                    assert not flow.property("truncated")
                                    assert flow.property("contentHeight")<=name.height()+0.5
                                name.setProperty("text",title)
                                QTest.qWait(20)
                            if large_badge:
                                assert not name.property("overflowing"), "Large names must wrap without animation"
                                if scope=="ACCESSORY":
                                    flow = name.findChild(QObject,"wrappedRosterText")
                                    assert flow is not None and not flow.property("truncated")
                                    assert name.property("contentHeight")<=name.height()+0.5
                                    assert 22<=name.property("renderedPixelSize")<=36
                            elif profile=="pi" and scope=="ACCESSORY" and not name.property("overflowing"):
                                assert name.childItems()[0].width()<=name.width(), (
                                    "A fitting title must be fully visible")
                            else:
                                assert name.property("overflowing"), (profile,scope,size,"Long titles must scroll")
                        # The existing small switch layout and compact badge must match the approved Pi preview.
                        if profile=="pi" and scope=="SWITCH" and size=="small":
                            badge = next(item for item in descendants(rows[0]) if item.objectName()==badge_name)
                            assert (badge.width(),badge.height())==(68,64)
                            assert labels["rosterBadgeCategory"].property("font").pixelSize()==12
                            assert labels["rosterBadgeId"].property("font").pixelSize()==22
                            assert road.property("font").pixelSize()==13
                    # Small accessory rows retain the existing title marquee.
                    if scope=="ACCESSORY":
                        preferences.setPreferredSize("small")
                        QTest.qWait(60)
                        rows = matching_rows()
                    # Narrow the Pi accessory viewport to exercise scrolling even when 32 characters fit at 720.
                    if profile=="pi" and scope=="ACCESSORY":
                        workspace.setProperty("previewWidth",639)
                        QTest.qWait(60)
                    # Check actual marquee travel after its initial pause, not just the overflow flag.
                    name = next(item for item in descendants(rows[0]) if item.objectName()==title_name)
                    if scope in ("SWITCH","ROUTE"):
                        flow = name.findChild(QObject,"wrappedRosterText")
                        start = flow.x()
                        QTest.qWait(1050)
                        assert flow.x()==start, "Large wrapped names must stay still"
                    else:
                        assert name.property("overflowing"), (profile,scope,"Narrow titles must scroll")
                        start = name.childItems()[0].x()
                        QTest.qWait(1050)
                        assert name.childItems()[0].x() < start, (profile,scope,"Marquee must move")
                    workspace.setProperty("previewWidth",width)
            assert command_sender.call_count==before_commands, "Presentation changes must not send commands"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            # Destroy the scene while its controllers and application still exist.
            window.close()
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
            app.exit(1 if failures else 0)
    QTimer.singleShot(200,checks)
    return app
"""
    + FILTER_CHILD[FILTER_CHILD.index('with (\n    patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_stacked_badges_and_wrapped_large_operations_preserve_other_roster_marquees():
    result = subprocess.run(
        [sys.executable, "-c", BADGE_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
