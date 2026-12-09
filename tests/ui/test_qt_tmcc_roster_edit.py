"""Physical roster Edit opens TMCC Info through the real workspace input API."""

import json

import pytest

from pytrain.gui.controller.steam_deck_input import DEFAULT_PROFILE
from tests.ui.native_deck_support import run_native_program


# Native Qt identifiers keep their required spelling in the isolated scenario.
# noinspection SpellCheckingInspection
TMCC_EDIT_PROGRAM = r"""
import os
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest
from pytrain.gui.controller.control_labels import button_label
from pytrain.gui.controller.steam_deck_input import DeckAction
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, wait_until

populate_deck_store()

def checks(app, window, deck):
    deck._timer.stop()
    context = QQmlEngine.contextForObject(window)
    preferences = context.contextProperty("rowHeightPreferences")
    button = 12 if os.environ.get("CUSTOM_TMCC_EDIT") else 3
    groups = [group for section in deck.controlsGuide for column in section["columns"]
              for group in column["groups"] if group["title"] == "Accessory Roster"]
    assert len(groups) == 1
    assert any(row["control"] == button_label(button) and row["action"] == "Edit highlighted entry"
               for row in groups[0]["rows"]), "Help must describe the resolved Edit key"
    for side in ("left","right"):
        deck.focusPane(side)
        pane = deck.left if side == "left" else deck.right
        other = deck.right if side == "left" else deck.left
        for profile in ("deck","pi","pycab"):
            pane.workspace.setProperty("deckPane",False)
            pane.workspace.setProperty("previewProfile",profile)
            for size in ("small","large"):
                preferences.setPreferredSize(size)
                pane.evaluate('window.changeScope("ACCESSORY",false); '
                              'window.accessoryOperatingVisible=false; accessoryCatalog.typeFilter="TMCC"; '
                              'window.controllerNavigate(0,-1)')
                wait_until(lambda: pane.input_state.get("row",{}).get("kind") == "TMCC")
                selected = pane.input_state["row"]
                other_scope = other.workspace.property("activeScope")
                other_editor = other.workspace.property("stateInfoVisible")
                deck._router.handle(DeckAction("horn","focused",1,"pressed",button))
                deck._router.handle(DeckAction("horn","focused",0,"released",button))
                wait_until(lambda: pane.workspace.property("stateInfoVisible"),
                           "The physical Edit binding must open the highlighted TMCC accessory's Info")
                info = pane.controllers["stateInfoController"]
                wait_until(lambda: info.model.get("inlineIdentity") and
                           info.model.get("tmccId") == selected["primaryTmccId"])
                assert pane.workspace.property("stateInfoScope") == "ACC"
                assert pane.workspace.property("stateInfoFromTab")
                assert pane.workspace.property("activeAccessoryKey") == selected["key"]
                QTest.qWait(50)
                assert pane.workspace.property("stateInfoVisible"), "Keep the user on Info after opening it"
                assert other.workspace.property("activeScope") == other_scope
                assert other.workspace.property("stateInfoVisible") == other_editor
                pane.close_popup()
                assert not pane.workspace.property("stateInfoVisible")
                pane.evaluate('window.accessoryOperatingVisible=false')

run_deck_checks(checks,controller_profile=os.environ["TMCC_EDIT_PROFILE"])
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("custom", [False, True])
def test_physical_edit_opens_tmcc_info_in_each_pane_and_platform_preview(tmp_path, custom):
    pytest.importorskip("PySide6")
    profile = json.loads(DEFAULT_PROFILE.read_text())
    if custom:
        profile["ui"]["accessory_catalog"] = {"edit": ["button:12"]}
    path = tmp_path / "tmcc-edit.json"
    path.write_text(json.dumps(profile))
    result = run_native_program(
        TMCC_EDIT_PROGRAM,
        environment={"TMCC_EDIT_PROFILE": str(path), "CUSTOM_TMCC_EDIT": "1" if custom else ""},
        timeout=35,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr
