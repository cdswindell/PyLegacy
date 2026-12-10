"""Category changes must never leave controller actions aimed at hidden tiles."""

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program


# Embedded Qt and controller API identifiers retain their exact spelling.
# noinspection SpellCheckingInspection
FOCUS_CHILD = (
    DECK_SETUP
    + r"""
from PySide6.QtCore import QMetaObject
from PySide6.QtQml import QQmlEngine
from pytrain.db.comp_data import RouteData
from pytrain.db.components import RouteComponent
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import Asc2Action, Bpc2Action, PdiCommand
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SwitchCommandEnum

for namespace, address in ((CommandScope.ENGINE,9),(CommandScope.TRAIN,42)):
    state=store.get_state(namespace,address)
    state.initialize(namespace,address)
    state.comp_data.road_name="Steam category target"
    state.comp_data.control_type=1
    state.comp_data.engine_type=1
for address, command in ((13,TMCC1SwitchCommandEnum.THRU),(14,TMCC1SwitchCommandEnum.OUT)):
    state=store.get_state(CommandScope.SWITCH,address)
    state.initialize(CommandScope.SWITCH,address)
    state.comp_data.road_name="Turnout "+str(address)
    state.update(CommandReq.build(command,address))
for address, flags in ((13,0),(14,1)):
    data=RouteData(None,address)
    data.road_name="Route "+str(address)
    data.components=[RouteComponent(13,flags)]
    request=BaseReq(address,PdiCommand.BASE_MEMORY,scope=CommandScope.ROUTE,data_bytes=data.as_bytes())
    store.get_state(CommandScope.ROUTE,address).update(BaseReq(request.as_bytes))
for address in (20,21,50):
    state=store.get_state(CommandScope.ACC,address)
    state.initialize(CommandScope.ACC,address)
    state.comp_data.road_name="Track power "+str(address)
for request in (Bpc2Req(20,PdiCommand.BPC2_RX,Bpc2Action.CONFIG,mode=2,restore=False),
                Asc2Req(12,PdiCommand.ASC2_RX,Asc2Action.CONFIG,mode=2)):
    packet=PdiReq.from_bytes(request.as_bytes)
    PdiStateStore().register_pdi_device(packet)
    if packet.scope==CommandScope.ACC:
        store.get_state(CommandScope.ACC,packet.tmcc_id).update(packet)

def factory(argv):
    app=QGuiApplication(argv)
    def checks():
        try:
            window=next(w for w in app.allWindows() if w.isVisible())
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            for side,pane in (("left",deck.left),("right",deck.right)):
                deck.focusPane(side)
                for namespace,field,address in (("ENGINE","engineTypeFilter",9),("TRAIN","trainTypeFilter",42)):
                    pane.evaluate('window.changeScope("'+namespace+'",false); window.engineCatalogVisible=true')
                    wait_until(lambda: pane.evaluate("engineCatalog.inputRoster.count")>1)
                    pane.evaluate('engineCatalog.'+field+'="ALL"; engineCatalog.inputRoster.currentIndex=-1')
                    pane.evaluate('engineCatalog.'+field+'="STEAM"')
                    wait_until(lambda: pane.input_state["row"].get("tmccId")==address)
                    assert pane.evaluate("engineCatalog.inputRoster.currentIndex")==0
                    deck._router.handle(DeckAction("ui_control","focused",1,"pressed",0))
                    assert pane.cab.tmccId==address, "A must select the visible category's engine/train"
                pane.evaluate('window.changeScope("SWITCH",false)')
                wait_until(lambda: pane.evaluate("switchOpsView.inputRoster.count")>=3)
                pane.evaluate('switchOpsView.inputRoster.currentIndex=0; switchOpsView.switchStateFilter="OUT"')
                wait_until(lambda: pane.input_state["row"].get("tmccId")==14)
                with patch.object(pane.controllers["switchOpsController"],"operateSwitch") as operate:
                    deck._router.handle(DeckAction("ui_control","focused",1,"pressed",2))
                    operate.assert_called_once_with(14,"OUT")
                lcs_button=visual_named(pane.workspace,"switchLcsButton")
                QTest.mouseClick(window,Qt.LeftButton,pos=lcs_button.mapToScene(lcs_button.boundingRect().center()).toPoint())
                panel=pane.evaluate("switchOpsView.controllerLcs")
                wait_until(lambda: panel.property("visible") and panel.property("page")==1)
                config=panel.property("controller")
                assert config.deviceKey=="asc2" and config.baseId==12
                assert "Port 3" in panel.property("entryContext") and "SW 12" in panel.property("entryContext")
                pane.evaluate("switchOpsView.controllerLcs.close()")
                pane.evaluate('window.changeScope("ROUTE",false); routeOpsView.inputRoster.currentIndex=-1; '
                              'routeOpsView.routeStateFilter="Aligned"')
                wait_until(lambda: pane.input_state["row"].get("tmccId")==12)
                pane.evaluate('routeOpsView.routeStateFilter="Unset"')
                wait_until(lambda: pane.input_state["row"].get("tmccId")==14)
                pane.evaluate('routeOpsView.routeStateFilter="Aligned"; routeOpsView.inputRoster.currentIndex=-1')
                pane.evaluate('routeOpsView.routeStateFilter="Unset"')
                wait_until(lambda: pane.evaluate("routeOpsView.inputRoster.currentIndex")==0)
                pane.evaluate('window.changeScope("ACCESSORY",false)')
                wait_until(lambda: pane.evaluate("accessoryCatalog.inputRoster.count")>=3)
                pane.evaluate('accessoryCatalog.inputRoster.currentIndex=0; accessoryCatalog.typeFilter="BPC2"')
                wait_until(lambda: pane.input_state["row"].get("primaryTmccId")==20)
                pane.evaluate('accessoryCatalog.inputRoster.currentIndex=1')
                assert pane.input_state["row"]["primaryTmccId"]==21
                with patch.object(pane.controllers["accessoryCatalogController"],"quickAction") as operate:
                    deck._router.handle(DeckAction("ui_control","focused",1,"pressed",0))
                    operate.assert_called_once_with("ON",21,"BPC2")
                # A deferred pointer-gesture refresh cannot expose the old category target.
                pane.evaluate('accessoryCatalog.activeQuickActions=1; accessoryCatalog.typeFilter="TMCC"')
                assert not pane.input_state["row"], "Hidden old-model tiles must not remain valid targets"
                with patch.object(pane.controllers["accessoryCatalogController"],"quickAction") as operate:
                    deck._router.handle(DeckAction("ui_control","focused",1,"pressed",0))
                    operate.assert_not_called()
                pane.evaluate('accessoryCatalog.activeQuickActions=0')
                wait_until(lambda: pane.input_state["row"].get("primaryTmccId")==50)
                pane.evaluate('accessoryCatalog.typeFilter="BPC2"; accessoryCatalog.inputRoster.currentIndex=1')
                lcs_button=visual_named(pane.workspace,"accessoryLcsButton")
                QTest.mouseClick(window,Qt.LeftButton,pos=lcs_button.mapToScene(lcs_button.boundingRect().center()).toPoint())
                panel=pane.evaluate("accessoryLcsConfig")
                wait_until(lambda: panel.property("visible") and panel.property("page")==1)
                config=panel.property("controller")
                assert config.deviceKey=="bpc2" and config.baseId==20
                assert "Port 2" in panel.property("entryContext") and "ACC 20" in panel.property("entryContext")
                pane.evaluate("accessoryLcsConfig.close()")
                pane.evaluate('accessoryCatalog.typeFilter="TMCC"; accessoryCatalog.openLcsConfiguration()')
                assert panel.property("visible") and panel.property("page")==0, "Plain TMCC opens the generic chooser"
                pane.evaluate("accessoryLcsConfig.close()")
            # A composite operating accessory may use an LCS port at a secondary address.
            pane=deck.left
            panel=pane.evaluate("accessoryLcsConfig")
            pane.evaluate('accessoryLcsConfig.openForAddress(70,"ACC","OPERATING",[70,21])')
            wait_until(lambda: panel.property("visible") and panel.property("page")==1)
            assert panel.property("controller").baseId==20
            assert "Port 2" in panel.property("entryContext")
            panel.close()
            # Late module discovery must not replace an explicit device choice.
            pane=deck.left
            panel=pane.evaluate("accessoryLcsConfig")
            panel.openForAddress(50,"ACC","",[])
            wait_until(lambda: panel.property("visible"))
            assert panel.property("initialAddress") is not None
            wait_until(lambda: visual_named(panel.property("contentItem"),"lcsDeviceChoice-amc2") is not None)
            choice=visual_named(panel.property("contentItem"),"lcsDeviceChoice-amc2")
            assert QMetaObject.invokeMethod(choice,"doubleClicked",Qt.DirectConnection)
            controller=panel.property("controller")
            assert controller.deviceKey=="amc2" and panel.property("page")==1
            assert panel.property("initialAddress") is None, "Explicit selection retires automatic entry"
            packet=PdiReq.from_bytes(Bpc2Req(50,PdiCommand.BPC2_RX,Bpc2Action.CONFIG,mode=2).as_bytes)
            PdiStateStore().register_pdi_device(packet)
            store.get_state(CommandScope.ACC,50).update(packet)
            controller.refreshModules()
            wait_until(lambda: bool(controller.modulesForAddress(50,"ACC")))
            assert controller.deviceKey=="amc2" and panel.property("page")==1, (
                "Late lookup must not overwrite the user's double-clicked module")
            panel.close()
            panel.openForAddress(60,"ACC","",[])
            wait_until(lambda: panel.property("visible"))
            footer=panel.findChild(QObject,"lcsConfigurationFooter")
            modules=next(item for item in footer.childItems() if item.property("text")=="My Modules")
            assert QMetaObject.invokeMethod(modules,"clicked",Qt.DirectConnection)
            state=store.get_state(CommandScope.ACC,60)
            state.initialize(CommandScope.ACC,60)
            packet=PdiReq.from_bytes(Bpc2Req(60,PdiCommand.BPC2_RX,Bpc2Action.CONFIG,mode=2).as_bytes)
            PdiStateStore().register_pdi_device(packet)
            state.update(packet)
            controller.refreshModules()
            wait_until(lambda: bool(controller.modulesForAddress(60,"ACC")))
            assert panel.property("showingModules") and panel.property("page")==0, (
                "Late lookup must not navigate away from an explicitly opened My Modules list")
            panel.close()
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_RUN
)


@pytest.mark.qt_gui
def test_category_focus_stays_visible_and_lcs_actions_open_the_owning_primary_module():
    result = run_native_program(FOCUS_CHILD, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert diagnostic not in result.stderr, result.stderr
