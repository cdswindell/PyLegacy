"""Native checks for custom profile navigation and context-sensitive Deck help."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from pytrain.gui.controller.steam_deck_input import DEFAULT_PROFILE
from tests.ui.test_qt_deck import DECK_CHILD

# Reuse the real two-pane fixture and its isolated hardware boundaries. The assertions
# below exercise actual roster and popup QML rather than replacing navigation methods.
# noinspection SpellCheckingInspection
PROFILE_CHILD = (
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
            deck.focusPane("left")
            pane = deck.left
            pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = true')
            deck.right.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = true')
            wait_until(lambda: pane.evaluate('engineCatalog.inputRoster.count') >= 2)
            pane.evaluate('engineCatalog.inputRoster.currentIndex = 1')
            with patch.object(pane, "on_engine_command") as command:
                deck._router.handle(DeckAction("horn", "focused", 1, "pressed", 3))
                wait_until(lambda: not pane.input_state.get("catalog"))
                assert pane.cab.tmccId == 2
                assert deck.right.input_state.get("catalog"), "The other pane must retain its roster"
                command.assert_not_called()
            pane.evaluate('window.engineCatalogVisible = true')
            deck.showControls()
            assert deck.controlsContext == "Rosters"
            assert deck.controlsText.index("Rosters") < deck.controlsText.index("Sticks and triggers")
            assert "Y: Select highlighted entry" in deck.controlsText
            assert "R4: Close" in deck.controlsText
            deck._router.handle(DeckAction("reset", "focused", 1, "pressed", 2))
            assert deck.controlsVisible, "The former Close key must not close the guide"
            with patch.object(pane.cab, "halt") as halt:
                deck._router.handle(DeckAction("halt", "global", 1, "pressed"))
                halt.assert_called_once()
            scroll = window.findChild(QObject, "deckControlsScroll")
            scroll.setProperty("contentY", 200)
            deck._router.handle(DeckAction("volume_up", "focused", 1, "pressed", 16))
            assert not deck.controlsVisible
            pane.evaluate('engineCatalog.openTmccKeypad()')
            QTest.qWait(30)
            keypad = pane.workspace.findChild(QObject, "engineTmccKeypad")
            assert keypad.property("visible")
            deck._router.handle(DeckAction("volume_up", "focused", 1, "pressed", 16))
            assert not keypad.property("visible"), "Configured Close must dismiss the real keypad"
            pane.evaluate('window.engineCatalogVisible = false')
            deck.showControls()
            assert deck.controlsContext == "Engine / Train"
            QTest.qWait(30)
            assert scroll.property("contentY") == 0, "Each opening must start at the relevant section"
            deck.closeControls()
            # The two-column guide uses the whole window below both original halt keys.
            deck.focusPane("right")
            deck.right.evaluate('window.engineCatalogVisible = false')
            deck.showControls()
            QTest.qWait(90)
            guide = window.findChild(QObject, "deckControlsHelp")
            scroll = window.findChild(QObject, "deckControlsScroll")
            divider = window.findChild(QObject, "deckControlsDivider")
            left_column = visual_named(guide.property("contentItem"), "deckControlsColumn0")
            right_column = visual_named(guide.property("contentItem"), "deckControlsColumn1")
            hint = window.findChild(QObject, "deckControlsScrollHint")
            close = window.findChild(QObject, "deckControlsClose")
            import os
            if os.environ.get("PYTRAIN_GUIDE_SCREENSHOT"):
                window.grabWindow().save(os.environ["PYTRAIN_GUIDE_SCREENSHOT"])
            assert guide.property("width") >= window.width() - 24
            assert guide.property("sectionId") == "engine"
            tabs = window.findChild(QObject, "deckControlsTabs")
            assert not tabs.property("overflowing") and tabs.property("count") == 6
            tab_bar = window.findChild(QObject, "deckControlsTabScrollBar")
            assert not tab_bar.isVisible(), "Full-width tabs must not reserve a scrollbar"
            captions = [section["title"] for section in deck.controlsGuide]
            assert "Engines / Trains" in captions and "Switches / Routes" in captions
            assert abs(left_column.width() - right_column.width()) <= 1
            gap_left = left_column.mapToScene(QPointF(left_column.width(), 0)).x()
            gap_right = right_column.mapToScene(QPointF(0, 0)).x()
            divider_x = divider.mapToScene(QPointF(0, 0)).x()
            assert gap_left < divider_x < gap_right
            assert divider.width() <= 2 and divider.height() > 100 and divider.opacity() < .8
            for other in (deck.left, deck.right):
                stop = next(item for item in other.workspace.findChildren(QObject, "allStopButton") if item.isVisible())
                content_top = guide.property("contentItem").mapToScene(QPointF(0, -guide.property("topPadding"))).y()
                stop_bottom = stop.mapToScene(QPointF(0, stop.height())).y()
                assert content_top >= stop_bottom + 8
            assert "R4" in close.property("text") and "Close" in close.property("text")
            assert hint.property("text") == "More Below"
            maximum = scroll.property("contentHeight") - scroll.height()
            assert maximum > 100
            scroll.setProperty("contentY", maximum / 2)
            assert hint.property("text") == "More Below"
            scroll.setProperty("contentY", maximum / 3)
            assert hint.property("text") == "More Above"
            scroll.setProperty("contentY", maximum)
            assert hint.property("text") == "More Above"
            scroll.setProperty("contentY", 0)
            assert hint.property("text") == "More Below"
            # Real finger dragging scrolls text without changing pane focus or sending commands.
            touch = QTest.createTouchDevice()
            start = scroll.mapToScene(QPointF(scroll.width() * .25, scroll.height() * .8)).toPoint()
            end = scroll.mapToScene(QPointF(scroll.width() * .25, scroll.height() * .2)).toPoint()
            with (patch.object(deck.left, "on_engine_command") as left_command,
                  patch.object(deck.right, "on_engine_command") as right_command):
                QTest.touchEvent(window, touch).press(0, start, window).commit()
                for step in range(1, 9):
                    point = start + (end - start) * (step / 8)
                    QTest.touchEvent(window, touch).move(0, point, window).commit()
                    QTest.qWait(12)
                QTest.touchEvent(window, touch).release(0, end, window).commit()
                wait_until(lambda: scroll.property("contentY") > 30)
                left_command.assert_not_called()
                right_command.assert_not_called()
            assert deck.focusedPane == "right", "Reading a global guide must preserve focus"
            scroll.cancelFlick()
            category = visual_named(guide.property("contentItem"), "deckControlsCategory-rosters")
            QTest.mouseClick(window, Qt.LeftButton, pos=category.mapToScene(category.boundingRect().center()).toPoint())
            QTest.qWait(30)
            assert guide.property("sectionId") == "rosters" and scroll.property("contentY") == 0
            assert deck.focusedPane == "right"
            with patch.object(deck.left.cab, "halt") as left_halt, patch.object(deck.right.cab, "halt") as right_halt:
                for other in (deck.left, deck.right):
                    stop = next(item for item in other.workspace.findChildren(QObject, "allStopButton")
                                if item.isVisible())
                    QTest.mouseClick(window, Qt.LeftButton, pos=stop.mapToScene(stop.boundingRect().center()).toPoint())
                left_halt.assert_called_once()
                right_halt.assert_called_once()
            window.setWidth(960)
            window.setHeight(640)
            QTest.qWait(90)
            footer_bottom = close.mapToScene(QPointF(0, close.height())).y()
            assert footer_bottom <= window.height() - 8
            assert guide.property("width") <= window.width()
            assert tabs.property("overflowing"), "Narrow windows must allow horizontal tab scrolling"
            assert tab_bar.isVisible()
            tab_list = window.findChild(QObject, "deckControlsTabList")
            tab_list.setProperty("contentX", tab_list.property("contentWidth") - tab_list.width())
            assert tab_list.property("contentX") > 0
            window.setWidth(1280)
            window.setHeight(800)
            QTest.qWait(60)
            QTest.mouseClick(window, Qt.LeftButton, pos=close.mapToScene(close.boundingRect().center()).toPoint())
            assert not deck.controlsVisible
            # Admin supplies a discoverable touch entry and is retained after closing help.
            deck.right.evaluate('window.manageVisible = true')
            QTest.qWait(60)
            entry = deck.right.workspace.findChild(QObject, "managePyTrainControlsGuide")
            assert entry is not None and entry.isVisible()
            ancestor = entry.parentItem()
            while ancestor is not None:
                if ancestor.property("contentY") is not None:
                    center = entry.mapToItem(ancestor, entry.boundingRect().center()).y()
                    limit = max(0, ancestor.property("contentHeight") - ancestor.height())
                    position = ancestor.property("contentY") + center - ancestor.height() / 2
                    ancestor.setProperty("contentY", max(0, min(limit, position)))
                    break
                ancestor = ancestor.parentItem()
            QTest.mouseClick(window, Qt.LeftButton, pos=entry.mapToScene(entry.boundingRect().center()).toPoint())
            QTest.qWait(60)
            assert deck.controlsVisible and guide.property("sectionId") == "dialogs"
            assert deck.controlsContext == "Manage PyTrain"
            deck.closeControls()
            assert deck.right.workspace.property("manageVisible")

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


@pytest.mark.qt_gui
def test_custom_profile_drives_real_roster_popup_and_help(tmp_path):
    pytest.importorskip("PySide6")
    data = json.loads(DEFAULT_PROFILE.read_text())
    data["ui"] = {"popup": {"close": ["button:16"]}, "catalog": {"select": ["button:3"]}}
    profile_path = tmp_path / "deck-profile.json"
    profile_path.write_text(json.dumps(data))
    scenario = PROFILE_CHILD.replace(
        "full_screen=False)", f"full_screen=False, controller_profile={str(profile_path)!r})"
    )
    result = subprocess.run(
        [sys.executable, "-c", scenario],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
