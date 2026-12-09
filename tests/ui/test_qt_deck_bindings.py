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
            scroll = window.findChild(QObject, "deckControlsScroll").property("contentItem")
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
