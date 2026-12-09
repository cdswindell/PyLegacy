"""Regression coverage for the single-window Qt Steam Deck frontend."""

from __future__ import annotations

import os
import subprocess
import sys
from unittest.mock import patch

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_cab, run_deck


def test_deck_platform_uses_two_pane_entrypoint() -> None:
    with (
        patch("pytrain.utils.host_info.is_steam_deck", return_value=True),
        patch("pytrain_ui.qt.app.run_deck", return_value=7) as launch,
    ):
        assert run_cab(CommandScope.ENGINE, 12, ["--test"]) == 7
    launch.assert_called_once_with(CommandScope.ENGINE, 12, ["--test"])


@pytest.mark.parametrize(("width", "height"), [(0, 800), (1280, 0), (-1, 800)])
def test_deck_rejects_invalid_window_dimensions(width: int, height: int) -> None:
    with pytest.raises(ValueError, match="dimensions must be positive"):
        run_deck(CommandScope.ENGINE, 1, width=width, height=height)


# Exercise real Qt component contexts and native input routing in a separate process:
# Qt owns a process-wide application and must not share it with unrelated UI tests.
# noinspection SpellCheckingInspection
DECK_CHILD = r"""
import sys
import traceback
from time import monotonic, sleep
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QPointF, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain.gui.controller.steam_deck_input import DeckAction
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_deck

store = ComponentStateStore.build()
for address in range(1, 9):
    state = store.get_state(CommandScope.ENGINE, address)
    state.initialize(CommandScope.ENGINE, address)
    state.comp_data.road_name = f"Deck engine {address}"
    state.comp_data.control_type = 1
    state.comp_data.engine_type = 0
train = store.get_state(CommandScope.TRAIN, 41)
train.initialize(CommandScope.TRAIN, 41)
train.comp_data.road_name = "Deck train"
train.comp_data.control_type = 1
train.comp_data.engine_type = 0
train.comp_data.consist_comps = [ConsistComponent(1, 1), ConsistComponent(8, 10)]
for roster_scope in (CommandScope.SWITCH, CommandScope.ROUTE, CommandScope.ACC):
    state = store.get_state(roster_scope, 12)
    state.initialize(roster_scope, 12)
    state.comp_data.road_name = "Deck roster target"
failures = []

def visual_named(parent, name):
    # ListView delegates belong to the visual tree, not the QObject ownership tree.
    if parent.objectName() == name:
        return parent
    for child in parent.childItems():
        found = visual_named(child, name)
        if found is not None:
            return found
    return None

def wait_until(predicate, message="Background Deck delivery did not complete"):
    deadline=monotonic()+3
    while not predicate() and monotonic()<deadline:
        QGuiApplication.processEvents()
        sleep(.002)
    assert predicate(), message

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            windows = [window for window in app.allWindows() if window.isVisible()]
            assert len(windows) == 1, "Steam Deck must use one native window"
            window = windows[0]
            assert (window.width(), window.height()) == (1280, 800)
            left = window.property("leftPane")
            right = window.property("rightPane")
            assert left is not right
            assert left.width() == right.width()
            assert left.width() < 640
            assert left.property("compactRosterTabs") and right.property("compactRosterTabs")
            # The controller is held by QML's host context, not by a cab.
            from PySide6.QtQml import QQmlEngine
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            assert deck.focusedPane == "right"
            # The Deck keeps search and sorting in a pane-sized popup and remembers edits on close.
            def click_control(control):
                point = control.mapToScene(control.boundingRect().center()).toPoint()
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
                QTest.qWait(50)

            def check_roster_gaps(workspace, roster, tabs):
                viewport = workspace.findChild(QObject, "cabPreviewViewport")
                scope_bar = workspace.findChild(QObject, "cabScopeBar")
                tabs_bottom = tabs.mapToItem(viewport, QPointF(0, tabs.height())).y()
                roster_top = roster.mapToItem(viewport, QPointF(0, 0)).y()
                roster_bottom = roster.mapToItem(viewport, QPointF(0, roster.height())).y()
                scope_top = scope_bar.mapToItem(viewport, QPointF(0, 0)).y()
                assert abs(roster_top - tabs_bottom - 5) <= 1, "Keep a five-pixel gap below the roster tabs"
                assert abs(scope_top - roster_bottom) <= 1, "Use the roster space down to the scope-button frame"

            def check_state_tiles(workspace):
                view = workspace.findChild(QObject, "operatingCabView")
                row = workspace.findChild(QObject, "cabStateTiles")
                tile = visual_named(row, "stateTile_Mom")
                base_height = 38 if view.property("compact") else 54
                if view.property("deckLayout"):
                    key = visual_named(workspace, "scopeButton-SWITCH")
                    viewport = workspace.findChild(QObject, "cabPreviewViewport")
                    bottom = row.mapToItem(viewport, QPointF(0, row.height())).y()
                    top = key.mapToItem(viewport, QPointF(0, 0)).y()
                    # The scope frame starts four pixels above its keys.
                    assert abs(top - bottom - 4) < 0.5
                    assert tile.height() == row.height()
                    assert tile.height() >= base_height, "Keep the enlarged tiles usable when controls need extra room"
                else:
                    assert tile.height() <= base_height, "Regular profiles must retain their existing tile height"

            for pane, workspace in ((deck.left, left), (deck.right, right)):
                workspace.setProperty("engineCatalogVisible", True)
                QTest.qWait(40)
                roster = workspace.findChild(QObject, "engineRoster")
                tools_key = workspace.findChild(QObject, "deckRosterSearchSortKey")
                tools = workspace.findChild(QObject, "deckRosterSearchSortPopup")
                search_controls = workspace.findChild(QObject, "engineRosterSearchControls")
                sort_controls = workspace.findChild(QObject, "engineRosterSortControls")
                assert tools_key.isVisible() and tools_key.height() == 72
                roster_layout = roster.parentItem()
                roster_root = roster_layout.parentItem()
                title = roster_root.findChild(QObject, "cabMenuTitleLabel")
                title_center = title.mapToItem(workspace, QPointF(title.width() / 2, 0)).x()
                assert abs(title_center - workspace.width() / 2) <= 1, "The roster title must stay centered in its pane"
                assert not search_controls.isVisible() and not sort_controls.isVisible()
                assert roster.height() >= 8 * 64 + 7 * 6, "Closed tools must leave eight complete rows"
                check_roster_gaps(workspace, roster, workspace.findChild(QObject, "engineFilterTabs"))
                deck._timer.stop()
                # Exercise the real router: each stick navigates its own roster without commands.
                pane.evaluate('window.controllerRoster.inputRoster.currentIndex = 0')
                deck._router.clear()
                target = "left" if pane is deck.left else "right"
                other = deck.right if pane is deck.left else deck.left
                other_index = other.evaluate('window.controllerRoster.inputRoster.currentIndex')
                deck._router.handle(DeckAction("throttle", target, -1.0, "changed"))
                deck._router.tick(100.0)
                deck._router.tick(100.25)
                QTest.qWait(20)
                assert pane.evaluate('window.controllerRoster.inputRoster.currentIndex') == 1
                assert other.evaluate('window.controllerRoster.inputRoster.currentIndex') == other_index
                assert pane.evaluate('window.controllerRoster.inputRoster.currentItem.controllerHighlighted')
                assert pane.evaluate('window.controllerRoster.inputRoster.currentItem.border.width') == 3
                deck._router.handle(DeckAction("throttle", target, 0.0, "changed"))
                deck._router.tick(100.5)
                assert pane.evaluate('window.controllerRoster.inputRoster.currentIndex') == 1
                deck._router.clear()
                deck._router.handle(DeckAction("dpad_up", target, 1.0, "pressed"))
                deck._router.handle(DeckAction("dpad_up", target, 0.0, "released"))
                QTest.qWait(20)
                assert pane.evaluate('window.controllerRoster.inputRoster.currentIndex') == 0
                assert pane.evaluate('window.controllerRoster.inputRoster.currentItem.controllerHighlighted')
                deck._timer.start()
                click_control(tools_key)
                assert tools.property("visible") and search_controls.isVisible() and sort_controls.isVisible()
                assert pane.list_scroll_panel is None, "Search/Sort must block analog roster navigation"
                popup_left = tools.property("contentItem").mapToScene(QPointF(0, 0)).x()
                pane_left = workspace.mapToScene(QPointF(0, 0)).x()
                assert pane_left <= popup_left < pane_left + workspace.width()
                assert tools.property("width") <= workspace.width()
                search_field = workspace.findChild(QObject, "engineRosterSearchField")
                search_field.forceActiveFocus()
                QTest.keyClick(window, Qt.Key_8)
                name_sort = next(item for item in sort_controls.childItems() if item.property("text") == "Name")
                click_control(name_sort)
                QTest.qWait(430)
                assert pane.evaluate('engineCatalog.sortMode') == "name"
                assert pane.evaluate('engineCatalog.filteredTargets().length') == 1
                done = tools.findChild(QObject, "deckRosterSearchSortDone")
                click_control(done)
                assert not tools.property("visible")
                filter_key = workspace.findChild(QObject, "deckRosterSearchFilter")
                clear_key = workspace.findChild(QObject, "deckRosterClearSearch")
                assert filter_key.isVisible() and filter_key.property("text") == "8"
                assert workspace.findChild(QObject, "deckRosterSortCaption").property("text") == "Name"
                click_control(filter_key)
                assert tools.property("visible")
                assert pane.evaluate('engineCatalog.searchText') == "8"
                search_field.setProperty("touchKeyboardEnabled", True)
                click_control(search_field)
                assert search_field.property("keyboardOpen"), "Deck search must retain its touch keyboard"
                assert tools.property("visible"), "The touch keyboard must not dismiss Search/Sort"
                pane.evaluate('engineCatalog.cancelTransientPanels()')
                assert not search_field.property("keyboardOpen")
                search_field.setProperty("touchKeyboardEnabled", False)
                click_control(filter_key)
                pane.evaluate('engineCatalog.openTmccKeypad()')
                QTest.qWait(30)
                assert tools.property("visible"), "The address keypad must not dismiss Search/Sort"
                pane.evaluate('engineCatalog.cancelTransientPanels()')
                assert not tools.property("visible")
                click_control(clear_key)
                assert not clear_key.isVisible() and pane.evaluate('engineCatalog.searchText') == ""
                assert not pane.evaluate('cabMenu.visible'), "The clear key must not activate the title menu"
                assert pane.evaluate('engineCatalog.sortMode') == "name", "Clearing search must retain sorting"
                click_control(tools_key)
                QTest.keyClick(window, Qt.Key_Escape)
                QTest.qWait(30)
                assert not tools.property("visible")
                click_control(tools_key)
                outside = roster.mapToScene(QPointF(roster.width() / 2, roster.height() - 10)).toPoint()
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, outside)
                QTest.qWait(30)
                assert not tools.property("visible") and workspace.property("engineCatalogVisible")
                pane.evaluate('engineCatalog.sortMode = "tmcc"')
                for info_scope, address in (("ENGINE", 1), ("TRAIN", 41)):
                    pane.evaluate(
                        'window.changeScope("' + info_scope + '", false); window.engineCatalogVisible = false'
                    )
                    pane.evaluate(
                        'operatingCabView.selectControlPage(1); window.openStateInfo("'
                        + info_scope
                        + '", '
                        + str(address)
                        + ', false, "", true)'
                    )
                    QTest.qWait(50)
                    info_view = workspace.findChild(QObject, "operatingCabView")
                    close_info = info_view.findChild(QObject, "closeStateInfoButton")
                    assert close_info.isVisible() and close_info.property("text") == "Close"
                    click_control(close_info)
                    assert not workspace.property("stateInfoVisible")
                    assert not workspace.property("engineCatalogVisible")
                    assert info_view.property("currentPageIndex") == 0, "Close must return to Controls on Deck"
                pane.evaluate('window.changeScope("TRAIN", false); window.engineCatalogVisible = true')
                QTest.qWait(40)
                click_control(tools_key)
                assert tools.property("visible") and pane.evaluate('engineCatalog.scope') == "TRAIN"
                pane.evaluate('window.changeScope("ENGINE", false)')
                assert not tools.property("visible"), "Scope navigation must close Search/Sort"
                workspace.setProperty("engineCatalogVisible", False)
            # Every roster uses the same key, search summary, and pane-sized popup on Deck.
            roster_scopes = (
                ("SWITCH", "switchOpsView", "deckSwitchRoster"),
                ("ROUTE", "routeOpsView", "deckRouteRoster"),
                ("ACCESSORY", "accessoryCatalog", "deckAccessoryRoster"),
            )
            for pane, workspace in ((deck.left, left), (deck.right, right)):
                for scope, view_name, prefix in roster_scopes:
                    pane.evaluate('window.changeScope("' + scope + '", false)')
                    QTest.qWait(50)
                    tools_key = workspace.findChild(QObject, prefix + "SearchSortKey")
                    tools = workspace.findChild(QObject, prefix + "SearchSortPopup")
                    search_controls = workspace.findChild(QObject, prefix + "SearchControls")
                    sort_controls = workspace.findChild(QObject, prefix + "SortControls")
                    roster_root = tools.property("parent")
                    title = roster_root.findChild(QObject, "cabMenuTitleLabel")
                    title_center = title.mapToItem(workspace, QPointF(title.width() / 2, 0)).x()
                    assert abs(title_center - workspace.width() / 2) <= 1, scope + " title must remain centered"
                    assert title.property("contentWidth") <= title.width() + 1
                    assert tools_key.isVisible() and not search_controls.isVisible() and not sort_controls.isVisible()
                    roster = roster_root.property("inputRoster")
                    pane.evaluate('window.controllerNavigate(0, -1)')
                    QTest.qWait(20)
                    assert pane.list_scroll_panel is pane
                    assert pane.evaluate('window.controllerRoster.inputRoster.currentItem.controllerHighlighted'), scope
                    assert pane.evaluate('window.controllerRoster.inputRoster.currentItem.border.width') == 3, scope
                    tabs_name = (
                        "accessoryFilterTabs"
                        if scope == "ACCESSORY"
                        else "switchFilterTabs"
                        if scope == "SWITCH"
                        else "routeFilterTabs"
                    )
                    check_roster_gaps(workspace, roster, roster_root.findChild(QObject, tabs_name))
                    click_control(tools_key)
                    assert tools.property("visible") and tools.property("width") <= workspace.width()
                    field = workspace.findChild(QObject, prefix + "SearchField")
                    field.forceActiveFocus()
                    QTest.keyClick(window, Qt.Key_1)
                    QTest.keyClick(window, Qt.Key_2)
                    assert pane.evaluate(view_name + '.rosterRows.length') == 1, scope
                    name_sort = next(item for item in sort_controls.childItems() if item.property("text") == "Name")
                    click_control(name_sort)
                    QTest.qWait(430)
                    click_control(tools.findChild(QObject, prefix + "SearchSortDone"))
                    assert not tools.property("visible")
                    assert workspace.findChild(QObject, prefix + "SortCaption").property("text") == "Name"
                    filter_key = workspace.findChild(QObject, prefix + "SearchFilter")
                    assert filter_key.isVisible() and filter_key.property("text") == "12"
                    click_control(filter_key)
                    pane.evaluate(view_name + '.openTmccKeypad()')
                    QTest.qWait(30)
                    assert tools.property("visible"), scope + " keypad must retain Search/Sort"
                    pane.evaluate(view_name + '.cancelTransientPanels()')
                    click_control(workspace.findChild(QObject, prefix + "ClearSearch"))
                    assert not filter_key.isVisible()
                    click_control(tools_key)
                    QTest.keyClick(window, Qt.Key_Escape)
                    QTest.qWait(30)
                    assert not tools.property("visible")
                pane.evaluate('window.changeScope("ENGINE", false)')
            deck.focusPane("right")
            for pane in (deck.left, deck.right):
                for roster_name in ("engineCatalog", "switchOpsView", "routeOpsView", "accessoryCatalog"):
                    assert pane.evaluate(roster_name + ".compactTabs"), "Both Deck panes must compact every roster"
            left.setProperty("engineCatalogVisible", True)
            left.setProperty("deckPane", False)
            assert not left.property("compactRosterTabs"), "Regular cab tabs must keep their original spacing"
            if left.property("previewControlsAvailable"):
                for profile, compact in (("deck", True), ("pi", False), ("pycab", False)):
                    left.setProperty("previewProfile", profile)
                    QTest.qWait(30)
                    check_roster_gaps(
                        left, left.findChild(QObject, "engineRoster"), left.findChild(QObject, "engineFilterTabs")
                    )
                    for roster_name in ("engineCatalog", "switchOpsView", "routeOpsView", "accessoryCatalog"):
                        assert deck.left.evaluate(roster_name + ".compactTabs") == compact
                    assert left.findChild(QObject, "deckRosterSearchSortKey").isVisible() == compact
                    assert left.findChild(QObject, "engineRosterSearchControls").isVisible() != compact
                    assert left.findChild(QObject, "engineRosterSortControls").isVisible() != compact
                    scope_face = visual_named(left, "scopeButtonFace-ENGINE")
                    assert scope_face.isVisible() and scope_face.property("beveled")
                    assert left.findChild(QObject, "cabScopeBar").height() == (64 if compact else 84)
                    roster = left.findChild(QObject, "engineRoster")
                    assert roster.property("spacing") == 6
                    row = next(item for item in roster.property("contentItem").childItems()
                               if item.objectName() == "engineRosterRow")
                    assert row.height() == (64 if compact else 94)
                    badge = row.findChild(QObject, "engineRosterIdBadge")
                    assert badge.height() == (58 if compact else 64)
                    assert badge.property("numberSize") == (20 if compact else 22)
                for scope, view_name, prefix in roster_scopes:
                    deck.left.evaluate('window.changeScope("' + scope + '", false)')
                    for profile, compact in (("deck", True), ("pi", False), ("pycab", False)):
                        left.setProperty("previewProfile", profile)
                        QTest.qWait(30)
                        assert left.findChild(QObject, prefix + "SearchSortKey").isVisible() == compact
                        assert left.findChild(QObject, prefix + "SearchControls").isVisible() != compact
                        assert left.findChild(QObject, prefix + "SortControls").isVisible() != compact
                        tools = left.findChild(QObject, prefix + "SearchSortPopup")
                        roster_root = tools.property("parent")
                        roster = roster_root.property("inputRoster")
                        tabs_name = (
                            "accessoryFilterTabs"
                            if scope == "ACCESSORY"
                            else "switchFilterTabs"
                            if scope == "SWITCH"
                            else "routeFilterTabs"
                        )
                        check_roster_gaps(left, roster, roster_root.findChild(QObject, tabs_name))
                deck.left.evaluate('window.changeScope("ENGINE", false)')
                left.setProperty("previewProfile", "")
            left.setProperty("deckPane", True)
            QTest.qWait(30)
            left.setProperty("engineCatalogVisible", False)
            assert deck.left.cab is not deck.right.cab
            assert deck.left.cab.selectAddress("ENGINE", 1)
            assert deck.right.cab.selectAddress("ENGINE", 2)
            left.setProperty("engineCatalogVisible", False)
            right.setProperty("engineCatalogVisible", False)
            assert deck.left.cab.tmccId == 1
            assert deck.right.cab.tmccId == 2
            for pane, workspace in ((deck.left, left), (deck.right, right)):
                view = workspace.findChild(QObject, "operatingCabView")
                assert view.property("deckLayout"), "Only Deck mode should enable the sidebar layout"
                check_state_tiles(workspace)
                assert not workspace.findChild(QObject, "activeEngineTrainBar").isVisible()
                assert workspace.findChild(QObject, "cabScopeBar").height() == 64
                sidebar = workspace.findChild(QObject, "deckTargetSidebar")
                sliders = workspace.findChild(QObject, "drivingSliders")
                controls = workspace.findChild(QObject, "operatingColumns")
                assert sidebar.isVisible() and sidebar.x() >= sliders.x() + sliders.width()
                assert sidebar.y() == sliders.y(), "Top-align Active with the throttle panel"
                assert controls.x() + controls.width() <= sliders.x()
                throttle = workspace.findChild(QObject, "targetSpeedThrottle")
                thumb = throttle.findChild(QObject, "throttleThumb")
                analog = workspace.findChild(QObject, "variableCabControl")
                assert throttle.height() > 300, "Deck throttles need usable drag travel"
                assert thumb.width() >= 70
                assert thumb.height() <= 59 * .75, "Deck throttle thumb must be at least 25% shorter"
                assert analog.findChild(QObject, "variableControlThumb").height() <= 58 * 0.75, (
                    "Deck secondary thumb must be at least 25% shorter"
                )
                auxiliary = workspace.findChild(QObject, "auxiliaryGrid")
                assert auxiliary.y() + auxiliary.height() <= controls.height() + 1
                aux_sizes = []
                def check_aux_labels(item):
                    if item.objectName() == "functionButtonAuxLabel" and item.isVisible():
                        button = item.parentItem()
                        while button is not None and not button.property("auxFace"):
                            button = button.parentItem()
                        assert button is not None
                        center = item.mapToItem(button,QPointF(item.width()/2,0)).x()
                        assert abs(center-button.width()/2) <= 0.5, "Center Aux text on the whole key"
                        aux_sizes.append(item.property("font").pointSizeF())
                        assert abs(aux_sizes[-1] - item.property("fittedBasePointSize") - 5) < 0.01
                        assert item.property("contentWidth") <= item.width()+1, (
                            item.property("text"),item.width(),item.property("contentWidth"))
                    for child in item.childItems():
                        check_aux_labels(child)
                QTest.qWait(30)  # Horizontal text fitting completes during the next scene polish.
                check_aux_labels(auxiliary)
                assert len(aux_sizes) == 3 and len(set(aux_sizes)) == 1, "All Aux labels must share one font size"
                # Verify the actual pointer path and signal, without sending a train command.
                committed = []
                throttle.valueCommitted.connect(committed.append)
                center = throttle.mapToScene(QPointF(throttle.width() / 2, throttle.height() / 2)).toPoint()
                end = throttle.mapToScene(QPointF(throttle.width() / 2, 10)).toPoint()
                QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, center)
                QTest.mouseMove(window, end, 30)
                QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end)
                assert committed and committed[-1] > 0
                throttle.valueCommitted.disconnect(committed.append)
            # Preview changes must restore the approved Pi/PyCab geometry.
            left.setProperty("deckPane", False)
            for profile in ("pi", "pycab", "deck") if left.property("previewControlsAvailable") else ("",):
                left.setProperty("previewProfile", profile)
                QTest.qWait(20)
                expected_deck = profile == "deck"
                assert left.property("steamDeckLayout") == expected_deck
                view = left.findChild(QObject, "operatingCabView")
                assert view.property("deckLayout") == expected_deck
                check_state_tiles(left)
                assert left.findChild(QObject, "deckTargetSidebar").isVisible() == expected_deck
                assert left.findChild(QObject, "activeEngineTrainBar").isVisible() != expected_deck
                assert left.findChild(QObject, "cabScopeBar").height() == (64 if expected_deck else 84)
                throttle = left.findChild(QObject, "targetSpeedThrottle")
                secondary = left.findChild(QObject, "variableCabControl")
                factor = .75 if expected_deck else 1
                base_throttle_height = round((74 if throttle.property("largeTouch") else 54) * .8)
                base_secondary_height = round((72 if secondary.property("largeTouch") else 46) * .8)
                assert throttle.findChild(QObject, "throttleThumb").height() == base_throttle_height * factor
                assert secondary.findChild(QObject, "variableControlThumb").height() == base_secondary_height * factor
                if not expected_deck:
                    assert left.findChild(QObject, "cabPageTabs").height() == 56
                    assert not left.findChild(QObject, "variableCabControl").property("fullWidthThumb")
            left.setProperty("previewProfile", "")
            left.setProperty("deckPane", True)
            selection = deck.left.controllers["selectedEngineController"]
            # Smaller Active cards fit more targets; seed enough to exercise overflow.
            for address in range(9, 17):
                extra = store.get_state(CommandScope.ENGINE, address)
                extra.initialize(CommandScope.ENGINE, address)
                extra.comp_data.road_name = f"Deck engine {address}"
                extra.comp_data.control_type = 1
                extra.comp_data.engine_type = 0
                selection.selectEngine(address)
            for address in range(2, 9):
                selection.selectEngine(address)
            wait_until(lambda: selection.count >= 10, "Newly discovered selections must enter the working set")
            QTest.qWait(30)
            target_list = left.findChild(QObject, "deckTargetList")
            assert target_list.property("overflow"), "Long target lists must remain scrollable"
            for target in target_list.property("contentItem").childItems():
                if not target.objectName().startswith("deckTarget-"):
                    continue
                name = visual_named(target, "activeTargetName")
                state = visual_named(target, "activeTargetState")
                assert 0 <= state.y() - name.y() - name.height() <= 3
                assert target.height() < 106, "Pack Active tile lines without shrinking the dismiss key"
                dismiss = visual_named(target, target.objectName().replace("deckTarget-", "deckDismiss-", 1))
                assert dismiss.width() == dismiss.height() == 44
            assert target_list.height() >= 4 * 106, "At least four complete target tiles should fit"
            target_list.setProperty("contentY", target_list.property("contentHeight") - target_list.height())
            assert target_list.property("contentY") > 0
            target_list.setProperty("contentY", 0)
            QTest.qWait(20)
            dismiss = visual_named(left, "deckDismiss-ENGINE-7")
            assert dismiss is not None, "The first active target must be available to dismiss"
            point = dismiss.mapToScene(dismiss.boundingRect().center()).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
            QTest.qWait(30)
            assert deck.left.cab.tmccId == 8, "Dismissing a target must not select its row"
            assert not any(row["tmccId"] == 7 for row in selection.selectedEngines)
            deck.left.evaluate('operatingCabView.sidebarTrainRequested(41)')
            QTest.qWait(30)
            assert left.property("activeScope") == "TRAIN" and deck.left.cab.tmccId == 41
            check_state_tiles(left)
            assert left.findChild(QObject, "deckTargetSidebar").isVisible()
            assert not left.findChild(QObject, "trainLinkedCarBar").isVisible()
            links = deck.left.controllers["trainLinkController"]
            wait_until(lambda: [row["tmccId"] for row in links.rows] == [8])
            assert [row["tmccId"] for row in links.rows] == [8]
            target_list.setProperty("contentY", target_list.property("contentHeight") - target_list.height())
            QTest.qWait(20)
            car = visual_named(left, "deckTarget-CAR-8")
            assert car is not None, "The linked-car tile must appear in the target column"
            point = car.mapToScene(car.boundingRect().center()).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
            QTest.qWait(30)
            assert links.selectedId == 8, "Train-linked cars must remain selectable from the Deck column"
            deck.left.evaluate('operatingCabView.sidebarEngineRequested(1)')
            assert left.property("activeScope") == "ENGINE" and deck.left.cab.tmccId == 1
            scope_bar = left.findChild(QObject, "cabScopeBar")
            scope_events = []
            scope_bar.scopePressed.connect(lambda scope, keypad: scope_events.append((scope, keypad)))
            switch_key = visual_named(left, "scopeButton-SWITCH")
            point = switch_key.mapToScene(switch_key.boundingRect().center()).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
            assert scope_events[-1] == ("SWITCH", False), "Deck scope switches on release without a tap-window delay"
            QTest.qWait(430)
            assert len(scope_events) == 1, "The tap timer must not repeat navigation"
            engine_key = visual_named(left, "scopeButton-ENGINE")
            first = engine_key.mapToScene(QPointF(10, engine_key.height() / 2)).toPoint()
            second = engine_key.mapToScene(QPointF(engine_key.width() - 10, engine_key.height() / 2)).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, first)
            QTest.qWait(20)
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, second)
            QTest.qWait(30)
            assert scope_events[-1] == ("ENGINE", True)
            deck.left.evaluate('engineCatalog.cancelTransientPanels()')
            QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, first)
            QTest.qWait(650)
            QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, first)
            assert scope_events[-1] == ("ENGINE", True)
            assert len(scope_events) == 4, "Immediate singles must retain double-tap and hold keypad gestures"
            deck.left.evaluate('engineCatalog.cancelTransientPanels()')
            left.setProperty("engineCatalogVisible", False)
            deck.left.evaluate('window.changeScope("SWITCH", false)')
            assert left.property("activeScope") == "SWITCH"
            assert right.property("activeScope") == "ENGINE"
            deck.left.evaluate('window.changeScope("ENGINE", false)')
            left.setProperty("engineCatalogVisible", False)
            deck.focusPane("left")
            assert left.property("inputActive")
            assert not right.property("inputActive")
            with patch.object(deck.left, "on_engine_command") as left_command, \
                 patch.object(deck.right, "on_engine_command") as right_command:
                deck._router.handle(DeckAction("bell", "focused", 1.0, "pressed"))
                left_command.assert_called_once()
                right_command.assert_not_called()
                deck.focusPane("right")
                deck._router.handle(DeckAction("bell", "focused", 1.0, "pressed"))
                right_command.assert_called_once()
            # Independent sticks retain their original pane targets.
            with patch.object(deck.left, "nudge_throttle", return_value=3) as left_nudge, \
                 patch.object(deck.right, "nudge_throttle", return_value=4) as right_nudge:
                deck._router.handle(DeckAction("throttle", "left", 1.0, "changed"))
                deck._router.handle(DeckAction("throttle", "right", 1.0, "changed"))
                deck._router.tick(10.0)
                deck._router.tick(10.1)
                left_nudge.assert_called_once()
                right_nudge.assert_called_once()
            # A focus change cancels an active repeat before resolving 'focused' again.
            with patch.object(deck.left, "on_engine_command") as left_command, \
                 patch.object(deck.right, "on_engine_command") as right_command:
                deck._router.handle(DeckAction("boost", "focused", 1.0, "pressed"))
                deck.focusPane("left")
                deck._router.tick(20.0)
                deck._router.tick(20.2)
                left_command.assert_not_called()
                assert right_command.call_count <= 1
            # Both panes have the same current widgets, while help blocks train commands.
            deck.showControls()
            QTest.qWait(30)
            assert deck.controlsVisible and deck.left.controls_visible
            with patch.object(deck.left, "on_engine_command") as command:
                deck._router.handle(DeckAction("bell", "focused", 1.0, "pressed"))
                command.assert_not_called()
            deck.closeControls()
            assert not deck.controlsVisible
            # Admin chords use the existing on-screen hold guard, including cancellation.
            deck.focusPane("right")
            deck.right.evaluate('window.manageVisible = true')
            QTest.qWait(50)
            admin = deck.right.controllers["managePyTrainController"]
            with patch.object(admin, "canRun", return_value=True), patch.object(admin, "run") as run:
                admin.changed.emit()
                QTest.qWait(30)
                deck.right.on_admin_command("QUIT", True)
                QTest.qWait(100)
                deck.right.on_admin_command("QUIT", False)
                run.assert_not_called()
                deck.right.on_admin_command("QUIT", True)
                disconnect = DeckAction("disconnect", "global", 0.0, "disconnected")
                with patch.object(deck._provider, "poll", return_value=[disconnect]):
                    deck.poll()
                QTest.qWait(100)
                run.assert_not_called()
                deck.right.on_admin_command("QUIT", True)
                QTest.qWait(3150)
                run.assert_called_once_with("QUIT", False)
                deck.right.on_admin_command("QUIT", False)
            deck.right.evaluate('window.manageVisible = false')
            deck.focusPane("left")
            deck.left.evaluate('window.changeScope("ACCESSORY", false)')
            assert right.property("activeScope") == "ENGINE"
            assert window.property("title") == "PyTrain — Accessories"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250, checks)
    return app

with patch("PySide6.QtGui.QGuiApplication", side_effect=factory), \
     patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()), \
     patch("pytrain.protocol.command_req.CommandReq.send"), \
     patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send"), \
     patch("pytrain.pdi.pdi_req.PdiReq.send"), \
     patch("pytrain_ui.qt.session.restore_engine", return_value=None), \
     patch("pytrain_ui.qt.session.save_engine"), \
     patch("pytrain_ui.qt.deck.SteamDeckInputProvider.start"), \
     patch("pytrain_ui.qt.deck.SteamDeckInputProvider.stop") as stop:
    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)
    stop.assert_called_once_with()
assert result == 0
sys.exit(1 if failures else 0)
"""


# Reuse hardware-isolated setup and teardown, with separate native scenarios for button behavior.
# noinspection SpellCheckingInspection
BUTTON_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.pdi.pdi_req import PdiReq
pdi_store = PdiStateStore()
for scope, packet in (
    (CommandScope.ACC, "d1461903190000000202020303010100000000000000000077df"),
    (CommandScope.IRDA, "d13232033200000005ffff64df"),
    (CommandScope.ACC, "d13e14031400000001197ddf"),
):
    request = PdiReq.from_bytes(bytes.fromhex(packet))
    pdi_store.register_pdi_device(request)
    store.get_state(scope, request.tmcc_id).update(request)
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import PdiCommand, Bpc2Action
power_config = Bpc2Req(60, PdiCommand.BPC2_SET, Bpc2Action.CONFIG, mode=2)
pdi_store.register_pdi_device(power_config)
store.get_state(CommandScope.ACC, 60).update(power_config)
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Asc2Action
relay_config = Asc2Req(90, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=0)
pdi_store.register_pdi_device(relay_config)
store.get_state(CommandScope.ACC,90).update(relay_config)
for address in (20, 25, 50, 60, 90):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.comp_data.road_name = "Accessory " + str(address)
store.get_state(CommandScope.ACC, 50)._parent = store.get_state(CommandScope.IRDA, 50)
# A held roster stick must have room to advance without local accessory configuration.
for address in range(70, 82):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.comp_data.road_name = "Navigation accessory " + str(address)

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from contextlib import ExitStack
            from types import SimpleNamespace
            from pytrain.gui.controller.steam_deck_input import SteamDeckInputProvider
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            for target, pane in (("left", deck.left), ("right", deck.right)):
                deck.focusPane(target)
                for scope, view in (("ENGINE", "engineCatalog"), ("TRAIN", "engineCatalog"),
                                    ("SWITCH", "switchOpsView"), ("ROUTE", "routeOpsView"),
                                    ("ACCESSORY", "accessoryCatalog")):
                    pane.evaluate(
                        'window.changeScope("'
                        + scope
                        + '", false); window.engineCatalogVisible = true; window.controllerNavigate(0, -1)'
                    )
                    QTest.qWait(30)
                    pane.evaluate(view + '.openSearchSort()')
                    QTest.qWait(30)
                    assert pane.popup_visible and not pane.catalog_visible, scope
                    before = pane.evaluate('window.controllerRoster.inputRoster.currentIndex')
                    with ExitStack() as mocks:
                        operations = [mocks.enter_context(patch.object(controller, name)) for controller, name in (
                            (pane.cab, "selectAddress"),
                            (pane.controllers["switchOpsController"], "operateSwitch"),
                            (pane.controllers["routeOpsController"], "fireRoute"),
                            (pane.controllers["accessoryCatalogController"], "quickAction"),
                            (pane.controllers["accessoryCatalogController"], "setSensorSequence"),
                        )]
                        for name, button in (
                            ("dpad_down", None),
                            ("dpad_right", None),
                            ("dpad_left", None),
                            ("sequence_control", 0),
                            ("horn", 3),
                            ("startup", None),
                            ("shutdown", None),
                        ):
                            deck._router.handle(DeckAction(name, target, 1.0, "pressed", button))
                            deck._router.handle(DeckAction(name, target, 0.0, "released", button))
                        pane.evaluate('window.controllerNavigate(1); window.controllerSelect()')
                        assert pane.evaluate('window.controllerRoster.inputRoster.currentIndex') == before, scope
                        assert pane.evaluate(view + '.searchSortOpen'), scope
                        for operation in operations:
                            operation.assert_not_called()
                    # X dismisses the nested address keypad, then its Search/Sort parent.
                    pane.evaluate(view + '.openTmccKeypad()')
                    QTest.qWait(20)
                    assert pane.popup_visible
                    for remaining in (True, False):
                        deck._router.handle(DeckAction("reset", target, 1.0, "pressed", 2))
                        deck._router.handle(DeckAction("reset", target, 0.0, "released", 2))
                        QTest.qWait(20)
                        assert pane.evaluate(view + '.searchSortOpen') == remaining, scope
                    assert not pane.popup_visible, scope
                    # A standalone address keypad is also modal and closes with X.
                    pane.evaluate(view + '.openTmccKeypad()')
                    assert pane.popup_visible and not pane.catalog_visible
                    deck._router.handle(DeckAction("reset", target, 1.0, "pressed", 2))
                    deck._router.handle(DeckAction("reset", target, 0.0, "released", 2))
                    assert not pane.popup_visible
                    pane.evaluate(view + '.openSearchSort()')
                    QTest.qWait(20)
                    field_name = (
                        "engineRosterSearchField"
                        if scope in ("ENGINE", "TRAIN")
                        else "deck"
                        + {"SWITCH": "Switch", "ROUTE": "Route", "ACCESSORY": "Accessory"}[scope]
                        + "RosterSearchField"
                    )
                    field = pane.workspace.findChild(QObject, field_name)
                    field.setProperty("touchKeyboardEnabled", True)
                    QTest.mouseClick(
                        window, Qt.LeftButton, Qt.NoModifier, field.mapToScene(field.boundingRect().center()).toPoint()
                    )
                    QTest.qWait(30)
                    assert field.property("keyboardOpen"), scope
                    deck._router.handle(DeckAction("reset", target, 1.0, "pressed", 2))
                    deck._router.handle(DeckAction("reset", target, 0.0, "released", 2))
                    assert not field.property("keyboardOpen") and pane.evaluate(view + '.searchSortOpen'), scope
                    deck._router.handle(DeckAction("reset", target, 1.0, "pressed", 2))
                    deck._router.handle(DeckAction("reset", target, 0.0, "released", 2))
                    assert not pane.popup_visible
                    deck._router.clear()
                # Menu opens the roster, then returns to the retained Engine or Train cab.
                for scope, address in (("ENGINE", 1), ("TRAIN", 41)):
                    assert pane.cab.selectAddress(scope, address)
                    pane.evaluate('window.changeScope("' + scope + '", false); window.engineCatalogVisible = false')
                    for visible in (True, False, True, False):
                        deck._router.handle(DeckAction("scope_catalog", target, 1.0, "pressed", 7))
                        assert pane.workspace.property("engineCatalogVisible") == visible
                        assert pane.cab.tmccId == address and pane.cab.scope == scope
                    pane.evaluate('cabMenu.open()')
                    assert pane.popup_visible
                    deck._router.handle(DeckAction("scope_catalog", target, 1.0, "pressed", 7))
                    assert pane.workspace.property("engineCatalogVisible") and not pane.popup_visible
                    deck._router.handle(DeckAction("scope_catalog", target, 1.0, "pressed", 7))
                    assert not pane.workspace.property("engineCatalogVisible")
                # Joystick Right stays inert in a roster; D-pad Right and A are the confirm keys.
                pane.evaluate('window.engineCatalogVisible = true; window.controllerNavigate(0, -1)')
                with patch.object(pane.cab, "selectAddress") as select:
                    deck._router.handle(DeckAction("direction", target, 1.0, "changed"))
                    deck._router.handle(DeckAction("direction", target, 0.0, "changed"))
                    select.assert_not_called()
                deck._router.clear()
                # Highlight changes must not cancel a held accessory-roster stick.
                pane.evaluate('window.changeScope("ACCESSORY", false); window.controllerNavigate(0, -1)')
                deck._router.clear()
                deck._tokens = None
                with (
                    patch.object(deck._provider, "poll", return_value=[]),
                    patch(
                        "pytrain_ui.qt.deck.time.monotonic", side_effect=[100.0 + 0.25 * index for index in range(9)]
                    ),
                ):
                    deck.poll()
                    deck._router.handle(DeckAction("throttle", target, -1.0, "changed"))
                    for _ in range(4):
                        deck.poll()
                    first = pane.evaluate("window.controllerRoster.inputRoster.currentIndex")
                    for _ in range(4):
                        deck.poll()
                    assert first > 0
                    assert pane.evaluate("window.controllerRoster.inputRoster.currentIndex") > first, (
                        scope, target, first, pane.evaluate("window.controllerRoster.inputRoster.count"))
                deck._router.clear()
                # The face keys operate the highlighted switch/route; sticks still navigate.
                for scope, controller_name, method in (("SWITCH", "switchOpsController", "operateSwitch"),
                                                        ("ROUTE", "routeOpsController", "fireRoute")):
                    pane.evaluate('window.changeScope("' + scope + '", false); window.controllerNavigate(0, -1)')
                    QTest.qWait(20)
                    with patch.object(pane.controllers[controller_name], method) as operate:
                        deck._router.handle(DeckAction("sequence_control", target, 1.0, "pressed", 0))
                        deck._router.handle(DeckAction("sequence_control", target, 0.0, "released", 0))
                        if scope == "SWITCH":
                            operate.assert_called_once_with(12, "THRU")
                        else:
                            operate.assert_called_once_with(12)
                        operate.reset_mock()
                        deck._router.handle(DeckAction("reset", target, 1.0, "pressed", 2))
                        deck._router.handle(DeckAction("reset", target, 0.0, "released", 2))
                        if scope == "SWITCH":
                            operate.assert_called_once_with(12, "OUT")
                        else:
                            operate.assert_not_called()
                        operate.reset_mock()
                        deck._router.handle(DeckAction("dpad_right", target, 1.0, "pressed"))
                        if scope == "SWITCH":
                            operate.assert_called_once_with(12, "THRU")
                        else:
                            operate.assert_called_once_with(12)
                    deck._router.clear()
                # Real LCS metadata supplies Sensor Track sequence options and initial state.
                pane.evaluate(
                    (
                        'window.changeScope("ACCESSORY", false); window.activeAccessoryKey = "irda:50"; '
                        'window.accessoryOperatingVisible = true'
                    )
                )
                QTest.qWait(40)
                assert pane.accessory["kind"] == "SENSOR"
                assert pane.accessory["sequence"] == 5
                sensor_list = visual_named(pane.workspace, "sensorSequenceList")
                with patch.object(pane.controllers["accessoryCatalogController"], "setSensorSequence") as write:
                    deck._router.handle(DeckAction("dpad_down", target, 1.0, "pressed"))
                    deck._router.handle(DeckAction("dpad_down", target, 0.0, "released"))
                    QTest.qWait(30)
                    assert sensor_list.property("currentIndex") == 6
                    assert visual_named(pane.workspace, "sensorSequence-6").property("selected")
                    write.assert_not_called()
                    deck._router.handle(DeckAction("sequence_control", target, 1.0, "pressed", 0))
                    write.assert_called_once_with("irda:50", 6)
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    pane.evaluate('window.accessoryOperatingVisible = true')
                    deck._router.handle(DeckAction("dpad_down", target, 1.0, "pressed"))
                    deck._router.handle(DeckAction("dpad_down", target, 1.0, "pressed"))
                    deck._router.handle(DeckAction("dpad_right", target, 1.0, "pressed"))
                    assert write.call_args.args == ("irda:50", 7)
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    pane.evaluate('window.accessoryOperatingVisible = true')
                    deck._router.handle(DeckAction("dpad_down", target, 1.0, "pressed"))
                    deck._router.handle(DeckAction("reset", target, 1.0, "pressed", 2))
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    assert write.call_count == 2, "Cancel must not undo an applied Sensor Track choice"
                    assert write.call_args.args == ("irda:50", 7)
                    count = write.call_count
                    deck._router.handle(DeckAction("reset", target, 1.0, "pressed", 2))
                    assert write.call_count == count, "Cancel never writes an earlier choice"
                    pane.on_sensor_track_step(1)
                    pane.evaluate('window.accessoryOperatingVisible = false')
                    assert pane.evaluate('window.controllerSensorChoice') == -1
                    pane.evaluate('window.accessoryOperatingVisible = true')
                    QTest.qWait(30)
                    assert pane.evaluate('window.controllerSensorApplied') == -1
                    assert sensor_list.property("currentIndex") == 5
                # Roster keys operate the highlighted relay without navigating to its device image.
                pane.evaluate('window.changeScope("ACCESSORY", false); window.accessoryOperatingVisible = false; '
                              'accessoryCatalog.showUnnamedAccessories = true; accessoryCatalog.clearSearch()')
                QTest.qWait(60)  # Complete the previous panel's queued roster-position restoration.
                relay_controller = pane.controllers["accessoryCatalogController"]
                for kind in ("BPC2", "ASC2"):
                    pane.evaluate('accessoryCatalog.typeFilter = "ALL"')
                    QTest.qWait(30)
                    pane.evaluate('window.controllerNavigate(0, -1); window.controllerNavigate('
                                  'window.controllerRows.findIndex(row => row.kind === "' + kind + '" && '
                                  'row.quickActions.some(action => action.key === "ON")))')
                    row = pane.input_state["row"]
                    assert row["kind"] == kind and pane.catalog_context == "relay_catalog", (kind,pane.input_state)
                    with patch.object(relay_controller,"quickAction") as operate, \
                         patch.object(relay_controller,"holdQuickAction") as hold:
                        for name, button, expected in (("sequence_control",0,"ON"),("reset",2,"OFF"),
                                                       ("dpad_right",None,"ON"),("dpad_left",None,"OFF")):
                            deck._router.handle(DeckAction(name,"focused",1.,"pressed",button))
                            deck._router.handle(DeckAction(name,"focused",0.,"released",button))
                            assert operate.call_args.args == (expected,row["primaryTmccId"],kind)
                            assert not pane.workspace.property("accessoryOperatingVisible")
                        deck._router.handle(DeckAction("bell","focused",1.,"pressed",1))
                        if kind == "ASC2":
                            hold.assert_called_once_with(row["primaryTmccId"],True)
                            assert pane.evaluate('accessoryCatalog.powerStateFor(' + repr(row["key"]) + ')') == "on"
                            other_target = "right" if target == "left" else "left"
                            deck.focusPane(other_target)
                        deck._router.handle(DeckAction("bell","focused",0.,"released",1))
                        if kind == "ASC2":
                            assert hold.call_args.args == (row["primaryTmccId"],False)
                            assert hold.call_count == 2
                        else:
                            hold.assert_not_called()
                        deck.focusPane(target)
                    deck._router.handle(DeckAction("horn","focused",1.,"pressed",3))
                    deck._router.handle(DeckAction("horn","focused",0.,"released",3))
                    assert pane.workspace.property("stateInfoVisible"), "Y opens the relay record editor"
                    deck._router.handle(DeckAction("reset","focused",1.,"pressed",2))
                    assert not pane.popup_visible
                pane.evaluate('accessoryCatalog.typeFilter = "ALL"')
                for scope in ("SWITCH","ROUTE"):
                    pane.evaluate('window.changeScope("' + scope + '", false); window.controllerNavigate(0, -1)')
                    with patch.object(pane.controllers["switchOpsController"],"operateSwitch") as throw, \
                         patch.object(pane.controllers["routeOpsController"],"fireRoute") as align:
                        deck._router.handle(DeckAction("horn","focused",1.,"pressed",3))
                        deck._router.handle(DeckAction("horn","focused",0.,"released",3))
                        assert pane.popup_visible, "Y opens the existing " + scope + " editor"
                        throw.assert_not_called()
                        align.assert_not_called()
                        deck._router.handle(DeckAction("reset","focused",1.,"pressed",2))
                        assert not pane.popup_visible
                pane.evaluate('window.changeScope("ACCESSORY", false); window.accessoryOperatingVisible = true')
                # Trigger timing uses the same real router callback as the physical provider.
                for kind in ("BPC2", "ASC2"):
                    rows = pane.controllers["accessoryCatalogController"].rows
                    assert any(row["kind"] == kind for row in rows), (kind, rows)
                    key = next(row["key"] for row in rows if row["kind"] == kind)
                    pane.workspace.setProperty("activeAccessoryKey", key)
                    QTest.qWait(20)
                    assert pane.trigger_commands_immediate
                    events = []
                    pygame = SimpleNamespace(
                        JOYAXISMOTION=1, JOYBUTTONDOWN=2, JOYBUTTONUP=3, JOYDEVICEADDED=4, JOYDEVICEREMOVED=5
                    )
                    pygame.event = SimpleNamespace(get=lambda: list(events))
                    provider = SteamDeckInputProvider(
                        deck._profile, pygame_module=pygame, fires_on_press=deck._router.fires_on_press
                    )
                    with patch.object(pane.controllers["accessoryCatalogController"], "quickAction") as operate:
                        for axis, expected in ((2, "OFF"), (5, "ON")):
                            events[:] = [SimpleNamespace(type=1, axis=axis, value=1.0)]
                            for action in provider.poll(): deck._router.handle(action)
                            assert operate.call_args.args[0] == expected
                            count = operate.call_count
                            events[:] = [SimpleNamespace(type=1, axis=axis, value=-1.0)]
                            for action in provider.poll(): deck._router.handle(action)
                            assert operate.call_count == count, "Release must not duplicate On/Off"
                relay_key = next(row["key"] for row in relay_controller.rows if row["kind"] == "ASC2" and
                                 any(action["key"] == "HOLD" for action in row["quickActions"]))
                pane.workspace.setProperty("activeAccessoryKey", relay_key)
                assert pane.accessory["kind"] == "ASC2"
                with patch.object(relay_controller,"holdQuickAction") as hold:
                    pane.on_asc2_momentary(True)
                    pane.on_asc2_momentary(False)
                    assert hold.call_count == 2, "Operating panels retain their momentary path"
                pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                assert not pane.trigger_commands_immediate, "Engine triggers retain short/long behavior"
                deck._router.clear()
            help_text = deck.controlsText
            for label in ("A:", "B:", "X:", "Y:", "L1:", "R1:", "L2:", "R2:", "R4:", "L4:", "R5:", "L5:",
                          "View:", "Menu:", "L3:", "R3:", "L1 + R1", "L3 + R3", "L1 + X", "L1 + Y", "L1 + B", "L1 + A",
                          "HALT", "Sensor Track", "BPC2/ASC2", "Rosters", "Up:", "Down:"):
                assert label in help_text, label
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


# Real touch events must scroll the actual Admin panel without starting a guarded command.
# noinspection SpellCheckingInspection
ADMIN_SCROLL_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtCore import QPoint
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            touch = QTest.createTouchDevice()
            for target, pane in (("left", deck.left), ("right", deck.right)):
                deck.focusPane(target)
                pane.workspace.setProperty("manageVisible", True)
                QTest.qWait(60)
                scroll = pane.workspace.findChild(QObject, "managePyTrainScroll")
                flick = scroll.property("contentItem")
                assert flick.property("contentHeight") > flick.height()
                hint = pane.workspace.findChild(QObject, "managePyTrainScrollHint")
                bar = pane.workspace.findChild(QObject, "managePyTrainScrollBar")
                close = pane.workspace.findChild(QObject, "managePyTrainCloseButton")
                assert hint.isVisible() and hint.property("text") == "More below ▼"
                assert bar.isVisible() and bar.width() == 14
                gap = close.mapToScene(QPointF(0,0)).y() - scroll.mapToScene(QPointF(0,scroll.height())).y()
                assert gap <= 40, "Use more of the former footer gap for scrolling"
                flick.setProperty("contentY", flick.property("contentHeight") - flick.height())
                QTest.qWait(30)
                assert hint.property("text") == "▲ More above"
                flick.setProperty("contentY", flick.property("contentHeight") / 3)
                QTest.qWait(30)
                assert hint.property("text") == "More below ▼", "Show one hint while mid-scroll"
                flick.setProperty("contentY", 0)
                admin = pane.controllers["managePyTrainController"]
                with patch.object(admin, "canRun", return_value=True), patch.object(admin, "run") as run:
                    admin.changed.emit()
                    QTest.qWait(20)
                    for use_touch, start_on_button in ((False, False), (False, True), (True, False), (True, True)):
                        flick.setProperty("contentY", 0)
                        QTest.qWait(30)
                        if start_on_button:
                            button = pane.workspace.findChild(QObject, "reloadDatabaseButton")
                            point = button.mapToScene(button.boundingRect().center()).toPoint()
                        else:
                            point = flick.mapToScene(QPointF(flick.width() / 2, flick.height() * .65)).toPoint()
                        if use_touch:
                            QTest.touchEvent(window, touch).press(0, point, window).commit()
                        else:
                            QTest.mousePress(window, Qt.LeftButton, pos=point)
                        QTest.qWait(20)
                        for distance in (25, 55, 90):
                            if use_touch:
                                QTest.touchEvent(window, touch).move(0, point - QPoint(0, distance), window).commit()
                            else:
                                QTest.mouseMove(window, point - QPoint(0, distance))
                            QTest.qWait(20)
                        if use_touch:
                            QTest.touchEvent(window, touch).release(0, point - QPoint(0, 90), window).commit()
                        else:
                            QTest.mouseRelease(window, Qt.LeftButton, pos=point - QPoint(0, 90))
                        QTest.qWait(200)
                        assert flick.property("contentY") > 20, (
                            target,
                            use_touch,
                            start_on_button,
                            flick.property("interactive"),
                            flick.height(),
                            flick.property("contentHeight"),
                        )
                        run.assert_not_called()
                    flick.setProperty("interactive", False)
                    flick.setProperty("interactive", True)
                    flick.setProperty("contentY", 0)
                    other = deck.right if target == "left" else deck.left
                    other_before = (
                        other.workspace.findChild(QObject, "managePyTrainScroll")
                        .property("contentItem")
                        .property("contentY")
                    )
                    deck._router.clear()
                    deck._router.handle(DeckAction("throttle", target, -1.0, "changed"))
                    deck._router.tick(100.0)
                    deck._router.tick(100.25)
                    assert flick.property("contentY") > 0, "The pane's vertical stick must scroll Admin"
                    assert (
                        other.workspace.findChild(QObject, "managePyTrainScroll")
                        .property("contentItem")
                        .property("contentY")
                        == other_before
                    )
                    deck._router.handle(DeckAction("throttle", target, 0.0, "changed"))
                    stopped = flick.property("contentY")
                    deck._router.tick(100.5)
                    assert flick.property("contentY") == stopped
                    deck._router.handle(DeckAction("throttle", target, 1.0, "changed"))
                    deck._router.tick(100.75)
                    assert flick.property("contentY") < stopped, "Reverse stick travel must scroll back up"
                    deck._router.handle(DeckAction("throttle", target, 0.0, "changed"))
                    flick.setProperty("contentY", 0)
                    deck._router.handle(DeckAction("quilling_horn", target, .2, "changed"))
                    deck._router.handle(DeckAction("quilling_horn", target, .5, "changed"))
                    assert flick.property("contentY") > 0, "The pane's trackpad must also scroll Admin"
                    stopped = flick.property("contentY")
                    deck._router.handle(DeckAction("quilling_horn", target, 0.0, "changed"))
                    assert flick.property("contentY") == stopped
                    run.assert_not_called()
                closed = []
                panel = pane.workspace.findChild(QObject, "managePyTrainPanel")
                panel.closeRequested.connect(lambda: closed.append(True))
                deck._router.handle(DeckAction("reset", target, 1.0, "pressed", 2))
                deck._router.handle(DeckAction("reset", target, 0.0, "released", 2))
                assert closed == [True], "Physical X must use the on-screen Close action"
                assert not pane.workspace.property("manageVisible")
                deck._router.clear()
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


# Compare real TMCC and Legacy ranges through the Qt display and router timing.
# noinspection SpellCheckingInspection
THROTTLE_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from pytrain.db.comp_data import encode_tmcc_speed
from pytrain.protocol.constants import LEGACY_CONTROL_TYPE
for address, legacy in ((1, False), (2, True)):
    state = store.get_state(CommandScope.ENGINE, address)
    state.comp_data.control_type = LEGACY_CONTROL_TYPE if legacy else 1
    state.comp_data.speed = encode_tmcc_speed(3, legacy)
    state.comp_data.target_speed = encode_tmcc_speed(180 if legacy else 25, legacy)
    state.comp_data.max_speed = 255
    state.comp_data.speed_limit = 255

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from types import SimpleNamespace
            from unittest.mock import PropertyMock
            from PySide6.QtQml import QQmlEngine
            from pytrain.gui.controller.steam_deck_input import ThrottleCommit
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            assert deck._profile.throttle_commit is ThrottleCommit.DWELL
            fractions = []
            for target, pane, address, maximum in (("left", deck.left, 1, 31), ("right", deck.right, 2, 199)):
                assert pane.cab.selectAddress("ENGINE", address)
                pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                QTest.qWait(30)
                assert pane.cab.speedMax == maximum
                pane.release()
                assert pane.workspace.findChild(QObject, "targetSpeedThrottle").property("value") == 3, (
                    "The Deck thumb follows current speed, not a stale target"
                )
                from pytrain.protocol.command_req import CommandReq
                from pytrain.protocol.multibyte.multibyte_constants import TMCC2EffectsControl
                from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
                if maximum == 199:
                    levels = (TMCC2EffectsControl.SMOKE_OFF, TMCC2EffectsControl.SMOKE_LOW,
                              TMCC2EffectsControl.SMOKE_MEDIUM, TMCC2EffectsControl.SMOKE_HIGH)
                    for index, level in enumerate(levels):
                        with patch.object(
                            type(store.get_state(CommandScope.ENGINE,address)), "smoke_level",
                            new_callable=PropertyMock, return_value=level
                        ):
                            from pytrain.db.state_changes import StateChange
                            pane.cab.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE,address)}))
                            wait_until(lambda: pane.throttle_state.smoke_level == level)
                            for direction, expected_level in (
                                ("dpad_right", levels[index + 1] if index < 3 else levels[1]),
                                ("dpad_left", levels[max(0, index - 1)]),
                            ):
                                with patch.object(CommandReq, "build") as build:
                                    deck._router.handle(DeckAction(direction, target, 1.0, "pressed"))
                                    deck._router.handle(DeckAction(direction, target, 0.0, "released"))
                                    wait_until(lambda: build.return_value.send.called)
                                    assert build.call_count == 1
                                    assert build.call_args.args[:2] == (expected_level, address)
                                    build.return_value.send.assert_called_once()
                else:
                    for direction, expected_command in (("dpad_right", TMCC1EngineCommandEnum.SMOKE_ON),
                                                         ("dpad_left", TMCC1EngineCommandEnum.SMOKE_OFF)):
                        with patch.object(CommandReq, "build") as build:
                            deck._router.handle(DeckAction(direction, target, 1.0, "pressed"))
                            deck._router.handle(DeckAction(direction, target, 0.0, "released"))
                            wait_until(lambda: build.return_value.send.called)
                            assert build.call_count == 1
                            assert build.call_args.args[:2] == (expected_command, address)
                            build.return_value.send.assert_called_once()

                deck._router.clear()
                throttle = pane.workspace.findChild(QObject, "targetSpeedThrottle")
                with patch.object(pane.cab, "setControllerTargetSpeed") as send:
                    deck._router.tick(0.0)
                    deck._router.handle(DeckAction("throttle", target, 1.0, "changed"))
                    positions = []
                    for index in range(1, 51):
                        deck._router.tick(index / 50)
                        positions.append(throttle.property("value"))
                    assert send.call_count >= 2, "Held joystick must retarget the ramp before release"
                    expected = min(maximum, 3 + 36)
                    assert abs(pane._pending_speed - expected) < .01
                    assert positions == sorted(positions) and len(set(positions)) > 3
                    assert all(0 <= after - before <= 1 for before, after in zip([3] + positions, positions)), (
                        "Joystick display must never skip speed units"
                    )
                    assert throttle.property("value") == round(expected)
                    fractions.append(pane._pending_speed)
                    deck._router.handle(DeckAction("throttle", target, 0.0, "changed"))
                    deck._router.tick(1.1)
                    assert send.call_args.args == (round(expected),)
                    assert throttle.property("value") == round(expected), (
                        "Release must not snap to stale database target"
                    )
                    # A second gesture uses the pending commit, not an old database target.
                    pane.nudge_throttle(3.6)
                    assert abs(pane._pending_speed - min(maximum, round(expected) + 1)) < .01
                    pane.release()
                    # A short tap on a TMCC target requests at most one extra unit.
                    if maximum == 31:
                        send.reset_mock()
                        deck._router.clear()
                        deck._router.tick(10.0)
                        deck._router.handle(DeckAction("throttle", target, 1.0, "changed"))
                        deck._router.tick(10.1)
                        deck._router.handle(DeckAction("throttle", target, 0.0, "changed"))
                        deck._router.tick(10.2)
                        send.assert_called_once_with(4)
                        assert throttle.property("value") == 4
                    pane.release()
                    # An in-progress local ramp supplies the next seed when present.
                    state = pane.throttle_state
                    with patch.object(state, "ramp", SimpleNamespace(is_active=True, requested_speed=12)):
                        position = pane.nudge_throttle(3.6)
                        assert abs(position - 13) < .01
                    pane.release()
                deck._router.clear()
            assert [round(value) for value in fractions] == [31, 39], (
                "Preserve the legacy 36-step-per-second profile rate"
            )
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


# Verify actual release packets, immediate reversal, ordinary All Stop routing, and compact labels.
# noinspection SpellCheckingInspection
RELEASE_STOP_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReq
real_ramp_send = RampSpeedReq.send
from pytrain.protocol.constants import LEGACY_CONTROL_TYPE
state = store.get_state(CommandScope.ENGINE, 3233)
state.initialize(CommandScope.ENGINE, 3233)
state.comp_data.road_name = "Release target regression"
state.comp_data.control_type = LEGACY_CONTROL_TYPE
state.comp_data.engine_type = 0
state.comp_data.speed = 3
state.comp_data.target_speed = 3
state.comp_data.max_speed = 255
state.comp_data.speed_limit = 255

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from types import SimpleNamespace
            from unittest.mock import PropertyMock
            from PySide6.QtQml import QQmlEngine
            from pytrain.protocol.command_req import CommandReq
            from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum
            from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.right
            assert pane.cab.selectAddress("ENGINE", 3233)
            pane.evaluate('window.engineCatalogVisible = false')
            QTest.qWait(40)
            sent = []
            def capture(request, *args, **kwargs):
                sent.append(request)
            from pytrain.protocol.sequence.speed_ramp import RampRegistry
            from pytrain.protocol.sequence.ramp_peer import RampPeer
            from contextlib import ExitStack
            peer = RampPeer("127.0.0.1", publisher=lambda request: None)
            registry = RampRegistry.build()
            original_ramp_to = registry.ramp_to
            targets = []
            def ramp_sender(command, address, data, scope):
                request = CommandReq.build(command, address, data, scope)
                sent.append(request)
                if command == TMCC2EngineCommandEnum.ABSOLUTE_SPEED:
                    state.update(request)
            def ramp_to(component, speed, **kwargs):
                targets.append(speed)
                return original_ramp_to(component, speed, sender=ramp_sender, peer=peer, delay_scale=.3)
            with ExitStack() as stack:
                stack.callback(peer.close)
                stack.enter_context(patch.object(CommandReq, "send", capture))
                stack.enter_context(patch.object(registry, "ramp_to", side_effect=ramp_to))
                stack.enter_context(patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send", real_ramp_send))
                stack.enter_context(patch("pytrain.pdi.base_req.BaseReq.do_update_field"))
                stack.enter_context(patch("pytrain.protocol.sequence.speed_ramp.Base3DbRefreshManager.flush"))
                stack.enter_context(patch("pytrain.protocol.sequence.speed_ramp.Base3DbRefreshManager.request_refresh"))
                stack.callback(lambda: registry.abort_all(reason="Deck regression cleanup"))
                deck._router.clear()
                deck._router.tick(0)
                deck._router.handle(DeckAction("throttle", "right", 1., "changed"))
                for index in range(1, 21): deck._router.tick(index / 50)
                assert pane.cab.controllerThrottleSpeed == 17
                wait_until(lambda: bool(targets))
                assert targets == [17], "Dwell must start a real ramp while the stick is held"
                QTest.qWait(100)
                assert state.speed > 3, "The locomotive must begin accelerating before release"
                deck._router.handle(DeckAction("throttle", "right", 0., "changed"))
                deck._router.tick(.42)
                assert targets[-1] == 17
                for _ in range(50):
                    if state.speed == 17: break
                    QTest.qWait(20)
                assert state.speed == 17, "Release must settle at 17, not an intermediate ramp step"
                assert any(request.command == TMCC2EngineCommandEnum.ABSOLUTE_SPEED
                           and request.address == 3233 and CommandReq.from_bytes(request.as_bytes).data == 17
                           for request in sent)
                # An immediate downward gesture starts at the last selection.
                deck._router.handle(DeckAction("throttle", "right", -1., "changed"))
                deck._router.tick(.44)
                assert pane.cab.controllerThrottleSpeed == 16
                deck._router.handle(DeckAction("throttle", "right", 0., "changed"))
                deck._router.tick(.46)
                wait_until(lambda: targets[-1] == 16)
                assert targets[-1] == 16
                for _ in range(50):
                    if state.speed == 16: break
                    QTest.qWait(20)
                assert state.speed == 16
                # Deceleration also begins while held and settles on the selected value.
                deck._router.tick(2.)
                deck._router.handle(DeckAction("throttle", "right", -1., "changed"))
                for index in range(1, 21): deck._router.tick(2. + index / 50)
                wait_until(lambda: targets[-1] == 2)
                assert targets[-1] == 2
                QTest.qWait(100)
                assert state.speed < 16
                deck._router.handle(DeckAction("throttle", "right", 0., "changed"))
                deck._router.tick(2.42)
                for _ in range(50):
                    if state.speed == 2: break
                    QTest.qWait(20)
                assert state.speed == 2
                # Direction changes must discard a held target before release.
                for command in ("FORWARD_DIRECTION", "REVERSE_DIRECTION"):
                    deck._router.handle(DeckAction("throttle", "right", 1., "changed"))
                    deck._router.tick(.48)
                    pane.cab.previewControllerThrottle(None)  # Feedback may have caught the displayed target.
                    subscription_generation = pane.cab._target_generation
                    pane.on_engine_command(command)
                    assert pane.cab._target_generation == subscription_generation, (
                        "Canceling a gesture must preserve the live state subscription"
                    )
                    before = len(targets)
                    deck._router.handle(DeckAction("throttle", "right", 0., "changed"))
                    deck._router.tick(.50)
                    assert len(targets) == before, "A cleared joystick must not submit its old target"
                # Caption and value must both stay inside the shortened thumb's inset.
                thumb = pane.workspace.findChild(QObject, "throttleThumb")
                inset = thumb.findChild(QObject, "throttleValueInset")
                caption = thumb.findChild(QObject, "throttleTargetCaption")
                value = thumb.findChild(QObject, "throttleTargetValue")
                QTest.qWait(40)
                caption_top = caption.mapToItem(inset, QPointF(0, 0)).y()
                value_top = value.mapToItem(inset, QPointF(0, 0)).y()
                assert 0 <= caption_top and caption_top + caption.height() <= value_top + .01
                assert value_top + value.height() <= inset.height()
                assert caption.property("contentHeight") <= caption.height() + .5
                assert value.property("contentHeight") <= value.height() + .5
                # ALL STOP uses the ordinary QML handler and sends the system HALT packet.
                stop = next(item for item in pane.workspace.findChildren(QObject, "allStopButton") if item.isVisible())
                point = stop.mapToScene(stop.boundingRect().center()).toPoint()
                before = sum(request.command == TMCC1HaltCommandEnum.HALT for request in sent)
                QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, point)
                assert stop.property("visualPressed")
                QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, point)
                assert not stop.property("visualPressed")
                wait_until(lambda: sum(request.command == TMCC1HaltCommandEnum.HALT for request in sent) == before + 1)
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


# Exercise modal controller navigation through real QML controls, isolated from layout I/O.
# noinspection SpellCheckingInspection
PANEL_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine, QQmlExpression
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            def command(name, target="right", button=None):
                deck._router.handle(DeckAction(name, target, 1., "pressed", button=button))
                deck._router.handle(DeckAction(name, target, 0., "released", button=button))
                QTest.qWait(20)
            for target, pane in (("left", deck.left), ("right", deck.right)):
                pane.evaluate(
                    (
                        'window.changeScope("ENGINE", false); window.engineCatalogVisible = false; '
                        'window.openStateInfo("ENGINE", 1, false)'
                    )
                )
                wait_until(lambda: bool(pane.controllers["stateInfoController"].model.get("identity")))
                editor = next(
                    item
                    for item in pane.workspace.findChildren(QObject, "stateInfoFieldEditor")
                    if item.parent().property("visible") or item.isVisible()
                )
                expression = QQmlExpression(QQmlEngine.contextForObject(editor), editor,
                    'openFor(root.record.identity.find(field => field.key === "type"))')
                expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                QTest.qWait(30)
                assert pane.chooser_visible
                before = pane.evaluate('window.controllerInfo.controllerChoiceVisible')
                assert before
                with patch.object(pane.controllers["stateInfoController"], "edit", return_value=True) as edit:
                    command("dpad_down", target)
                    command("sequence_control", target, 0)
                    edit.assert_called_once()
                    assert edit.call_args.args[0] == "type"
                assert not pane.chooser_visible
                expression.evaluate()
                command("dpad_left", target)
                assert not pane.chooser_visible, "Left must cancel the choice without closing Info"
                assert pane.evaluate('window.stateInfoVisible')
                pane.evaluate('window.closeStateInfo(); accessoryLcsConfig.open()')
                QTest.qWait(40)
                assert pane.lcs_config_visible
                command("dpad_down", target)
                assert pane.evaluate('window.controllerLcs.controllerHighlight !== null')
                command("dpad_right", target)
                assert pane.evaluate('window.controllerLcs.page') == 1
                focus = next(
                    item for item in pane.workspace.findChildren(QObject, "lcsControllerHighlight") if item.isVisible()
                )
                assert focus.width() > 0 and focus.height() > 0
                device = pane.evaluate('window.controllerLcs.controller.deviceKey')
                assert device
                previous_mode = pane.evaluate('window.controllerLcs.controller.modeKey')
                command("dpad_down", target)
                command("dpad_right", target)
                command("dpad_left", target)
                assert pane.evaluate('window.controllerLcs.controller.deviceKey') == device
                assert pane.evaluate('window.controllerLcs.controller.modeKey') == previous_mode
                # Analog input scrolls the LCS panel, never the retained engine.
                with patch.object(pane.cab, "setControllerTargetSpeed") as speed:
                    deck._router.handle(DeckAction("throttle", target, 1., "changed"))
                    deck._router.tick(1.)
                    deck._router.tick(1.2)
                    deck._router.handle(DeckAction("throttle", target, 0., "changed"))
                    deck._router.tick(1.3)
                    speed.assert_not_called()
                command("sequence_control", target, 0)
                assert pane.evaluate('window.controllerLcs.page') in (2, 3)
                command("bell", target, 1)
                assert pane.evaluate('window.controllerLcs.page') in (0, 1, 2)
                pane.evaluate(
                    (
                        'window.controllerLcs.close(); window.changeScope("ROUTE", false); '
                        'routeOpsView.openAddRoute(); routeOpsView.openRoutePicker()'
                    )
                )
                QTest.qWait(50)
                assert pane.route_picker is pane and pane.pad_ready
                command("dpad_down", target)
                assert pane.evaluate('routeOpsView.controllerPickerActive')
                candidates = next(
                    item for item in pane.workspace.findChildren(QObject, "routeCandidateList") if item.isVisible()
                )
                assert candidates.property("currentIndex") >= 0
                with patch.object(pane.controllers["routeOpsController"], "addRouteComponent", return_value="") as add:
                    command("sequence_control", target, 0)
                    add.assert_called_once()
                    assert add.call_args.args == ("SWITCH", 12)
                assert pane.route_picker is None, "Adding returns to the Route Builder"
                pane.evaluate('routeOpsView.openRoutePicker()')
                search = next(
                    item for item in pane.workspace.findChildren(QObject, "routeCandidateSearch") if item.isVisible()
                )
                search.setProperty("text", "xyz")
                command("bell", target, 1)
                assert pane.evaluate('routeOpsView.routeCandidateSearch') == "xyz"
                assert not pane.evaluate('routeOpsView.controllerPickerActive')
                command("dpad_left", target)
                assert pane.route_picker is None
                assert pane.evaluate('routeOpsView.activePanelTitle') == "Route Builder"
                pane.evaluate('routeOpsView.discardRouteBuilder()')
                deck.release()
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


# Exercise sustained real-time polling across completed ramps, delayed local releases,
# final settle, foreign takeover, and HALT. The publisher and sender never reach hardware.
# noinspection SpellCheckingInspection
SUSTAINED_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from contextlib import ExitStack
from threading import Event
import time
from pytrain.db.comp_data import encode_tmcc_speed
from pytrain.protocol.constants import LEGACY_CONTROL_TYPE
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReq
real_ramp_send = RampSpeedReq.send
for address, legacy in ((1, False), (2, True)):
    state = store.get_state(CommandScope.ENGINE, address)
    state.comp_data.control_type = LEGACY_CONTROL_TYPE if legacy else 1
    state.comp_data.speed = encode_tmcc_speed(3, legacy)
    state.comp_data.target_speed = encode_tmcc_speed(3, legacy)
    state.comp_data.max_speed = 255
    state.comp_data.speed_limit = 255

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            from pytrain.protocol.sequence.speed_ramp import RampRegistry
            from pytrain.protocol.sequence.ramp_peer import RampPeer, RampClaim
            from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
            from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            registry = RampRegistry.build()
            start_ramp = registry.ramp_to
            targets, packets = [], []
            startup_blocked, allow_startup = Event(), Event()
            stall_startup = False
            peer = RampPeer("127.0.0.1", publisher=lambda request: None)
            release_claim = peer._release_claim
            allow_release = Event()
            finished = Event()
            queue = []
            def delayed_release(session):
                if allow_release.is_set(): release_claim(session)
                else: finished.set()
            def sender(command, address, data, scope):
                request = CommandReq.build(command, address, data, scope)
                packets.append(request)
                if command in (TMCC1EngineCommandEnum.ABSOLUTE_SPEED, TMCC2EngineCommandEnum.ABSOLUTE_SPEED):
                    store.get_state(scope, address).update(request)
            def ramp_to(state, speed, **kwargs):
                if stall_startup:
                    startup_blocked.set()
                    assert allow_startup.wait(5), "The native probe must release stalled ramp startup"
                targets.append((state.tmcc_id, speed))
                return start_ramp(state, speed, sender=sender, peer=peer, delay_scale=.01)
            def poll_for(milliseconds):
                end = time.monotonic() + milliseconds / 1000
                while time.monotonic() < end:
                    deck.poll()
                    QTest.qWait(20)
            def poll_until(predicate):
                end = time.monotonic() + 3
                while not predicate() and time.monotonic() < end:
                    deck.poll()
                    QTest.qWait(20)
                assert predicate(), "The production ramp and claim release must complete"

            def stick(target, value):
                # Keep TMCC1 below its 31-step ceiling while testing further movement.
                # Legacy retains full input to cross the reported 19/50 freeze points.
                if target == "left":
                    value *= .3
                queue.append(DeckAction("throttle", target, value, "changed"))
                deck.poll()
            with ExitStack() as stack:
                stack.callback(peer.close)
                stack.callback(allow_release.set)
                stack.callback(allow_startup.set)
                stack.enter_context(patch.object(peer, "_release_claim", side_effect=delayed_release))
                stack.enter_context(patch.object(registry, "ramp_to", side_effect=ramp_to))
                stack.enter_context(patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send", real_ramp_send))
                stack.enter_context(patch("pytrain.pdi.base_req.BaseReq.do_update_field"))
                stack.enter_context(patch("pytrain.protocol.sequence.speed_ramp.Base3DbRefreshManager.request_refresh"))
                stack.enter_context(patch("pytrain.protocol.sequence.speed_ramp.Base3DbRefreshManager.flush"))
                stack.callback(lambda: registry.abort_all(reason="Sustained Deck regression cleanup"))
                stack.enter_context(
                    patch.object(deck._provider, "poll", side_effect=lambda: [queue.pop(0)] if queue else [])
                )
                for target, pane, address in (("left", deck.left, 1), ("right", deck.right, 2)):
                    assert pane.cab.selectAddress("ENGINE", address)
                    pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                    deck.release()
                    state = store.get_state(CommandScope.ENGINE,address)
                    allow_release.clear()
                    finished.clear()
                    stall_startup = True
                    startup_blocked.clear()
                    allow_startup.clear()
                    stick(target, 1.)
                    poll_for(500)
                    assert startup_blocked.wait(1)
                    first_selection = pane.cab.controllerThrottleSpeed
                    poll_for(650)
                    assert pane.cab.controllerThrottleSpeed > first_selection, (
                        "TARGET must move during blocked production ramp startup"
                    )
                    stick(target, 0.)
                    held_selection = pane.cab.controllerThrottleSpeed
                    poll_for(1700)
                    assert pane.cab.controllerThrottleSpeed == held_selection, (
                        "Final intent must remain visible beyond the old preview timeout during blocked startup"
                    )
                    assert pane.cab.controller_throttle_pending()
                    stick(target, -1.)
                    poll_for(200)
                    assert pane.cab.controllerThrottleSpeed < held_selection, (
                        "Reversal must remain responsive during startup"
                    )
                    stick(target, 0.)
                    stick(target, 1.)
                    poll_for(200)
                    stall_startup = False
                    allow_startup.set()
                    poll_for(1100)
                    assert finished.is_set(), "Force a completed local ramp whose release is still pending"
                    assert state.is_remote_ramping, "The unchanged core guard must remain locked until release"
                    assert not pane.throttle_remote_owner
                    assert pane._pending_speed is not None and target not in deck._router._blocked_throttles
                    if address == 2:
                        poll_for(1800)  # Cross both reported Legacy freeze points during one hold.
                    selected = pane.cab.controllerThrottleSpeed
                    assert selected > targets[-1][1], "Intent must advance beyond the completed ramp"
                    if address == 2:
                        assert selected > 50, "A sustained Legacy hold must continue beyond both 19 and 50"
                    before = len(targets)
                    stick(target, 0.)
                    assert len(targets) == before, "Do not send a new ramp through a pending claim"
                    assert pane.cab.controllerThrottleSpeed == selected
                    allow_release.set()
                    peer._work.set()
                    poll_until(lambda: state.speed == selected and state.ramp_claim is None)
                    assert state.speed == selected
                    assert any(request.address == address and request.data == selected
                               for request in packets if request.command in
                               (TMCC1EngineCommandEnum.ABSOLUTE_SPEED, TMCC2EngineCommandEnum.ABSOLUTE_SPEED))
                    # Repeated fast completions during deceleration must not latch out input.
                    stick(target, -1.)
                    poll_for(550)
                    assert pane._pending_speed is not None and target not in deck._router._blocked_throttles
                    lower = pane.cab.controllerThrottleSpeed
                    assert lower < selected
                    stick(target, 0.)
                    poll_until(lambda: state.speed == lower and state.ramp_claim is None)
                    assert state.speed == lower
                    # A genuinely foreign owner still cancels input until neutral/release.
                    foreign = RampClaim(state.scope, address, "127.0.0.2", 5110, 42)
                    state.update(foreign.request())
                    poll_until(lambda: pane.throttle_remote_owner)
                    assert pane.throttle_remote_owner
                    before = len(targets)
                    stick(target, 1.)
                    poll_for(100)
                    assert target in deck._router._blocked_throttles and len(targets) == before
                    state.update(foreign.request(release=True))
                    stick(target, .9)
                    poll_for(100)
                    assert len(targets) == before
                    stick(target, 0.)
                    # Explicit context exit still drops pending throttle delivery.
                    allow_release.clear()
                    finished.clear()
                    stick(target, 1.)
                    poll_for(800)
                    assert finished.is_set()
                    stick(target, 0.)
                    pane.release()
                    before = len(targets)
                    allow_release.set()
                    peer._work.set()
                    poll_for(200)
                    assert len(targets) == before
                    deck.release()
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


# Passenger cars have no drive throttle. Verify disabled appearance and actual touch
# rejection across all display profiles, then confirm engines still accept thumb drags.
# noinspection SpellCheckingInspection
DISABLED_THROTTLE_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from pytrain.protocol.constants import CAB1_CONTROL_TYPE, EngineType, LEGACY_CONTROL_TYPE
for address, control in ((8, LEGACY_CONTROL_TYPE), (9, CAB1_CONTROL_TYPE)):
    car = store.get_state(CommandScope.ENGINE, address)
    car.initialize(CommandScope.ENGINE, address)
    car.comp_data.engine_type = EngineType.PASSENGER_CAR
    car.comp_data.control_type = control

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            from PySide6.QtCore import QPoint
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.left
            pane.workspace.setProperty("deckPane", False)
            touch = QTest.createTouchDevice()
            for profile, address in ((profile, address) for profile in ("pi", "pycab", "deck") for address in (8, 9)):
                pane.workspace.setProperty("previewProfile", profile)
                assert pane.cab.selectAddress("ENGINE", address)
                pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                QTest.qWait(80)
                throttle = pane.workspace.findChild(QObject, "targetSpeedThrottle")
                thumb = throttle.findChild(QObject, "throttleThumb")
                assert pane.cab.isStandalonePassenger
                assert not throttle.isEnabled() and throttle.property("muted")
                assert thumb.property("muted") and throttle.opacity() < .5
                assert not pane.workspace.findChild(QObject, "speedStepUp").isEnabled()
                assert not pane.workspace.findChild(QObject, "speedStepDown").isEnabled()
                point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
                moved = point - QPoint(0, 80)
                with patch.object(pane.cab, "setSpeed") as speed:
                    QTest.touchEvent(window, touch).press(0, point, window).commit()
                    QTest.touchEvent(window, touch).move(0, moved, window).commit()
                    QTest.touchEvent(window, touch).release(0, moved, window).commit()
                    QTest.qWait(20)
                    assert not throttle.property("dragging")
                    speed.assert_not_called()
                assert pane.cab.selectAddress("ENGINE", 1)
                QTest.qWait(120)
                assert throttle.isEnabled() and not thumb.property("muted") and throttle.opacity() == 1
                point = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
                moved = point - QPoint(0, 80)
                with patch.object(pane.cab, "setSpeed") as speed:
                    QTest.touchEvent(window, touch).press(0, point, window).commit()
                    QTest.qWait(20)
                    QTest.touchEvent(window, touch).move(0, moved, window).commit()
                    QTest.qWait(20)
                    assert throttle.property("dragging")
                    QTest.touchEvent(window, touch).release(0, moved, window).commit()
                    speed.assert_called_once()
                    assert speed.call_args.args[0] > 0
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


# Deliberately hold a server acknowledgment while exercising real touchscreen controls.
# noinspection SpellCheckingInspection
RESPONSIVE_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event
from unittest.mock import PropertyMock
from time import monotonic
from pytrain_ui.qt.command_sender import QueuedCommandSender
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum, TMCC1HaltCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        sender = None
        reset_started, unblock, halted, bell = (Event() for _ in range(4))
        delivered = []
        try:
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.right
            sender = pane.cab.request_sender.__self__
            assert isinstance(sender, QueuedCommandSender), (
                "Production Deck startup must always install queued delivery"
            )
            pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
            QTest.qWait(80)
            reset = pane.workspace.findChild(QObject, "cabResetButton")
            assert reset.findChild(QObject, "cabButtonLabel") is None, "Reset must be a direct FunctionButton"
            assert reset.findChild(QObject, "functionButtonLabel") is not None
            stop = next(item for item in pane.workspace.findChildren(QObject, "allStopButton") if item.isVisible())
            reset_point = reset.mapToScene(reset.boundingRect().center()).toPoint()
            stop_point = stop.mapToScene(stop.boundingRect().center()).toPoint()
            touch = QTest.createTouchDevice()
            def slow_transport(request, *args, **kwargs):
                delivered.append(request.command)
                if request.command == TMCC1EngineCommandEnum.RESET:
                    reset_started.set()
                    assert unblock.wait(2)
                elif request.command == TMCC1HaltCommandEnum.HALT:
                    halted.set()
                elif request.command == TMCC1EngineCommandEnum.RING_BELL:
                    bell.set()
            with patch.object(CommandReq, "send", slow_transport):
                QTest.touchEvent(window, touch).press(0, reset_point, window).commit()
                assert reset_started.wait(1)
                assert reset.property("visualPressed")
                QTest.touchEvent(window, touch).release(0, reset_point, window).commit()
                assert not reset.property("visualPressed"), "Reset must release while its server reply is blocked"
                pane.cab.bell()
                pane.cab.smokeUp()
                QTest.touchEvent(window, touch).press(0, stop_point, window).commit()
                assert stop.property("visualPressed"), "ALL STOP must visibly depress through its ordinary handler"
                assert stop.findChild(QObject, "buttonBevel").property("depressed")
                assert halted.wait(1), "ALL STOP must bypass blocked ordinary transport"
                assert not bell.is_set(), "Ordinary commands must retain FIFO order behind Reset"
                assert not unblock.is_set()
                QTest.touchEvent(window, touch).release(0, stop_point, window).commit()
                assert not stop.property("visualPressed"), "ALL STOP must release without a flash delay"
                assert not stop.findChild(QObject, "buttonBevel").property("depressed")
                scope = visual_named(pane.workspace, "scopeButton-ROUTE")
                point = scope.mapToScene(scope.boundingRect().center()).toPoint()
                QTest.touchEvent(window, touch).press(0, point, window).commit()
                QTest.touchEvent(window, touch).release(0, point, window).commit()
                assert pane.evaluate("window.activeScope") == "ROUTE", (
                    "Scope navigation must finish on release, even during a blocked send"
                )
                unblock.set()
                QTest.qWait(80)
                assert halted.wait(1) and bell.is_set()
                assert delivered == [TMCC1EngineCommandEnum.RESET, TMCC1HaltCommandEnum.HALT,
                                     TMCC1EngineCommandEnum.RING_BELL, TMCC1EngineCommandEnum.SMOKE_ON]
            pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
            QTest.qWait(30)
            click_times = []
            reset.clicked.connect(lambda: click_times.append(monotonic()))
            assert reset.property("repeatWhileHeld") and reset.property("repeatInterval") == 100
            decorator = reset.findChild(QObject, "functionButtonGestureDecorator")
            assert decorator is not None and decorator.isVisible(), "Reset must display the shared repeat decoration"
            assert any(child.property("text") == "↻" and child.isVisible()
                       for child in decorator.children() if hasattr(child, "isVisible"))
            sent = []
            def capture_reset(request, **_kwargs):
                sent.append(request.command)
            with patch.object(CommandReq, "send", capture_reset):
                for engine_commands in (TMCC1EngineCommandEnum, TMCC2EngineCommandEnum):
                    with patch("pytrain_ui.adapters.commands.PyTrainCabCommandAdapter._enum_type",
                               new_callable=PropertyMock, return_value=engine_commands):
                        for profile in ("pi", "pycab", "deck"):
                            pane.workspace.setProperty("previewProfile", profile)
                            pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                            QTest.qWait(30)
                            reset_point = reset.mapToScene(reset.boundingRect().center()).toPoint()
                            for use_touch in (False, True):
                                click_times.clear()
                                sent.clear()
                                if use_touch:
                                    QTest.touchEvent(window, touch).press(0, reset_point, window).commit()
                                else:
                                    QTest.mousePress(window, Qt.LeftButton, pos=reset_point)
                                assert len(click_times) == 1, "Reset must invoke its first command immediately"
                                QTest.qWait(350)
                                if use_touch:
                                    QTest.touchEvent(window, touch).release(0, reset_point, window).commit()
                                else:
                                    QTest.mouseRelease(window, Qt.LeftButton, pos=reset_point)
                                assert 3 <= len(click_times) <= 4, (profile, use_touch, click_times)
                                intervals = [later - earlier for earlier, later in zip(click_times, click_times[1:])]
                                assert all(0.07 <= interval <= 0.16 for interval in intervals), intervals
                                released_count = len(click_times)
                                assert not reset.property("visualPressed")
                                QTest.qWait(150)
                                assert len(click_times) == released_count, (
                                    "Reset must stop repeating immediately after release"
                                )
                                wait_until(lambda: len(sent) == released_count)
                                assert sent == [engine_commands.RESET] + [engine_commands.RESET_ONLY] * (
                                    released_count - 1
                                ), sent
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            unblock.set()
            if sender is not None:
                sender.close()
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


# Exercise actual provider button edges through routing and the real three-second guard.
# noinspection SpellCheckingInspection
ADMIN_CHORD_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from types import SimpleNamespace
from pytrain.gui.controller.steam_deck_input import SteamDeckInputProvider

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            events = []
            def drain():
                batch = events[:]
                events.clear()
                return batch
            pygame = SimpleNamespace(JOYAXISMOTION=1, JOYBUTTONDOWN=2, JOYBUTTONUP=3,
                                     JOYHATMOTION=6, JOYDEVICEADDED=4, JOYDEVICEREMOVED=5,
                                     event=SimpleNamespace(get=drain))
            provider = SteamDeckInputProvider(deck._router.profile, pygame_module=pygame)
            def edge(button, pressed):
                events.append(SimpleNamespace(type=2 if pressed else 3, button=button))
                deck.poll()
            def press(button):
                edge(4, True)
                edge(button, True)
            def release(button):
                edge(button, False)
                edge(4, False)
            with patch.object(deck, "_provider", provider):
                for target, pane in (("left", deck.left), ("right", deck.right)):
                    deck.focusPane(target)
                    pane.evaluate('window.manageVisible = true')
                    deck.poll()
                    admin = pane.controllers["managePyTrainController"]
                    with patch.object(admin, "canRun", return_value=True), patch.object(admin, "run") as run, \
                         patch.object(pane.cab, "sendControllerCommand") as engine_command:
                        admin.changed.emit()
                        QTest.qWait(50)
                        for button, command in ((2, "QUIT"), (0, "SHUTDOWN"), (1, "REBOOT"), (3, "UPDATE")):
                            press(button)
                            QTest.qWait(60)
                            release(button)
                            run.assert_not_called()
                            press(button)
                            QTest.qWait(3100)
                            run.assert_called_once_with(command, False)
                            release(button)
                            run.reset_mock()
                        # Disconnect and panel exit must cancel a partially held chord.
                        press(0)
                        with patch.object(
                            provider, "poll", return_value=[DeckAction("disconnect", "global", 0.0, "disconnected")]
                        ):
                            deck.poll()
                        release(0)
                        press(1)
                        pane.evaluate('window.manageVisible = false')
                        deck.poll()
                        release(1)
                        QTest.qWait(100)
                        run.assert_not_called()
                        assert pane._admin_press is None
                        engine_command.assert_not_called()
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


# Keep All Stop accessible on every profile and outside Deck popup bounds.
# noinspection SpellCheckingInspection
ALL_STOP_POPUP_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            touch = QTest.createTouchDevice()
            sent = []
            with patch.object(CommandReq, "send", lambda request, **_kwargs: sent.append(request)):
                for target, pane in (("left", deck.left), ("right", deck.right)):
                    deck.focusPane(target)
                    pane.workspace.setProperty("deckPane", False)
                    for profile in ("pi", "pycab", "deck"):
                        pane.workspace.setProperty("previewProfile", profile)
                        for scope in ("ENGINE", "TRAIN", "SWITCH", "ACCESSORY", "ROUTE"):
                            pane.evaluate('window.changeScope("' + scope + '", false)')
                            if scope in ("ENGINE", "TRAIN"):
                                pane.cab.selectAddress(scope, 1 if scope == "ENGINE" else 41)
                                pane.evaluate('window.engineCatalogVisible = false')
                            QTest.qWait(30)
                            visible_stops = [
                                item
                                for item in pane.workspace.findChildren(QObject, "allStopButton")
                                if item.isVisible()
                            ]
                            assert len(visible_stops) == 1, (
                                target,
                                profile,
                                scope,
                                "Hidden pages must not leave active stop keys",
                            )
                            stop = visible_stops[0]
                            assert stop.isEnabled()
                            slot = stop.parent()
                            for corner in (QPointF(0, 0), QPointF(slot.width(), slot.height())):
                                expected = slot.mapToScene(corner)
                                actual = stop.mapToScene(corner)
                                assert abs(actual.x() - expected.x()) < 1 and abs(actual.y() - expected.y()) < 1, (
                                    profile,
                                    scope,
                                    expected,
                                    actual,
                                )
                            assert slot.width() == (106 if slot.property("compact") else 132)
                            assert slot.height() == (72 if slot.property("compact") else 88)
                            point = stop.mapToScene(stop.boundingRect().center()).toPoint()
                            for popup in ("cabMenu", "discardChanges"):
                                pane.evaluate(popup + '.open()')
                                QTest.qWait(60)
                                assert [item for item in pane.workspace.findChildren(QObject, "allStopButton")
                                        if item.isVisible()] == [stop], "Popups must not add another All Stop key"
                                if profile == "deck":
                                    name = "cabNavigationMenu" if popup == "cabMenu" else "discardChangesConfirmation"
                                    panel = pane.workspace.findChild(QObject, name)
                                    content = panel.property("contentItem")
                                    top = content.mapToScene(QPointF(0, -panel.property("topPadding"))).y()
                                    bottom = stop.mapToScene(QPointF(0, stop.height())).y()
                                    assert top >= bottom + 8, "Keep popup panels below the existing All Stop"
                                for use_touch in (False, True):
                                    before = len(sent)
                                    if use_touch:
                                        QTest.touchEvent(window, touch).press(0, point, window).commit()
                                    else:
                                        QTest.mousePress(window, Qt.LeftButton, pos=point)
                                    assert stop.property("visualPressed"), (profile, scope, popup, use_touch)
                                    if use_touch:
                                        QTest.touchEvent(window, touch).release(0, point, window).commit()
                                    else:
                                        QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                                    assert not stop.property("visualPressed")
                                    wait_until(lambda: len(sent) == before + 1)
                                    assert sent[-1].command == TMCC1HaltCommandEnum.HALT
                                    assert pane.evaluate(popup + ".visible"), (
                                        "All Stop must preserve an open editor or menu"
                                    )
                                pane.evaluate(popup + '.close()')
                            if profile == "deck" and scope in ("ENGINE", "TRAIN", "ACCESSORY"):
                                if scope in ("ENGINE", "TRAIN"):
                                    pane.workspace.setProperty("engineCatalogVisible", True)
                                QTest.qWait(40)
                                original = next(item for item in pane.workspace.findChildren(QObject, "allStopButton")
                                                if item.isVisible())
                                info_scope = "ACC" if scope == "ACCESSORY" else scope
                                address = 12 if scope == "ACCESSORY" else 41 if scope == "TRAIN" else 1
                                pane.evaluate('window.openStateInfo("'+info_scope+'",'+str(address)+',true)')
                                QTest.qWait(80)
                                shown = [item for item in pane.workspace.findChildren(QObject, "allStopButton")
                                         if item.isVisible()]
                                assert shown == [original], "Roster Info must reuse its originating All Stop"
                                assert original.isEnabled(), "Disabling a roster must never disable emergency halt"
                                body = pane.workspace.findChild(QObject,
                                    "accessoryInformationPanel" if scope == "ACCESSORY" else "operatingCabView")
                                assert body.mapToScene(QPointF(0,0)).y() >= original.mapToScene(
                                    QPointF(0,original.height())).y()
                                before = len(sent)
                                QTest.mouseClick(window, Qt.LeftButton,
                                    pos=original.mapToScene(original.boundingRect().center()).toPoint())
                                wait_until(lambda: len(sent) == before + 1)
                                assert sent[-1].command == TMCC1HaltCommandEnum.HALT
                                assert pane.workspace.property("stateInfoVisible")
                                pane.evaluate('window.closeStateInfo()')
                                if scope in ("ENGINE", "TRAIN"):
                                    pane.workspace.setProperty("engineCatalogVisible", False)
                                QTest.qWait(30)
                    pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                    pane.workspace.setProperty("deckPane", True)
                    pane.workspace.setProperty("previewProfile", "")
                    QTest.qWait(30)
                    stop = next(
                        item for item in pane.workspace.findChildren(QObject, "allStopButton") if item.isVisible()
                    )
                    point = stop.mapToScene(stop.boundingRect().center()).toPoint()
                    deck.showControls()
                    QTest.qWait(60)
                    help_panel = window.findChild(QObject, "deckControlsHelp")
                    content = help_panel.property("contentItem")
                    top = content.mapToScene(QPointF(0, -help_panel.property("topPadding"))).y()
                    for other in (deck.left, deck.right):
                        existing = next(item for item in other.workspace.findChildren(QObject, "allStopButton")
                                        if item.isVisible())
                        assert top >= existing.mapToScene(QPointF(0, existing.height())).y() + 8
                    before = len(sent)
                    QTest.mouseClick(window, Qt.LeftButton, pos=point)
                    wait_until(lambda: len(sent) == before + 1)
                    assert sent[-1].command == TMCC1HaltCommandEnum.HALT
                    assert deck.controlsVisible
                    deck.closeControls()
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


# Scope keys navigate on the first release on every profile, retaining keypad gestures.
# noinspection SpellCheckingInspection
SCOPE_NAVIGATION_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.left
            pane.workspace.setProperty("deckPane", False)
            bar = pane.workspace.findChild(QObject, "cabScopeBar")
            events = []
            bar.scopePressed.connect(lambda scope, keypad: events.append((scope, keypad)))
            touch = QTest.createTouchDevice()
            for profile in ("pi", "pycab", "deck"):
                pane.workspace.setProperty("previewProfile", profile)
                QTest.qWait(30)
                assert bar.height() == (64 if profile == "deck" else 84)
                for use_touch in (False, True):
                    pane.evaluate(
                        (
                            'engineCatalog.cancelTransientPanels(); window.changeScope("ENGINE", false); '
                            'window.engineCatalogVisible = false'
                        )
                    )
                    events.clear()
                    def press(point):
                        if use_touch:
                            QTest.touchEvent(window, touch).press(0, point, window).commit()
                        else:
                            QTest.mousePress(window, Qt.LeftButton, pos=point)
                    def release(point):
                        if use_touch:
                            QTest.touchEvent(window, touch).release(0, point, window).commit()
                        else:
                            QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                    for scope in ("SWITCH", "ROUTE"):
                        key = visual_named(pane.workspace, "scopeButton-" + scope)
                        point = key.mapToScene(key.boundingRect().center()).toPoint()
                        previous = pane.evaluate('window.activeScope')
                        press(point)
                        assert key.property("visualPressed"), "Scope keys must use the shared press feedback"
                        assert pane.evaluate('window.activeScope') == previous
                        release(point)
                        assert not key.property("visualPressed"), "Scope keys must release immediately"
                        assert pane.evaluate('window.activeScope') == scope, (profile, use_touch, scope)
                        assert events[-1] == (scope, False)
                    QTest.qWait(430)
                    assert len(events) == 2, "The double-tap timer must not repeat a completed scope switch"
                    key = visual_named(pane.workspace, "scopeButton-ENGINE")
                    first = key.mapToScene(QPointF(10, key.height() / 2)).toPoint()
                    second = key.mapToScene(QPointF(key.width() - 10, key.height() / 2)).toPoint()
                    press(first)
                    release(first)
                    QTest.qWait(20)
                    press(second)
                    release(second)
                    assert events[-2:] == [("ENGINE", False), ("ENGINE", True)]
                    pane.evaluate('engineCatalog.cancelTransientPanels()')
                    press(first)
                    QTest.qWait(650)
                    release(first)
                    assert events[-1] == ("ENGINE", True)
                    assert len(events) == 5, "Hold must open one keypad without a trailing single tap"
                    pane.evaluate('engineCatalog.cancelTransientPanels()')
                    events.clear()
                    for scope in ("SWITCH", "ROUTE", "SWITCH"):
                        key = visual_named(pane.workspace, "scopeButton-" + scope)
                        point = key.mapToScene(key.boundingRect().center()).toPoint()
                        press(point)
                        release(point)
                    assert events == [("SWITCH", False), ("ROUTE", False), ("SWITCH", False)], (
                        "Changing keys must cancel the previous key's double-tap window"
                    )
                    QTest.qWait(430)
                    assert len(events) == 3, "Canceled scope windows must not deliver stale taps"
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


# Keep native Qt application ownership and child-process diagnostics isolated for this scenario.
# noinspection DuplicatedCode
@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "scenario",
    [
        DECK_CHILD,
        BUTTON_CHILD,
        ADMIN_SCROLL_CHILD,
        THROTTLE_CHILD,
        RELEASE_STOP_CHILD,
        PANEL_CHILD,
        SUSTAINED_CHILD,
        DISABLED_THROTTLE_CHILD,
        RESPONSIVE_CHILD,
        ADMIN_CHORD_CHILD,
        ALL_STOP_POPUP_CHILD,
        SCOPE_NAVIGATION_CHILD,
    ],
    ids=[
        "workspaces",
        "buttons",
        "admin-scroll",
        "throttle",
        "release-stop",
        "panel-navigation",
        "sustained-throttle",
        "disabled-throttle",
        "responsive-keys",
        "admin-chords",
        "all-stop-popups",
        "scope-navigation",
    ],
)
def test_deck_workspaces_and_profile_targets_are_independent(scenario: str) -> None:
    pytest.importorskip("PySide6")
    result = subprocess.run(
        [sys.executable, "-c", scenario],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr


# Exercise real TCP waits, command dependencies, and state feedback; only the
# hardware-facing application setup is borrowed from the native Deck fixture.
# noinspection SpellCheckingInspection
TCP_FEEDBACK_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
import socketserver
from threading import Event, Thread
from PySide6.QtCore import QRect
from pytrain.comm.comm_buffer import CommBuffer, CommBufferProxy
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum as Engine
from pytrain_ui.qt.app import _run
from pytrain_ui.qt.command_sender import QueuedCommandSender
from pytrain_ui.qt.deck import QtDeckPane

real_send = CommandReq.send
mode = sys.argv[1]
started, unblock, timed_out, bell_received = (Event() for _ in range(4))
packets = []
# Seed a known direction so Reset changes speed, while its direction echo is redundant.
store(CommandReq.build(Engine.FORWARD_DIRECTION, 1))
store(CommandReq.build(Engine.ABSOLUTE_SPEED, 1, 7))

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        command = CommandReq.from_bytes(self.request.recv(1024))
        packets.append(command)
        store(command)
        if len(packets) == 1:
            started.set()
            if not unblock.wait(3):
                timed_out.set()
        if command.command == Engine.RING_BELL:
            bell_received.set()
        self.request.sendall(bytes((2, 16, 7)) + b"127.0.0.1")

server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
Thread(target=server.serve_forever, daemon=True).start()

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        sender = None
        try:
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            context = QQmlEngine.contextForObject(window)
            if mode == "deck":
                deck = context.contextProperty("deckController")
                deck._timer.stop()
                pane = deck.right
            else:
                pane = QtDeckPane({"cabController": context.contextProperty("cabController")})
                pane.workspace = window.property("workspace")
            sender = pane.cab.request_sender.__self__
            assert isinstance(sender, QueuedCommandSender), "Every Qt profile must keep transport off the GUI thread"
            pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
            QTest.qWait(150)
            assert pane.cab.speed == 7
            reset = visual_named(pane.workspace, "cabResetButton")
            bell = visual_named(pane.workspace, "actionControl_bell")
            updates, configurations = [], []
            pane.cab.stateChanged.connect(lambda: updates.append(pane.cab.speed))
            pane.cab.configurationChanged.connect(lambda: configurations.append(True))
            proxy = CommBufferProxy("127.0.0.1", server.server_address[1])
            touch = QTest.createTouchDevice()
            point = reset.mapToScene(reset.boundingRect().center()).toPoint()
            corner = reset.mapToScene(QPointF(0, 0)).toPoint()
            rectangle = QRect(corner.x(), corner.y(), round(reset.width()), round(reset.height()))
            with patch.object(CommandReq, "send", real_send), patch.object(CommBuffer, "build", return_value=proxy):
                QTest.touchEvent(window, touch).press(0, point, window).commit()
                assert started.wait(1)
                assert not timed_out.is_set(), "Reset's socket wait must not block the press handler"
                QTest.qWait(20)
                down = window.grabWindow().copy(rectangle)
                assert reset.property("visualPressed")
                QTest.touchEvent(window, touch).release(0, point, window).commit()
                QTest.qWait(30)
                up = window.grabWindow().copy(rectangle)
                assert not reset.property("visualPressed")
                assert not reset.findChild(QObject, "buttonBevel").property("depressed")
                assert not down.isNull() and not up.isNull() and down != up, "Reset must repaint before acknowledgment"
                assert not unblock.is_set() and not timed_out.is_set()
                assert visual_named(pane.workspace, "actionControl_bell") is bell, (
                    "Numeric feedback must retain action delegates"
                )
                bell_point = bell.mapToScene(bell.boundingRect().center()).toPoint()
                QTest.touchEvent(window, touch).press(0, bell_point, window).commit()
                QTest.touchEvent(window, touch).release(0, bell_point, window).commit()
                assert not bell_received.is_set(), "Bell must preserve normal command order behind Reset"
                unblock.set()
                for _ in range(100):
                    QTest.qWait(10)
                    if bell_received.is_set():
                        break
                assert bell_received.is_set()
                QTest.qWait(100)
                assert len(packets) >= 6, "The real Reset dependencies and Bell must all reach TCP"
                assert pane.cab.speed == 0 and "FORWARD" in pane.cab.direction
                assert updates == [0], (
                    "Reset's feedback burst must notify only its actual visible state change",
                    updates,
                )
                assert configurations == [], "Reset must not rebuild the engine's configuration and action models"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            unblock.set()
            if sender is not None:
                sender.close()
            app.quit()
    QTimer.singleShot(350, checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
    .replace(
        "result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)",
        'result = _run(CommandScope.ENGINE, 1, [], deck=(mode == "deck"), full_screen=False)',
    )
    .replace("    stop.assert_called_once_with()", '    if mode == "deck":\n        stop.assert_called_once_with()')
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["single", "deck"])
def test_reset_feedback_and_tcp_wait_do_not_block_release_or_rebuild_controls(mode: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", TCP_FEEDBACK_CHILD, mode],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
