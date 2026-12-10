import os
import subprocess
import sys

import pytest

from tests.ui.test_qt_deck import DECK_CHILD


# The native fixture uses Qt API names and exact component identifiers.
# noinspection SpellCheckingInspection
ACCESSORY_NAVIGATION_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from types import SimpleNamespace
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QSignalSpy
from pytrain.gui.accessories.accessory_gui_catalog import AccessoryGuiCatalog
from pytrain.gui.accessories.accessory_registry import AccessoryRegistry
from pytrain.gui.accessories.configured_accessory import ConfiguredAccessory
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore

packet = PdiReq.from_bytes(bytes.fromhex("d1461a031a0000000202020303010100000000000000000075df"))
PdiStateStore().register_pdi_device(packet)
state = store.get_state(CommandScope.ACC, 26)
state.update(packet)
state.initialize(CommandScope.ACC, 26)
state.comp_data.road_name = "AMC2 Back navigation"

registry = AccessoryRegistry.get()
registry.bootstrap()
configured = ConfiguredAccessory(
    {"gui":"smoke", "tmcc_id":29, "instance_id":"back-test"}, registry, AccessoryGuiCatalog())
configured_patch = patch("pytrain_ui.qt.accessory_controller.ConfiguredAccessorySet.from_file",
                         return_value=SimpleNamespace(configured_all=lambda:[configured]))
configured_patch.start()

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()

            def press(name, button):
                deck._router.handle(DeckAction(name,"focused",1.,"pressed",button))
                deck._router.handle(DeckAction(name,"focused",0.,"released",button))
                QTest.qWait(50)

            for target, pane, other in (("left",deck.left,deck.right),("right",deck.right,deck.left)):
                deck.focusPane(target)
                pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                assert pane.cab.selectAddress("ENGINE",1)
                with patch.object(pane.cab,"sendControllerCommand") as engine_command:
                    press("bell",1)
                    assert engine_command.call_count == 1, "Engine B must retain Bell"
                pane.evaluate('window.changeScope("ACCESSORY", false)')
                controller = pane.controllers["accessoryCatalogController"]
                rows = controller.rows
                generic = next(row["key"] for row in rows if row["kind"] == "TMCC")
                motors = next(row["key"] for row in rows if row["kind"] == "AMC2")
                view = pane.evaluate("accessoryOperatingView")
                back = QSignalSpy(view.closeRequested)
                other_before = (other.workspace.property("activeScope"),
                                other.workspace.property("activeAccessoryKey"),
                                other.workspace.property("accessoryOperatingVisible"))

                def open_accessory(key):
                    pane.workspace.setProperty("activeAccessoryKey",key)
                    pane.workspace.setProperty("accessoryOperatingVisible",True)
                    QTest.qWait(40)

                with patch.object(controller,"tmccCommand") as accessory_command:
                    for key, tabs in (("configured:back-test",(0,1,2)),(generic,(0,)),(motors,(0,))):
                        for tab in tabs:
                            for close_name, close_button in (("scope_catalog",7),("bell",1),("reset",2)):
                                open_accessory(key)
                                view.setProperty("controllerTabIndex",tab)
                                if key == motors:
                                    for device_tab in (0, 1, 2):
                                        view.setProperty("deviceControlTabIndex", device_tab)
                                        before_motor_back = back.count()
                                        press("bell", 1)
                                        assert back.count() == before_motor_back + 1, "B must leave every AMC2 tab"
                                        assert not pane.workspace.property("accessoryOperatingVisible")
                                        open_accessory(key)
                                    view.setProperty("deviceControlTabIndex", 0)
                                before_back = back.count()
                                press("scope_catalog",7)
                                assert pane.evaluate("accessoryCatalog.optionsOpen"), "Menu must open Options"
                                assert not pane.workspace.property("accessoryOperatingVisible")
                                press(close_name,close_button)
                                assert not pane.evaluate("accessoryCatalog.optionsOpen")
                                assert pane.workspace.property("accessoryOperatingVisible"), "Restore controls"
                                assert pane.workspace.property("activeAccessoryKey") == key
                                assert view.property("controllerTabIndex") == tab, "Restore the previous accessory tab"
                                assert back.count() == before_back, "Closing Options must not press accessory Back"
                                press("bell",1)
                                assert back.count() == before_back+1, "B must invoke the visible Back action"
                                assert not pane.workspace.property("accessoryOperatingVisible")
                        open_accessory(key)
                        press("scope_catalog",7)
                        close = pane.workspace.findChild(QObject,"accessoryOptionsCloseButton")
                        assert close is not None and close.isVisible()
                        QTest.mouseClick(window,Qt.LeftButton,pos=close.mapToScene(close.boundingRect().center()).toPoint())
                        QTest.qWait(50)
                        assert pane.workspace.property("accessoryOperatingVisible")

                    # TMCC Info uses a shared information panel, which Options must also restore.
                    open_accessory(generic)
                    pane.evaluate('window.openStateInfo("ACC", window.activeAccessory.tmccId, false, "TMCC", true)')
                    assert pane.workspace.property("stateInfoVisible")
                    press("scope_catalog",7)
                    assert pane.evaluate("accessoryCatalog.optionsOpen")
                    assert not pane.workspace.property("stateInfoVisible")
                    press("bell",1)
                    assert pane.workspace.property("stateInfoVisible") and pane.workspace.property("stateInfoFromTab")
                    assert pane.workspace.property("activeAccessoryKey") == generic
                    press("bell",1)
                    assert not pane.workspace.property("stateInfoVisible")
                    assert not pane.workspace.property("accessoryOperatingVisible")

                    # A roster-origin Options panel must return to the roster, without a stale accessory target.
                    press("scope_catalog",7)
                    assert pane.evaluate("accessoryCatalog.optionsOpen")
                    press("bell",1)
                    assert not pane.evaluate("accessoryCatalog.optionsOpen")
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    # Scope navigation explicitly cancels the saved return destination.
                    open_accessory("configured:back-test")
                    press("scope_catalog",7)
                    pane.evaluate('window.changeScope("SWITCH", false)')
                    QTest.qWait(30)
                    assert pane.workspace.property("activeScope") == "SWITCH"
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    assert pane.evaluate("window.controllerAccessoryOptionsReturn === null")
                    accessory_command.assert_not_called()
                assert (other.workspace.property("activeScope"), other.workspace.property("activeAccessoryKey"),
                        other.workspace.property("accessoryOperatingVisible")) == other_before
            assert "B: Back" in deck.controlsText
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_deck_accessory_back_and_options_return_to_the_previous_panel_without_commands():
    result = subprocess.run(
        [sys.executable, "-c", ACCESSORY_NAVIGATION_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
