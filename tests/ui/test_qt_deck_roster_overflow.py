"""Audit real Deck roster geometry across fitting and overflowing result sets."""

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program


# Public Qt APIs and component object names retain their framework spelling.
# noinspection SpellCheckingInspection
ROSTER_OVERFLOW_CHILD = (
    DECK_SETUP
    + r"""
from tempfile import TemporaryDirectory
from PySide6.QtCore import QSettings
from PySide6.QtQml import QQmlEngine, QQmlExpression
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Asc2Action, PdiCommand
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore

preferences = TemporaryDirectory()
QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, preferences.name)
for scope in (CommandScope.ENGINE, CommandScope.TRAIN, CommandScope.SWITCH, CommandScope.ROUTE, CommandScope.ACC):
    for address in range(1, 21):
        state = store.get_state(scope, address)
        state.initialize(scope, address)
        state.comp_data.road_name = "Roster target " + str(address)
        if scope in (CommandScope.ENGINE, CommandScope.TRAIN):
            state.comp_data.control_type = 1
            state.comp_data.engine_type = 0

for address in (30, 31, 32):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.comp_data.road_name = "Relay port " + str(address)
packet = PdiReq.from_bytes(Asc2Req(30, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=0).as_bytes)
PdiStateStore().register_pdi_device(packet)
store.get_state(CommandScope.ACC, 30).update(packet)

def evaluate(item, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(item), item, source)
    result = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    return result[0] if isinstance(result, tuple) else result

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            for pane in (deck.left, deck.right):
                for scope in ("ENGINE", "TRAIN", "SWITCH", "ROUTE", "ACCESSORY"):
                    pane.evaluate('window.changeScope(' + repr(scope) + ', false); window.engineCatalogVisible = true')
                    panel = pane.evaluate("window.controllerRoster")
                    roster = panel.property("inputRoster")
                    bar = evaluate(roster, "ScrollBar.vertical")
                    for address in (0, 12, 0, 12):
                        panel.setProperty("directTmccId", address)
                        wait_until(lambda: roster.property("count") == 1 if address else roster.property("count") >= 20)
                        QTest.qWait(80)
                        overflow = roster.property("contentHeight") > roster.height() + .5
                        assert overflow == (address == 0), (scope, address, roster.property("contentHeight"))
                        expected = bar.width() + bar.property("gutterGap") if overflow else 0
                        assert bar.isVisible() == overflow, (scope, address, "unexpected scrollbar")
                        assert bar.property("gutterWidth") == expected, (scope, address, "stale gutter")
                        rows = [item for item in roster.property("contentItem").childItems()
                                if "RosterRow" in item.objectName()]
                        assert rows, scope
                        for row in rows:
                            assert abs(row.width() - (roster.width() - expected)) < .5, (scope, "clipped row")
                            if overflow:
                                assert row.x() + row.width() <= bar.x() - bar.property("gutterGap") + .5
                # Reproduce filtering to a short ASC2 tab after restoring a tile near the end.
                panel.setProperty("directTmccId", 0)
                catalog = pane.controllers["accessoryCatalogController"]
                key = next(row["key"] for row in catalog.rows
                           if row["kind"] == "ASC2" and row["primaryTmccId"] == 30)
                pane.evaluate("accessoryCatalog.restoreRosterPosition(" + repr(key) + ")")
                panel.setProperty("typeFilter", "ASC2")
                wait_until(lambda: roster.property("count") == 3)
                QTest.qWait(100)
                assert not bar.isVisible()
                assert bar.property("gutterWidth") == 0, "A fitting category must release the scrollbar gutter"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_RUN
)


@pytest.mark.qt_gui
def test_every_deck_roster_hides_unneeded_bars_and_keeps_rows_inside_the_viewport():
    result = run_native_program(ROSTER_OVERFLOW_CHILD, timeout=45)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "undefined behavior"):
        assert diagnostic not in result.stderr, result.stderr
