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
                    pane.evaluate('window.changeScope("' + info_scope + '", false); window.engineCatalogVisible = false')
                    pane.evaluate('operatingCabView.selectControlPage(1); window.openStateInfo("' + info_scope + '", ' + str(address) + ', false, "", true)')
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
                    tabs_name = "accessoryFilterTabs" if scope == "ACCESSORY" else "switchFilterTabs" if scope == "SWITCH" else "routeFilterTabs"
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
                    check_roster_gaps(left, left.findChild(QObject, "engineRoster"), left.findChild(QObject, "engineFilterTabs"))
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
                    assert badge.height() == (52 if compact else 78)
                    assert badge.property("numberSize") == (24 if compact else 36)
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
                        tabs_name = "accessoryFilterTabs" if scope == "ACCESSORY" else "switchFilterTabs" if scope == "SWITCH" else "routeFilterTabs"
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
                assert not workspace.findChild(QObject, "activeEngineTrainBar").isVisible()
                assert workspace.findChild(QObject, "cabScopeBar").height() == 64
                sidebar = workspace.findChild(QObject, "deckTargetSidebar")
                sliders = workspace.findChild(QObject, "drivingSliders")
                controls = workspace.findChild(QObject, "operatingColumns")
                assert sidebar.isVisible() and sidebar.x() >= sliders.x() + sliders.width()
                assert controls.x() + controls.width() <= sliders.x()
                throttle = workspace.findChild(QObject, "targetSpeedThrottle")
                thumb = throttle.findChild(QObject, "throttleThumb")
                analog = workspace.findChild(QObject, "variableCabControl")
                assert throttle.height() > 300, "Deck throttles need usable drag travel"
                assert thumb.height() >= 44 and thumb.width() >= 70
                assert analog.findChild(QObject, "variableControlThumb").height() >= 44
                auxiliary = workspace.findChild(QObject, "auxiliaryGrid")
                assert auxiliary.y() + auxiliary.height() <= controls.height() + 1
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
                assert left.findChild(QObject, "deckTargetSidebar").isVisible() == expected_deck
                assert left.findChild(QObject, "activeEngineTrainBar").isVisible() != expected_deck
                assert left.findChild(QObject, "cabScopeBar").height() == (64 if expected_deck else 84)
                if not expected_deck:
                    assert left.findChild(QObject, "cabPageTabs").height() == 56
                    assert not left.findChild(QObject, "variableCabControl").property("fullWidthThumb")
            left.setProperty("previewProfile", "")
            left.setProperty("deckPane", True)
            selection = deck.left.controllers["selectedEngineController"]
            for address in range(2, 9):
                selection.selectEngine(address)
            QTest.qWait(30)
            target_list = left.findChild(QObject, "deckTargetList")
            assert target_list.property("overflow"), "Long target lists must remain scrollable"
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
            assert left.findChild(QObject, "deckTargetSidebar").isVisible()
            assert not left.findChild(QObject, "trainLinkedCarBar").isVisible()
            links = deck.left.controllers["trainLinkController"]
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
            QTest.qWait(430)
            assert scope_events[-1] == ("SWITCH", False)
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
            assert len(scope_events) == 3, "Shorter scope keys must preserve tap, double-tap, and hold"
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


# Keep native Qt application ownership and child-process diagnostics isolated for this scenario.
# noinspection DuplicatedCode
@pytest.mark.qt_gui
def test_deck_workspaces_and_profile_targets_are_independent() -> None:
    pytest.importorskip("PySide6")
    result = subprocess.run(
        [sys.executable, "-c", DECK_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
