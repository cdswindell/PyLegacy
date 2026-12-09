"""Real editors retain drafts and mark only externally changed fields."""

import pytest

from tests.ui.native_deck_support import run_native_program


# QML and protocol names retain their required API spelling.
# noinspection SpellCheckingInspection
EDIT_CONFLICT_PROGRAM = r"""
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from pytrain.db.components import RouteComponent
from pytrain.protocol.constants import CommandScope
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, wait_until

store = populate_deck_store()
route = store.get_state(CommandScope.ROUTE,12)
assert route is not None
route.comp_data.components = [RouteComponent(12,0)]

def descendants(item):
    yield item
    for child in item.childItems(): yield from descendants(child)

def visible(window,name):
    return next(item for item in descendants(window.contentItem()) if item.objectName()==name and item.isVisible())

def tint(field):
    return next(item for item in descendants(field.property("background"))
                if item.objectName()=="externalEditConflictTint")

def set_name(state,name):
    state.comp_data.road_name=name
    packet=BaseReq(12,PdiCommand.BASE_MEMORY,scope=state.scope,data_bytes=state.comp_data.as_bytes())
    state.update(BaseReq(packet.as_bytes))

def checks(app,window,deck):
    deck._timer.stop()
    profile = __import__("os").environ["CONFLICT_PROFILE"]
    for target,pane in (("left",deck.left),("right",deck.right)):
        deck.focusPane(target)
        pane.workspace.setProperty("deckPane",profile=="deck")
        pane.workspace.setProperty("previewProfile",profile)
        other = deck.right if target=="left" else deck.left
        for scope,name in (("ACC","accessoryRoadName"),("SWITCH","roadNameField"),("ROUTE","routeNameField")):
            state = store.get_state(CommandScope[scope],12)
            assert state is not None
            set_name(state,"Original")
            if scope=="ACC":
                pane.evaluate('window.changeScope("ACCESSORY",false); window.openStateInfo("ACC",12,false,"TMCC")')
                controller = pane.controllers["stateInfoController"]
                wait_until(lambda: controller.model.get("inlineIdentity") and controller.model.get("editable"))
            else:
                view = "switchOpsView" if scope=="SWITCH" else "routeOpsView"
                controller = pane.controllers["switchOpsController" if scope=="SWITCH" else "routeOpsController"]
                controller.reload()
                wait_until(lambda: any(row["tmccId"]==12 and row["roadName"]=="Original" for row in controller.rows))
                edit = "editSwitch" if scope=="SWITCH" else "editRoute"
                pane.evaluate('window.changeScope("'+scope+'",false); '+view+'.'+edit+'(12)')
            QTest.qWait(45)
            field = visible(window,name)
            field.setProperty("text","My retained draft")
            assert not tint(field).isVisible(), (scope,profile,target,field.property("text"))
            set_name(state,"Other operator")
            controller.refresh(True) if scope=="ACC" else controller.reload()
            wait_until(lambda: bool(controller.model.get("conflicts")) if scope=="ACC"
                       else bool(controller.editConflicts))
            QTest.qWait(25)
            assert field.property("text")=="My retained draft"
            assert tint(field).isVisible(), (scope,profile,target)
            number_name = "accessoryRoadNumber" if scope=="ACC" else (
                "roadNumberField" if scope=="SWITCH" else "routeNumberField")
            number = visible(window,number_name)
            assert not tint(number).isVisible(), "Unchanged editable fields must retain their ordinary background"
            # The opposite pane remains independently operable during a conflict.
            before = other.cab.tmccId
            assert other.cab.selectAddress("ENGINE",2 if before!=2 else 1)
            # An explicit reload discards the local draft and captures the new metadata.
            reload_key = visible(window,"reloadConflictedEdit")
            QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,reload_key.mapToScene(QPointF(reload_key.width()/2,reload_key.height()/2)).toPoint())
            wait_until(lambda: not (controller.model.get("conflicts") if scope=="ACC" else controller.editConflicts))
            QTest.qWait(25)
            assert field.property("text")==("Other Operator" if scope=="ROUTE" else "Other operator"), scope
            assert not tint(field).isVisible()
            if scope=="ACC": pane.evaluate('window.closeStateInfo()')
            else: pane.evaluate(view+'.cancelTransientPanels()')
        # Ordered route components conflict independently of the name and alignment.
        controller = pane.controllers["routeOpsController"]
        pane.evaluate('window.changeScope("ROUTE",false); routeOpsView.editRoute(12)')
        route.comp_data.components = [RouteComponent(12,2)]
        controller.reload()
        wait_until(lambda: bool(controller.editConflicts.get("components")))
        assert controller.routeBuilderOpen
        pane.evaluate('routeOpsView.cancelTransientPanels()')
        route.comp_data.components = [RouteComponent(12,0)]
        controller.reload()

run_deck_checks(checks)
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["deck", "pi", "pycab"])
def test_conflicted_fields_keep_drafts_and_reload_without_blocking_the_other_pane(profile):
    result = run_native_program(EDIT_CONFLICT_PROGRAM, environment={"CONFLICT_PROFILE": profile})
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


# Use the real field popup and deletion notification without sending hardware output.
# noinspection SpellCheckingInspection
FIELD_CONFLICT_PROGRAM = r"""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from pytrain.protocol.constants import CommandScope
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, wait_until

store = populate_deck_store()
def descendants(item):
    yield item
    for child in item.childItems(): yield from descendants(child)
def visible(window,name):
    return next(item for item in descendants(window.contentItem()) if item.objectName()==name and item.isVisible())
def readback(state,number):
    state.comp_data.road_number=number
    packet=BaseReq(state.tmcc_id,PdiCommand.BASE_MEMORY,scope=state.scope,data_bytes=state.comp_data.as_bytes())
    state.update(BaseReq(packet.as_bytes))
def checks(app,window,deck):
    deck._timer.stop()
    for target,pane in (("left",deck.left),("right",deck.right)):
        deck.focusPane(target)
        profile=__import__("os").environ["CONFLICT_PROFILE"]
        pane.workspace.setProperty("deckPane",profile=="deck")
        pane.workspace.setProperty("previewProfile",profile)
        for scope,address in (("ENGINE",1),("TRAIN",41)):
            state=store.get_state(CommandScope[scope],address)
            assert state is not None
            state.initialize(CommandScope[scope],address)
            state.comp_data.control_type=1
            state.comp_data.engine_type=0
            state.comp_data.road_name="Editable target"
            readback(state,"0001")
            pane.evaluate('window.changeScope("'+scope+'",false); '
                          'window.openStateInfo("'+scope+'",'+str(address)+',false)')
            info=pane.controllers["stateInfoController"]
            wait_until(lambda: bool(info.model.get("editable")))
            QTest.qWait(35)
            button=visible(window,"stateInfoIdentity-number")
            QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,
                             button.mapToScene(button.boundingRect().center()).toPoint())
            QTest.qWait(25)
            entry=visible(window,"stateInfoFieldEntry")
            entry.setProperty("text","1234")
            vars(state).update(_speed=24,_smoke=3,_direction=True)
            info.refresh(True)
            QTest.qWait(40)
            assert not info.model.get("conflicts"), "Operating feedback must not conflict"
            readback(state,"0042")
            info.refresh(True)
            wait_until(lambda: bool(info.model.get("conflicts",{}).get("number")))
            assert entry.property("text")=="1234"
            assert any(item.objectName()=="externalEditConflictTint" and item.isVisible()
                       for item in descendants(entry.property("background")))
            assert pane.workspace.property("stateInfoVisible")
            # Simulate the same external deletion notification used by the application.
            assert state.clear(notify=False,clear_db=False)
            info.receive_record_deletion(state)
            info.refresh(True)
            wait_until(lambda: bool(info.model.get("conflicts",{}).get("record")))
            assert pane.workspace.property("stateInfoVisible")
            assert entry.property("text")=="1234", "External deletion must preserve the open field draft"
            pane.evaluate('window.closeStateInfo()')
run_deck_checks(checks)
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["deck", "pi", "pycab"])
def test_engine_and_train_field_drafts_survive_operating_feedback_and_external_deletion(profile):
    result = run_native_program(FIELD_CONFLICT_PROGRAM, environment={"CONFLICT_PROFILE": profile})
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
