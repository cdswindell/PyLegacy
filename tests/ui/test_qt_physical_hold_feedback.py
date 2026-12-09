"""Physical ASC2 Hold must visibly select the actual roster key."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Native Qt and protocol identifiers retain their API spelling.
# noinspection SpellCheckingInspection
PHYSICAL_HOLD = r"""
from unittest.mock import patch
from PySide6.QtTest import QTest
from pytrain.gui.controller.steam_deck_input import DeckAction
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Asc2Action, PdiCommand
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.protocol.constants import CommandScope
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, visual_named, wait_until

store = populate_deck_store()
config = Asc2Req(90, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=0)
PdiStateStore().register_pdi_device(config)
state = store.get_state(CommandScope.ACC,90)
assert state is not None
state.initialize(CommandScope.ACC,90)
state.update(config)
state.comp_data.road_name = "Physical Hold relay"

def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)

def checks(app,window,deck):
    deck._timer.stop()
    for size in ("small","large"):
        for target,pane in (("left",deck.left),("right",deck.right)):
            deck.focusPane(target)
            pane.evaluate('rowHeightPreferences.setPreferredSize("'+size+'"); '
                'window.changeScope("ACCESSORY",false); window.accessoryOperatingVisible=false; '
                'accessoryCatalog.showUnnamedAccessories=true; accessoryCatalog.clearSearch()')
            wait_until(lambda: any(row["kind"]=="ASC2" and any(a["key"]=="HOLD" for a in row["quickActions"])
                                   for row in pane.controllers["accessoryCatalogController"].rows))
            QTest.qWait(40)
            pane.evaluate('window.controllerNavigate(0,-1); window.controllerNavigate('
                'window.controllerRows.findIndex(row=>row.kind==="ASC2" && '
                'row.quickActions.some(action=>action.key==="HOLD")))')
            QTest.qWait(30)
            roster = visual_named(pane.workspace,"accessoryRoster")
            assert roster is not None
            row = roster.property("currentItem")
            assert row is not None
            hold = next(item for item in descendants(row)
                        if item.property("action")=="HOLD" and item.isVisible())
            face = hold.property("background")
            assert face is not None
            address = pane.input_state["row"]["primaryTmccId"]
            selected_key = pane.input_state["row"]["key"]
            position = roster.property("contentY")
            controller = pane.controllers["accessoryCatalogController"]
            assert not hold.property("selected") and not face.property("depressed")
            with patch.object(controller,"holdQuickAction") as deliver:
                deck._router.handle(DeckAction("bell","focused",1.,"pressed",1))
                QTest.qWait(35)
                deliver.assert_called_once_with(address,True)
                assert hold.property("feedbackPressed"), "The physical input must reach the visible key"
                assert hold.property("selected"), "Physical Hold must use the same selected face as touch Hold"
                assert face.property("selected") and face.property("depressed")
                assert pane.input_state["row"]["key"]==selected_key
                assert abs(roster.property("contentY")-position)<1
                # Release remains owned by the original pane after focus changes.
                deck.focusPane("right" if target=="left" else "left")
                deck._router.handle(DeckAction("bell","focused",0.,"released",1))
                QTest.qWait(35)
                assert deliver.call_count==2 and deliver.call_args.args==(address,False)
                assert not hold.property("feedbackPressed") and not hold.property("selected")
                assert not face.property("depressed") and not face.property("selected")
            deck._router.clear()

run_deck_checks(checks)
"""


@pytest.mark.qt_gui
def test_b_hold_selects_and_depresses_small_and_large_roster_keys_in_both_panes():
    result = run_native_program(PHYSICAL_HOLD)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
