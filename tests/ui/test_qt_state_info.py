"""Exercise the Qt StateInfo draft and Base 3 record actions without hardware."""

from copy import copy
import os
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import ANY, Mock

import pytest

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import ComponentState, ComponentStateDict, SwitchState
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.engine_state import TrainState
from pytrain.db.state_changes import StateChange
from pytrain.gui.controller.lcs_device_registry import AMC2, ASC2, BPC2, SENSOR_TRACK
from pytrain.gui.controller.lcs_id_map import LcsOccupant
from pytrain.pdi.amc2_req import Amc2Req
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import Asc2Action, Bpc2Action, PdiCommand
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum, TMCC1SwitchCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum


def inline_action(work, completed):
    try:
        value = work()
    except Exception as error:
        completed(None, error)
    else:
        completed(value, None)


@pytest.fixture
def state_info(monkeypatch):
    module = pytest.importorskip("pytrain_ui.qt.state_info_controller")
    states = ComponentStateDict(CommandScope.ENGINE)
    monkeypatch.setattr(ComponentStateStore, "get_state", lambda _scope, address, create=False: states.get(address))
    return module.StateInfoController(action_submit=inline_action), states


@pytest.fixture
def clear_events():
    core = pytest.importorskip("PySide6.QtCore")
    return core.QCoreApplication.instance() or core.QCoreApplication([])


def finish_clear(app, controller) -> None:
    deadline = monotonic() + 2
    while controller.model.get("busy") and monotonic() < deadline:
        app.processEvents()
        sleep(0.001)
    assert not controller.model.get("busy"), "Record cleanup did not finish"


def populate(state, name: str, number: str) -> None:
    state.initialize(CommandScope.ENGINE, state.tmcc_id)
    state.comp_data.road_name = name
    state.comp_data.road_number = number
    state.comp_data.control_type = 1
    state.comp_data.engine_type = 0
    state.comp_data.sound_type = 0
    request = BaseReq(
        state.tmcc_id, PdiCommand.BASE_MEMORY, scope=CommandScope.ENGINE, data_bytes=state.comp_data.as_bytes()
    )
    state.update(BaseReq(request.as_bytes))


def identity_readback(state, name, number):
    """Apply a real Base record response after asserting the detached write payload."""
    data = copy(state.comp_data)
    data.road_name = name
    data.road_number = number
    packet = BaseReq(state.tmcc_id, PdiCommand.BASE_MEMORY, scope=state.scope, data_bytes=data.as_bytes())
    state.update(BaseReq(packet.as_bytes))


def test_create_stages_metadata_and_waits_for_base_readback(state_info, monkeypatch) -> None:
    controller, states = state_info
    dispatch = Mock()
    monkeypatch.setattr(BaseReq, "process_sync_reqs", dispatch)
    ready = Mock()
    controller.recordReady.connect(ready)

    controller.openFor("ENGINE", 8, True)
    assert controller.model["canCreate"]
    assert controller.model["status"] == "Edit the engine details, then select Add Engine."
    assert controller.edit("name", "Test locomotive")
    assert controller.edit("number", "84")
    dispatch.assert_not_called()
    assert not states

    controller.create()
    dispatch.assert_called_once()
    assert controller.model["busy"]
    ready.assert_not_called()
    populate(states[8], "Test locomotive", "0084")
    controller.refresh(False)
    ready.assert_called_once_with("ENGINE", 8)


def test_four_digit_set_address_is_explicit_and_cancel_discards_draft(state_info, monkeypatch) -> None:
    controller, states = state_info
    build = Mock()
    monkeypatch.setattr(CommandReq, "build", build)

    controller.openFor("ENGINE", 2468, True)
    assert not controller.model["canCreate"]
    assert controller.edit("name", "Draft")
    build.assert_not_called()

    controller.setAddress()
    build.assert_called_once_with(TMCC2EngineCommandEnum.SET_ADDRESS, address=2468, scope=CommandScope.ENGINE)
    build.return_value.send.assert_called_once_with()
    assert not states
    controller.close()
    placeholder = states[2468]
    assert placeholder.comp_data is None
    assert controller.needsEngineRecord(2468)
    controller.openFor("ENGINE", 2468, True)
    assert controller.model["identity"][0]["value"] == "Engine 2468"


def test_discovery_finishes_once_before_reentrant_cab_selection_refresh(state_info) -> None:
    controller, states = state_info
    controller.openFor("ENGINE", 8, True)
    populate(states[8], "Discovered Locomotive", "0084")
    completed = []

    def select_cab(record_scope, record_address):
        completed.append((record_scope, record_address, controller.model.copy()))
        if len(completed) == 1:
            # Selecting the cab emits stateChanged before the creation panel closes.
            controller.refresh(False)
            controller.close()

    controller.recordReady.connect(select_cab)
    controller.refresh(False)
    assert len(completed) == 1, "Cab selection must not recursively complete the same discovery"
    completed_scope, completed_address, model = completed[0]
    assert (completed_scope, completed_address) == ("ENGINE", 8)
    assert model["creating"] is False, "Retire the draft before notifying cab selection"
    assert model["identity"][0]["value"] == "Discovered Locomotive"
    assert controller.model == {}, "A closed creation panel must not restore its stale model"


def test_metadata_arriving_before_creation_opens_completes_discovery(state_info) -> None:
    controller, states = state_info
    populate(states[8], "Discovered Locomotive", "0084")
    ready = Mock(side_effect=lambda _scope, _address: controller.close())
    controller.recordReady.connect(ready)
    controller.openFor("ENGINE", 8, True)
    ready.assert_called_once_with("ENGINE", 8)
    assert controller.model == {}, "Immediate cab navigation must leave the completed creation panel closed"
    controller.refresh(False)
    ready.assert_called_once()


def test_state_info_requests_refresh_only_for_the_open_record(state_info) -> None:
    controller, _states = state_info
    controller.openFor("ENGINE", 8, True)
    refresh = Mock()
    controller.refreshRequested.connect(refresh)
    controller.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 9), StateChange(CommandScope.TRAIN, 8)}))
    refresh.assert_not_called()
    controller.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    refresh.assert_called_once()
    controller.close()
    controller.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    refresh.assert_called_once()


@pytest.mark.parametrize("edited", [False, True])
def test_late_discovery_refreshes_unedited_fields_without_interrupting_edits(state_info, edited) -> None:
    controller, states = state_info
    controller.openFor("ENGINE", 8, True)
    if edited:
        assert controller.edit("name", "My locomotive")
    ready = Mock()
    controller.recordReady.connect(ready)
    populate(states[8], "Discovered Locomotive", "0084")
    controller.refresh(True)
    identity = {field["key"]: field["value"] for field in controller.model["identity"]}
    assert identity["name"] == ("My locomotive" if edited else "Discovered Locomotive")
    assert identity["number"] == "0084"
    assert controller.model["creating"]
    ready.assert_not_called()
    controller.refresh(False)
    if edited:
        ready.assert_not_called()
        assert controller.model["creating"] and controller.model["unsaved"]
    else:
        ready.assert_called_once_with("ENGINE", 8)
        assert not controller.model["creating"]


def test_closing_during_the_completed_model_notification_cancels_navigation(state_info) -> None:
    controller, states = state_info
    controller.openFor("ENGINE", 8, True)
    populate(states[8], "Discovered Locomotive", "0084")
    ready = Mock()
    controller.recordReady.connect(ready)

    def close_completed_panel():
        if controller.model.get("creating") is False:
            controller.close()

    controller.changed.connect(close_completed_panel)
    controller.refresh(False)
    ready.assert_not_called()
    assert controller.model == {}


def test_existing_record_edits_and_clear_delegate_to_base_state(state_info, monkeypatch, clear_events) -> None:
    controller, states = state_info
    state = states[8]
    populate(state, "Test locomotive", "0084")
    update = Mock()
    clear = Mock(return_value=True)
    monkeypatch.setattr(BaseReq, "do_update_field", update)
    monkeypatch.setattr(ComponentState, "clear", clear)
    cleared = Mock()
    controller.recordCleared.connect(cleared)

    assert not controller.needsEngineRecord(8)
    controller.openFor("ENGINE", 8, False)
    assert controller.model["canClear"]
    assert len(controller.model["live"]) == 12
    assert controller.edit("control", "2")
    update.assert_called_once_with("CONTROL_TYPE", 2, state, do_async=False, before_send=ANY)
    assert callable(update.call_args.kwargs["before_send"])
    controller.clear()
    finish_clear(clear_events, controller)
    clear.assert_called_once_with(notify=True, clear_db=True)
    cleared.assert_called_once_with("ENGINE", 8)
    controller.shutdown()


def test_state_info_cannot_clear_bpc2_train(state_info, monkeypatch) -> None:
    controller, _ = state_info
    train = TrainState(CommandScope.TRAIN)
    train.update(Bpc2Req(20, PdiCommand.BPC2_SET, Bpc2Action.CONTROL1, state=1))
    assert train.is_bpc2
    assert not train.is_deletable
    lookup = Mock(return_value=train)
    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    clear = Mock()
    monkeypatch.setattr(ComponentState, "clear", clear)
    cleared = Mock()
    controller.recordCleared.connect(cleared)

    controller.openFor("TRAIN", 20, False)
    lookup.assert_called_with(CommandScope.TRAIN, 20, create=False)
    assert controller.model["scopeTitle"] == CommandScope.TRAIN.title
    assert not controller.model["canClear"]
    controller.clear()

    clear.assert_not_called()
    cleared.assert_not_called()


@pytest.mark.parametrize("has_base_record", [True, False])
def test_amc2_state_info_reads_module_configuration_and_protects_clear(monkeypatch, has_base_record) -> None:
    module = pytest.importorskip("pytrain_ui.qt.state_info_controller")
    scope = CommandScope.ACC
    config = Amc2Req.from_bytes(bytes.fromhex("d1461903190000000202020303010100000000000000000077df"))
    state = ComponentStateDict(scope)[config.tmcc_id]
    if has_base_record:
        state.initialize(scope, state.tmcc_id)
        state.comp_data.road_name = "Motor Controller"
    if has_base_record:
        # A client can receive the reported identity before it receives the Base memory record.
        # noinspection PyProtectedMember
        state._road_name = "Wind Turbine #3"
        # noinspection PyProtectedMember
        state._road_number = "26"
    occupant = LcsOccupant(config.tmcc_id, AMC2, AMC2.mode_for_pdi_mode(config.access_type.value), 1, config=config)
    monkeypatch.setattr(ComponentStateStore, "get_state", Mock(return_value=state))
    monkeypatch.setitem(vars(module), "occupants_of", lambda *_args, **_kwargs: [occupant])
    clear = Mock()
    monkeypatch.setattr(ComponentState, "clear", clear)
    controller = module.StateInfoController(action_submit=inline_action)
    query = Mock()
    monkeypatch.setattr(PdiReq, "send", lambda packet: query(packet))
    controller.openFor("ACC", config.tmcc_id, False)
    if has_base_record:
        query.assert_not_called()
    else:
        query.assert_called_once()
        request = query.call_args.args[0]
        assert (request.tmcc_id, request.scope, request.pdi_command) == (config.tmcc_id, scope, PdiCommand.BASE_MEMORY)
        assert {row["key"]: row["value"] for row in controller.model["identity"]} == {
            "name": "",
            "number": str(config.tmcc_id).zfill(4),
        }
        # Simulate identity arriving after the module configuration.
        # noinspection PyProtectedMember
        state._road_name = "Wind Turbine #3"
        # noinspection PyProtectedMember
        state._road_number = "26"
        controller.refresh(False)
        query.assert_called_once()

    info = {row["label"]: row["value"] for row in controller.model["lcsConfiguration"]}
    assert info["Device"] == "AMC2"
    assert info["Address Type"] == config.access_type.name
    assert info["Motor 1 Output Type"] == config.motor1.output_type.label
    assert info["Motor 2 Restore"] == ("On" if config.motor2.restore else "Off")
    fields = {row["key"]: row["value"] for row in controller.model["identity"]}
    assert fields == {"name": "Wind Turbine #3", "number": "0026"}
    assert controller.model["editable"]
    assert not controller.model["canClear"]
    controller.clear()
    clear.assert_not_called()

    write = Mock()
    monkeypatch.setattr(BaseReq, "process_sync_reqs", write)
    controller.refresh(False)
    assert not controller.edit("name", "Motor Controller")
    assert controller.saveAccessoryIdentity({"number": "0026"})
    assert not controller.saveAccessoryIdentity({"name": "Yard motors", "number": "12AB"})
    write.assert_not_called()

    assert controller.saveAccessoryIdentity({"number": "42"})
    write.assert_called_once()
    number_req, refreshed = write.call_args.args[0]
    assert number_req.tmcc_id == state.tmcc_id
    assert refreshed is state
    assert state.road_name == "Wind Turbine #3"
    assert state.comp_data.road_name != "Wind Turbine #3"
    fields = {row["key"]: row["value"] for row in controller.model["identity"]}
    assert fields == {"name": "Wind Turbine #3", "number": "0042"}

    write.reset_mock()
    assert controller.saveAccessoryIdentity({"name": " Yard motors "})
    write.assert_called_once()
    name_req, refreshed = write.call_args.args[0]
    assert name_req.tmcc_id == state.tmcc_id
    assert refreshed is state
    fields = {row["key"]: row["value"] for row in controller.model["identity"]}
    assert fields == {"name": "Yard motors", "number": "0042"}
    assert controller.model["lcsConfiguration"] == [{"label": label, "value": value} for label, value in info.items()]


def test_tmcc_accessory_state_info_edits_identity_inline_and_can_clear(monkeypatch, clear_events) -> None:
    module = pytest.importorskip("pytrain_ui.qt.state_info_controller")
    scope = CommandScope.ACC
    address = 60
    accessory = ComponentStateDict(scope)[address]
    accessory.initialize(scope, address)
    accessory.comp_data.road_name = "Culvert Unloader"
    accessory.comp_data.road_number = "345"
    monkeypatch.setattr(ComponentStateStore, "get_state", Mock(return_value=accessory))
    write = Mock()
    monkeypatch.setattr(BaseReq, "process_sync_reqs", write)
    clear = Mock(return_value=True)
    monkeypatch.setattr(ComponentState, "clear", clear)
    controller = module.StateInfoController(action_submit=inline_action)

    controller.openFor("ACC", address, False, "TMCC")

    assert controller.model["inlineIdentity"] and controller.model["editable"] and controller.model["canClear"]
    assert not controller.model["lcsConfiguration"]
    assert not controller.model["lcsBoard"]
    assert {row["key"]: row["value"] for row in controller.model["identity"]} == {
        "name": "Culvert Unloader",
        "number": "0345",
    }
    write.assert_not_called()
    assert controller.saveAccessoryIdentity({"name": "Culvert Loader", "number": "12"})
    requests = write.call_args.args[0]
    assert len(requests) == 3 and requests[-1] is accessory
    assert all(req.scope == scope and req.tmcc_id == address for req in requests[:-1])
    controller.clear()
    finish_clear(clear_events, controller)
    clear.assert_called_once_with(notify=True, clear_db=True)
    controller.shutdown()


def test_sensor_track_state_info_edits_accessory_identity_and_uses_sensor_board(monkeypatch) -> None:
    module = pytest.importorskip("pytrain_ui.qt.state_info_controller")
    address = 50
    accessory = ComponentStateDict(CommandScope.ACC)[address]
    accessory.initialize(CommandScope.ACC, address)
    accessory.comp_data.road_name = "Upper Main West"
    accessory.comp_data.road_number = "50"
    sensor = ComponentStateDict(CommandScope.IRDA)[address]
    config = PdiReq.from_bytes(bytes.fromhex("d13232033200000005ffff64df"))
    sensor.update(config)
    occupant = LcsOccupant(address, SENSOR_TRACK, SENSOR_TRACK.modes[0], 1, scope=CommandScope.IRDA, config=config)
    monkeypatch.setitem(vars(module), "occupants_of", lambda *_args, **_kwargs: [occupant])
    sensor.update(PdiReq.from_bytes(bytes.fromhex("d132320102030096df")))
    sensor.update(PdiReq.from_bytes(bytes.fromhex("d1323204b101006f77df")))
    states = {CommandScope.ACC: accessory, CommandScope.IRDA: sensor}
    monkeypatch.setattr(ComponentStateStore, "get_state", lambda scope, _address, create=False: states.get(scope))
    write = Mock()
    monkeypatch.setattr(BaseReq, "process_sync_reqs", write)
    controller = module.StateInfoController(action_submit=inline_action)

    controller.openFor("ACC", address, False, "SENSOR")

    assert controller.model["inlineIdentity"] and controller.model["editable"]
    assert not controller.model["canClear"]
    assert {row["label"]: row["value"] for row in controller.model["lcsConfiguration"]} == {
        "Device": "IR Sensor Track",
        "TMCC ID": "50",
        "Address Type": "ACC",
        "Action": "Begin Run R➟L/End Run L➟R",
        "Engine ID Right ➟ Left": "Any",
        "Engine ID Left ➟ Right": "Any",
    }
    assert {row["label"]: row["value"] for row in controller.model["lcsBoard"]} == {
        "Board ID": "177",
        "Model": "0",
        "Firmware": "2.3.0",
    }
    assert {row["key"]: row["value"] for row in controller.model["identity"]} == {
        "name": "Upper Main West",
        "number": "0050",
    }
    controller.refresh(False)
    write.assert_not_called()
    assert controller.saveAccessoryIdentity({"name": "West Sensor", "number": "51"})
    requests = write.call_args.args[0]
    assert len(requests) == 3 and requests[-1] is accessory
    assert all(req.scope == CommandScope.ACC and req.tmcc_id == address for req in requests[:-1])
    assert {row["key"]: row["value"] for row in controller.model["identity"]} == {
        "name": "West Sensor",
        "number": "0051",
    }


@pytest.mark.parametrize(
    "device,packets,base_id,details,firmware",
    [
        (
            ASC2,
            ["d13e1e031e00000000196adf", "d13e1e0102090098df", "d13e1e041101046d1ddf"],
            30,
            {"Mode": "0 — Mixed (ACC)", "Delay": "0.25 s"},
            "2.9.0",
        ),
        (
            BPC2,
            ["d1420103010000008237df", "d1420101020300b7df", "d14201041301056e32df"],
            1,
            {"Mode": "2 — 8 IDs (ACC)", "Restore on Power-Up": "On"},
            "2.3.0",
        ),
    ],
)
def test_relay_state_info_shows_module_configuration_and_saves_port_identity(
    monkeypatch, device, packets, base_id, details, firmware
) -> None:
    module = pytest.importorskip("pytrain_ui.qt.state_info_controller")
    scope = CommandScope.ACC
    states = ComponentStateDict(scope)
    base, port = states[base_id], states[base_id + 2]
    monkeypatch.setattr(
        ComponentStateStore,
        "get_state",
        lambda requested_scope, address, create=False: states.get(address) if requested_scope == scope else None,
    )
    config, info, board_info = [PdiReq.from_bytes(bytes.fromhex(packet)) for packet in packets]
    for packet in (config, info, board_info):
        base.update(packet)
    port.initialize(scope, port.tmcc_id)
    port.comp_data.road_name = "Loader"
    port.comp_data.road_number = "3"
    assert isinstance(config, (Asc2Req, Bpc2Req))
    occupant = LcsOccupant(
        base_id, device, device.mode_for_pdi_mode(config.mode), 8, scope=scope, state=base, config=config
    )
    monkeypatch.setitem(vars(module), "occupants_of", lambda address, **_kwargs: [occupant.at(address)])
    writes = Mock()
    monkeypatch.setattr(BaseReq, "process_sync_reqs", writes)
    controller = module.StateInfoController(action_submit=inline_action)
    controller.openFor("ACC", port.tmcc_id, False, device.label)

    assert controller.model["inlineIdentity"]
    assert controller.model["lcsDeviceType"] == device.label
    assert not controller.model["canClear"]
    assert {row["label"]: row["value"] for row in controller.model["lcsConfiguration"]} == {
        "Device": device.label,
        "Base TMCC ID": str(base_id),
        "Address Type": "ACC",
        "Port": "3",
        **details,
    }
    assert {row["label"]: row["value"] for row in controller.model["lcsBoard"]}["Firmware"] == firmware
    assert {row["key"]: row["value"] for row in controller.model["identity"]} == {"name": "Loader", "number": "0003"}
    writes.assert_not_called()

    assert controller.saveAccessoryIdentity({"number": "81"})
    number, state = writes.call_args.args[0]
    assert state is port and number.tmcc_id == port.tmcc_id
    assert number.data_bytes == b"\x04" + PdiReq.encode_text("0081", 4)
    assert port.comp_data.road_name == "Loader" and port.comp_data.road_number == "3"
    identity_readback(port, "Loader", "0081")
    controller.refresh(False)
    assert port.comp_data.road_name == "Loader"
    assert port.comp_data.road_number == "0081"


def test_add_accessory_sends_set_address_before_base_identity_writes(monkeypatch) -> None:
    module = pytest.importorskip("pytrain_ui.qt.state_info_controller")
    scope = CommandScope.ACC
    states = ComponentStateDict(scope)
    monkeypatch.setattr(
        ComponentStateStore,
        "get_state",
        lambda requested_scope, address, create=False: (
            (states[address] if create else states.get(address)) if requested_scope == scope else None
        ),
    )
    monkeypatch.setitem(vars(module), "occupants_of", lambda address, **_kwargs: [object()] if address == 33 else [])
    calls = Mock()
    monkeypatch.setattr(CommandReq, "send", lambda packet: calls.program(packet))
    monkeypatch.setattr(BaseReq, "process_sync_reqs", calls.write)
    controller = module.StateInfoController(action_submit=inline_action)
    controller.recordReady.connect(calls.ready)
    controller.openFor("ACC", 0, True)

    assert controller.model["addingAccessory"]
    assert not controller.addAccessory(99, "Conveyor", "4", False)
    assert not controller.addAccessory(4, "", "4", False)
    assert not controller.addAccessory(4, "Conveyor", "", False)
    assert not controller.addAccessory(33, "Conveyor", "4", True)
    assert not calls.mock_calls

    assert controller.addAccessory(4, " Conveyor ", "4", False)

    assert [call[0] for call in calls.mock_calls] == ["program", "write", "ready"]
    command = calls.program.call_args.args[0]
    assert (command.command, command.scope, command.address) == (TMCC1AuxCommandEnum.SET_ADDRESS, scope, 4)
    name, number, state = calls.write.call_args.args[0]
    assert (name.scope, name.tmcc_id, number.scope, number.tmcc_id) == (scope, 4, scope, 4)
    assert state is states[4]
    assert (state.comp_data.road_name, state.comp_data.road_number) == ("Conveyor", "0004")
    calls.ready.assert_called_once_with("ACC", 4)

    calls.reset_mock()
    controller.openFor("ACC", 0, True)
    assert not controller.addAccessory(4, "Replacement", "5", False)
    assert not calls.mock_calls
    assert controller.addAccessory(4, "Replacement", "5", True)
    assert (state.comp_data.road_name, state.comp_data.road_number) == ("Replacement", "0005")


@pytest.mark.parametrize("mode,has_record", [(2, True), (3, False)])
def test_add_asc2_switch_saves_identity_without_programming(monkeypatch, mode, has_record) -> None:
    module = pytest.importorskip("pytrain_ui.qt.ops_controller")
    scope = CommandScope.SWITCH
    states = ComponentStateDict(scope)
    occupant = LcsOccupant(17, ASC2, ASC2.mode_for_pdi_mode(mode), 4, scope=scope).at(19)
    if has_record:
        states[19].initialize(scope, 19)
        states[19].comp_data.road_name = "Yard turnout"
        states[19].comp_data.road_number = "0080"

    def lookup(_scope, address, create=False):
        return states[address] if create else states.get(address)

    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    monkeypatch.setattr(ComponentStateStore, "get", Mock(return_value=Mock(get_all=lambda _: list(states.values()))))
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    monkeypatch.setitem(vars(module), "occupants_of", lambda address, **_: [occupant] if address == 19 else [])
    dispatch = Mock()
    program = Mock()
    monkeypatch.setattr(BaseReq, "process_sync_reqs", dispatch)
    monkeypatch.setattr(CommandReq, "build", program)
    controller = module.OpsController(scope, action_submit=inline_action)

    identity = controller.switchIdentity(19)
    assert identity["asc2Switch"]
    assert identity["roadName"] == ("Yard turnout" if has_record else "")
    assert not controller.switchIdentity(22)["asc2Switch"]
    assert not controller.canProgramSwitchAddress(19)
    assert controller.programSwitchAddress(19) == "This switch address belongs to an ASC2 port."
    assert controller.canProgramSwitchAddress(22)
    assert controller.addSwitch(19, "East yard", "83", True) == ""
    program.assert_not_called()
    dispatch.assert_called_once()
    name, number, refresh_state = dispatch.call_args.args[0]
    assert name.tmcc_id == number.tmcc_id == 19
    assert refresh_state is states[19]
    assert name.data_bytes == b"\x09" + PdiReq.encode_text("East yard", 31)
    assert number.data_bytes == b"\x04" + PdiReq.encode_text("0083", 4)
    assert controller.switchIdentity(19)["roadName"] == ("Yard turnout" if has_record else "")
    identity_readback(states[19], "East yard", "0083")
    controller.reload()
    assert controller.switchIdentity(19)["roadName"] == "East yard"
    assert controller.switchIdentity(19)["roadNumber"] == "0083"
    assert controller.programSwitchAddress(22) == ""
    program.assert_called_once_with(TMCC1SwitchCommandEnum.SET_ADDRESS, 22)
    program.return_value.send.assert_called_once_with()
    controller.close()


def test_switch_editor_cannot_clear_asc2_switch(monkeypatch) -> None:
    module = pytest.importorskip("pytrain_ui.qt.ops_controller")
    scope = CommandScope.SWITCH
    switch = SwitchState(scope)
    switch.initialize(scope, 19)
    switch.comp_data.road_name = "Yard turnout"
    monkeypatch.setattr(ComponentStateStore, "get_state", Mock(return_value=switch))
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    store = Mock()
    store.get_all.return_value = []
    monkeypatch.setattr(ComponentStateStore, "get", Mock(return_value=store))
    controller = module.OpsController(scope, action_submit=inline_action)
    assert controller.canClearRecord(19)

    switch.update(Asc2Req(19, PdiCommand.ASC2_SET, Asc2Action.CONTROL4, values=0, scope=scope))
    assert switch.is_lcs_component
    assert not switch.is_deletable
    clear = Mock(return_value=True)
    monkeypatch.setattr(ComponentState, "clear", clear)

    assert not controller.canClearRecord(19)
    assert controller.clearRecord(19)
    clear.assert_not_called()


# Embedded Qt API identifiers must retain their exact spelling.
# noinspection SpellCheckingInspection
CLEAR_BUTTON_CHILD = """
import sys

from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuickControls2 import QQuickStyle

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine, QUrl.fromLocalFile(sys.argv[1]))
for creating, can_clear, read_only, expected in (
    (False, False, False, (True, False)),
    (False, True, False, (True, True)),
    (True, False, False, (False, False)),
    (False, True, True, (False, True)),
):
    panel = component.createWithInitialProperties({
        "readOnly": read_only,
        "controller": {"model": {"creating": creating, "canClear": can_clear,
            "inlineIdentity": read_only, "editable": True}}
    })
    assert panel is not None, component.errorString()
    clear = next(
        item for item in panel.findChildren(QObject)
        if item.property("text") == "Clear" and item.property("delay") == 3000
    )
    assert (clear.property("visible"), clear.property("enabled")) == expected
    if read_only:
        assert panel.findChild(QObject, "accessoryRoadName").property("readOnly")
        assert panel.findChild(QObject, "accessoryRoadNumber").property("readOnly")
        assert not panel.findChild(QObject, "saveAccessoryIdentity").property("visible")
    panel.setProperty("visible", False)
    panel.deleteLater()
"""


@pytest.mark.qt_gui
def test_state_info_clear_button_tracks_record_permissions() -> None:
    pytest.importorskip("PySide6")
    qml = Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml/StateInfoView.qml"
    result = subprocess.run(
        [sys.executable, "-c", CLEAR_BUTTON_CHILD, str(qml)],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


# Embedded Qt identifiers retain their API spelling.
# noinspection SpellCheckingInspection
INFO_TABS_CHILD = r"""
import sys
import traceback
from time import monotonic, sleep
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine, QQmlExpression

from PySide6.QtTest import QTest
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain_ui.qt.app import run_cab

store = ComponentStateStore.build()
for scope in (CommandScope.ENGINE, CommandScope.TRAIN):
    state = store.get_state(scope, 1)
    state.initialize(scope, 1)
    state.comp_data.road_name = "Test Engine" if scope == CommandScope.ENGINE else "Test Train"
    state.comp_data.road_number = "0001"
    state.comp_data.engine_type = 0
    state.comp_data.control_type = 1

# Report real LCS configurations while retaining isolated synthetic identity records.
pdi_store = PdiStateStore()
for scope, packet in (
    (CommandScope.ACC, "d1461903190000000202020303010100000000000000000077df"),
    (CommandScope.IRDA, "d13232033200000005ffff64df"),
    (CommandScope.ACC, "d13e14031400000001197ddf"),
    (CommandScope.ACC, "d13e1e031e00000000196adf"),
    (CommandScope.ACC, "d1420103010000008237df"),
):
    request = PdiReq.from_bytes(bytes.fromhex(packet))
    pdi_store.register_pdi_device(request)
    store.get_state(scope, request.tmcc_id).update(request)
for address in (1, 20, 25, 30, 50, 60):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.comp_data.road_name = "Accessory " + str(address)
    state.comp_data.road_number = str(address).zfill(4)
# Model the Sensor Track's accessory view of its IRDA parent, as sync does.
# noinspection PyProtectedMember
store.get_state(CommandScope.ACC, 50)._parent = store.get_state(CommandScope.IRDA, 50)

failures = []

def pump_events(milliseconds):
    deadline = monotonic() + milliseconds / 1000
    while monotonic() < deadline:
        QGuiApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        sleep(.002)

def wait_info():
    deadline = monotonic() + 2
    while not info.property("model").get("editable") and monotonic() < deadline:
        pump_events(5)
    assert info.property("model").get("editable"), info.property("model")

info = None

def app_factory(argv):
    global info
    app = QGuiApplication(argv)

    def checks():
        global info
        try:
            window = next(w for w in app.allWindows() if w.property("activeScope") is not None)
            info = QQmlEngine.contextForObject(window.property("workspace")).contextProperty("stateInfoController")

            def evaluate(source, target=window):
                if target is window:
                    target = window.property("workspace")
                    context = QQmlEngine.contextForObject(target.childItems()[0])
                else:
                    context = QQmlEngine.contextForObject(target)
                expression = QQmlExpression(context, target, source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0] if isinstance(result, tuple) else result

            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)

            def visible(name):
                return next(item for item in descendants(window.contentItem())
                            if item.isVisible() and item.objectName() == name)

            def click(item):
                QTest.mouseClick(window, Qt.LeftButton,
                                 pos=item.mapToScene(item.boundingRect().center()).toPoint())
                pump_events(60)

            def click_label(label):
                click(next(item for item in descendants(window.contentItem())
                           if item.isVisible() and item.property("text") == label
                           and item.metaObject().indexOfSignal("clicked()") >= 0))

            def check_clear_geometry(target_panel, scope_name, screen_width, screen_height):
                clear_button = visible("stateInfoClearButton")
                expected_clear_height = 66
                assert clear_button.width() == 145, (scope_name, screen_width, screen_height, clear_button.width())
                assert clear_button.height() == expected_clear_height, (
                    scope_name, screen_width, screen_height, clear_button.height())
                assert clear_button.property("delay") == 3000
                clear_top = clear_button.mapToItem(target_panel, clear_button.boundingRect().topLeft())
                clear_bottom = clear_button.mapToItem(target_panel, clear_button.boundingRect().bottomRight())
                assert clear_top.x() >= 0 and clear_top.y() >= 0, (scope_name, screen_width, screen_height, clear_top)
                assert clear_bottom.x() <= target_panel.width() and clear_bottom.y() <= target_panel.height(), (
                    scope_name, screen_width, screen_height, clear_bottom, target_panel.width(), target_panel.height())
                footer = visible("stateInfoFooter")
                buttons = [item for item in footer.childItems()
                           if item.isVisible() and item.metaObject().indexOfSignal("clicked()") >= 0]
                assert buttons
                for button in buttons:
                    assert abs(button.width() - clear_button.width()) <= 1, "Footer actions must have equal widths"
                    assert button.height() == clear_button.height(), "Footer actions must have equal heights"

            # Use a press-activated control beneath the real menu to detect event leakage.
            covered_control = evaluate('''Qt.createQmlObject('import QtQuick; import "."; CabButton {
                anchors.fill: parent; z: 1000; property int activationCount: 0
                onClicked: activationCount += 1
            }', previewViewport, "menu_pointer_probe.qml")''')
            touch_device = QTest.createTouchDevice()
            for pointer_kind in ("mouse", "touch"):
                evaluate("cabMenu.open()")
                pump_events(80)
                close_button = visible("cabNavigationCloseButton")
                position = close_button.mapToScene(close_button.boundingRect().center()).toPoint()
                if pointer_kind == "mouse":
                    QTest.mousePress(window, Qt.LeftButton, pos=position)
                else:
                    QTest.touchEvent(window, touch_device).press(0, position, window).commit()
                pump_events(100)
                assert evaluate("cabMenu.visible"), "The menu must stay open until Close is released"
                assert covered_control.property("activationCount") == 0, "Menu presses must not reach covered controls"
                if pointer_kind == "mouse":
                    QTest.mouseRelease(window, Qt.LeftButton, pos=position)
                else:
                    QTest.touchEvent(window, touch_device).release(0, position, window).commit()
                pump_events(100)
                assert not evaluate("cabMenu.visible")
                assert covered_control.property("activationCount") == 0, (
                    "Closing the menu must not activate covered controls")
            QTest.mouseClick(window, Qt.LeftButton, pos=position)
            pump_events(60)
            assert covered_control.property("activationCount") == 1, (
                "The covered control must respond after the menu closes")
            evaluate("destroy()", covered_control)
            pump_events(20)

            evaluate('window.changeScope("ACCESSORY", false); window.openStateInfo("ACC", 0, true)')
            pump_events(60)

            def check_add_panel(action_name, title):
                action = visible(action_name)
                cancel = visible("closeStateInfoButton")
                details = visible("stateInfoDetails")
                panel = details.parentItem().parentItem()
                heading = visible("stateInfoTitle")
                assert heading.property("text") == title
                assert window.property("title") == "PyTrain — " + title
                assert panel.width() <= 620 and panel.height() <= panel.property("editorHeightBudget"), (
                    title, panel.width(), panel.height())
                center = panel.mapToItem(panel.parentItem(), QPointF(panel.width() / 2, 0)).x()
                assert abs(center - panel.parentItem().width() / 2) <= 1
                assert action.width() == cancel.width()
                assert action.height() == cancel.height() == 66
                assert abs(cancel.mapToItem(panel, QPointF(0, 0)).x() - 12) <= 1
                right = action.mapToItem(panel, QPointF(action.width(), 0)).x()
                assert abs(panel.width() - right - 12) <= 1, "The footer must span the form evenly"
                bottom = cancel.mapToItem(panel, QPointF(0, cancel.height())).y()
                assert abs(panel.height() - bottom - 12) <= 1, (
                    title, window.width(), window.height(), panel.height(), bottom,
                    panel.property("roomyEditor"), panel.property("editorHeightBudget"))
                field_bottom = details.mapToScene(QPointF(0, details.height())).y()
                footer_top = cancel.mapToScene(QPointF(0, 0)).y()
                assert 60 <= footer_top - field_bottom <= 70, "Keep one button-height gap above the footer"
                caption = action.property("contentItem")
                assert caption.property("lineCount") == 1, title + " must remain on one line"
                assert not caption.property("truncated")
                if panel.property("roomyEditor"):
                    assert details.childItems()[0].scale() == 1, "Larger fields must fit without shrinking their text"

            for width, height in ((720, 1280), (639, 800), (480, 800)):
                window.resize(width, height)
                pump_events(60)
                check_add_panel("addAccessoryButton", "Add Accessory")
                instructions = visible("addAccessoryInstructions")
                heading = visible("stateInfoTitle")
                gap = instructions.mapToScene(QPointF(0, 0)).y() - heading.mapToScene(
                    QPointF(0, heading.height())).y()
                assert 10 <= gap <= 14, "Instructions must follow the title without blank panel space"
                panel = visible("stateInfoDetails").parentItem().parentItem()
                if height == 1280:
                    assert panel.property("roomyEditor"), "The Pi has room for larger accessory fields"
                    assert visible("newAccessoryTmccId").height() == 75
                    assert visible("accessoryRoadName").height() == 75
                    assert visible("accessoryRoadNumber").height() == 75
            click(visible("closeStateInfoButton"))

            evaluate('window.changeScope("ENGINE", false); window.openStateInfo("ENGINE", 8, true)')
            pump_events(60)
            for width, height in ((720, 1280), (639, 800), (480, 800), (1280, 650)):
                window.resize(width, height)
                pump_events(60)
                check_add_panel("addEngineButton", "Add Engine")
                address_button = visible("setEngineAddressButton")
                panel = visible("stateInfoDetails").parentItem().parentItem()
                if height == 1280:
                    assert panel.property("roomyEditor"), "The Pi has room for larger engine fields"
                    fields = [visible("stateInfoIdentity-" + key) for key in ("name", "number", "control")]
                    assert all(field.height() == 96 for field in fields)
                    for previous, current in zip(fields, fields[1:]):
                        gap = current.mapToScene(QPointF(0, 0)).y() - previous.mapToScene(
                            QPointF(0, previous.height())).y()
                        assert gap == 24, "Keep additional space between identity rows"
                elif height == 650:
                    assert not panel.property("roomyEditor"), "Short screens must preserve room for the footer"
                    assert visible("stateInfoIdentity-name").height() == 64
                top_right = address_button.mapToItem(panel, QPointF(address_button.width(), 0))
                assert abs(top_right.x() - panel.width() + 12) <= 1
                assert abs(top_right.y() - 12) <= 1, "Set Address must stay in the upper-right corner"
                assert visible("addEngineButton").property("text") == "Add Engine"
            click(visible("closeStateInfoButton"))
            window.resize(720, 1280)
            pump_events(60)

            for scope in ("ENGINE", "TRAIN"):
                evaluate('window.activeScope = "' + scope + '"; window.engineCatalogVisible = false')
                assert evaluate('cabController.selectAddress("' + scope + '", 1)')
                pump_events(100)
                for width, height in ((720, 1280), (639, 800)):
                    window.resize(width, height)
                    pump_events(80)
                    artwork = visible("locomotiveArtwork")
                    def artwork_geometry():
                        point = artwork.mapToScene(artwork.boundingRect().topLeft())
                        return point.x(), point.y(), artwork.width(), artwork.height(), artwork.property("radius")
                    expected_geometry = artwork_geometry()
                    click(visible("speedTab"))
                    assert artwork_geometry() == expected_geometry, (
                        scope, "Speed", artwork_geometry(), expected_geometry)
                    click(visible("cabInfoTab"))
                    assert visible("locomotiveArtwork") is artwork
                    assert artwork_geometry() == expected_geometry, (
                        scope, "Info", artwork_geometry(), expected_geometry)
                    details = visible("stateInfoDetails")
                    panel = details.parentItem().parentItem()
                    check_clear_geometry(panel, scope, width, height)
                    clear = visible("stateInfoClearButton")
                    close = visible("closeStateInfoButton")
                    assert abs(clear.width() - close.width()) <= 1
                    assert clear.height() == close.height()
                    left_edge = clear.mapToItem(panel, QPointF(0, 0)).x()
                    right_edge = close.mapToItem(panel, QPointF(close.width(), 0)).x()
                    assert abs((left_edge + right_edge) / 2 - panel.width() / 2) <= 1
                    assert close.mapToItem(panel, QPointF(0, close.height())).y() <= panel.height()
                    membership = visible("consistDetails")
                    bottom = membership.mapToItem(details, membership.boundingRect().bottomLeft()).y()
                    assert bottom <= details.height() + 1, (scope, width, height, bottom, details.height())
                    assert not any(item.isVisible() for item in descendants(window.contentItem())
                                   if item.objectName() == "stateInfoScrollingDetails")
                    click(visible("driveTab"))
                    assert artwork_geometry() == expected_geometry
                window.resize(720, 1280)
                pump_events(80)
                click(visible("cabInfoTab"))
                assert evaluate("window.stateInfoVisible")
                expected_title = "PyTrain — " + ("Train" if scope == "TRAIN" else "Engine") + " Information"
                assert window.property("title") == expected_title
                assert visible("cabInfoTab").property("checked")
                assert visible("closeStateInfoButton").property("text") == "Close"
                click(visible("closeStateInfoButton"))
                assert not evaluate("window.stateInfoVisible")
                assert visible("driveTab").property("checked")
                click(visible("cabInfoTab"))
                assert visible("driveTab").isVisible() and visible("speedTab").isVisible()
                details = visible("stateInfoDetails")
                membership = visible("consistDetails")
                bottom = membership.mapToItem(details, membership.boundingRect().bottomLeft()).y()
                assert bottom <= details.height() + 1, (bottom, details.height())
                click(visible("speedTab"))
                assert not evaluate("window.stateInfoVisible")
                assert visible("speedTab").property("checked")
                expected_title = "PyTrain — " + ("Train" if scope == "TRAIN" else "Engine") + " Speed/Vol"
                assert window.property("title") == expected_title
                click(visible("cabInfoTab"))
                assert visible("cabInfoTab").property("checked")
                click(visible("driveTab"))
                assert not evaluate("window.stateInfoVisible")
                assert visible("driveTab").property("checked")
                click(visible("speedTab"))
                click(visible("cabInfoTab"))
                click(visible("closeStateInfoButton"))
                assert visible("driveTab").property("checked"), "Close must always return to Controls"
                evaluate('window.engineCatalogVisible = true; window.openStateInfo("' + scope + '", 1, true)')
                pump_events(60)
                if scope == "ENGINE":
                    assert visible("closeStateInfoButton").property("text") == "Cancel"
                    click(visible("closeStateInfoButton"))
                    assert not evaluate("window.stateInfoVisible")
                    assert evaluate("window.engineCatalogVisible"), "Canceling record creation must retain the roster"
                    evaluate('window.engineCatalogVisible = false')
                else:
                    click(visible("closeStateInfoButton"))
                    assert not evaluate("window.stateInfoVisible || window.engineCatalogVisible")
                assert visible("driveTab").property("checked")

                evaluate('window.openStateInfo("' + scope + '", 1, false)')
                pump_events(60)
                click(visible("closeStateInfoButton"))
                assert not evaluate("window.stateInfoVisible")

                for destination in ("tab", "menu", "close"):
                    click(visible("cabInfoTab"))
                    editor = next(obj for obj in window.findChildren(QObject)
                                  if obj.objectName() == "stateInfoFieldEditor")
                    evaluate('openFor(root.record.identity.find(field => field.key === "number"))', editor)
                    pump_events(30)
                    entry = visible("stateInfoFieldEntry")
                    entry.setProperty("text", "1234")
                    if destination == "tab":
                        click(visible("driveTab"))
                    elif destination == "close":
                        # Exercise the footer Close signal while retaining the open editor draft.
                        evaluate("clicked()", visible("closeStateInfoButton"))
                        pump_events(60)
                    else:
                        evaluate('window.navigateFromMenu("Manage PyTrain")')
                    confirmation = next(obj for obj in window.findChildren(QObject)
                                        if obj.objectName() == "discardChangesConfirmation")
                    assert confirmation.property("visible")
                    assert evaluate("window.stateInfoVisible")
                    assert visible("cabInfoTab").property("checked")
                    click_label("Keep Editing")
                    assert evaluate("window.stateInfoVisible") and entry.property("text") == "1234"
                    if destination == "tab":
                        click(visible("driveTab"))
                    elif destination == "close":
                        # Exercise the footer Close signal while retaining the open editor draft.
                        evaluate("clicked()", visible("closeStateInfoButton"))
                        pump_events(60)
                    else:
                        evaluate('window.navigateFromMenu("Manage PyTrain")')
                    click_label("Discard")
                    assert not evaluate("window.stateInfoVisible")
                    if destination in ("tab", "close"):
                        assert visible("driveTab").property("checked")
                    else:
                        assert evaluate("window.manageVisible")
                        assert window.property("title") == "PyTrain — Manage PyTrain"
                        evaluate("window.manageVisible = false")
            for address, kind in ((50, "SENSOR"), (25, "AMC2"), (60, "TMCC"), (20, "ASC2")):
                evaluate('window.changeScope("ACCESSORY", false)')
                rows = evaluate('accessoryCatalogController.rows')
                row = next(row for row in rows if row["primaryTmccId"] == address)
                assert row["kind"] == kind, row
                evaluate('accessoryCatalog.accessoryRequested("' + row["key"] + '")')
                pump_events(100)
                artwork = visible("accessoryArtwork") if evaluate("accessoryOperatingView.hasArtwork") else None
                artwork_height = artwork.height() if artwork is not None else 0
                control_index = 1 if kind == "AMC2" else 0
                if kind == "AMC2":
                    slider_heights = []
                    for width, height in ((720, 1280), (1280, 800)):
                        window.resize(width, height)
                        pump_events(80)
                        synchronize = visible("amc2SynchronizeMotors")
                        controls = synchronize.parentItem()
                        scope_key = next(item for item in descendants(window.contentItem())
                                         if item.isVisible() and item.property("modelData") == "ENGINE")
                        scope_top = scope_key.mapToScene(QPointF(0, 0)).y()
                        bottom = controls.mapToScene(QPointF(0, controls.height())).y()
                        assert 0 <= scope_top - bottom <= 24, (
                            "AMC2 controls must use the space above scope navigation",
                            width, height, scope_top - bottom)
                        slider_heights.append(visible("amc2Slider1").height())
                        assert slider_heights[-1] >= 76
                        assert synchronize.mapToScene(QPointF(0, synchronize.height())).y() <= scope_top
                    assert slider_heights[0] > slider_heights[1] + 200, "Tall displays must expand both motor sliders"
                    window.resize(720, 1280)
                    pump_events(80)
                if kind == "ASC2":
                    click(visible("accessoryDeviceControlTab1"))
                    pump_events(50)
                    click(visible("editRelayGroup"))
                    pump_events(50)
                    click(visible("asc2Relay1"))
                    for width, height in ((720, 1280), (639, 800)):
                        window.resize(width, height)
                        pump_events(80)
                        warning = visible("uncouplerRelayWarning")
                        bottom = warning.mapToScene(warning.boundingRect().bottomRight()).y()
                        scope_key = next(item for item in descendants(window.contentItem())
                                         if item.isVisible() and item.property("modelData") == "ENGINE")
                        scope_top = scope_key.mapToScene(QPointF(0, 0)).y()
                        assert bottom <= scope_top, (width, height, bottom, scope_top)
                    window.resize(720, 1280)
                    pump_events(80)
                    click(visible("accessoryDeviceControlTab0"))
                    confirmation = next(obj for obj in window.findChildren(QObject)
                                        if obj.objectName() == "discardChangesConfirmation")
                    assert confirmation.property("visible")
                    assert visible("accessoryDeviceControlTab1").property("checked")
                    click_label("Keep Editing")
                    assert visible("applyRelayGroup").property("enabled")
                    click(visible("accessoryDeviceInfoTab"))
                    assert confirmation.property("visible")
                    click_label("Discard")
                    assert visible("accessoryDeviceInfoTab").property("checked")
                    click(visible("accessoryDeviceControlTab0"))
                    click(visible("configureAccessoryDevice"))
                    pump_events(80)
                    assert evaluate("accessoryLcsConfig.visible")
                    assert evaluate("accessoryLcsConfig.page") == 1
                    assert evaluate("accessoryLcsConfig.controller.deviceKey") == "asc2"
                    assert evaluate("accessoryLcsConfig.controller.baseId") == 20
                    assert evaluate("accessoryLcsConfig.controller.modeKey") == "acc_1"
                    evaluate("accessoryLcsConfig.close()")
                    pump_events(40)
                if artwork is not None:
                    for gesture in ("double_click", "hold"):
                        point = artwork.mapToScene(artwork.boundingRect().center()).toPoint()
                        if gesture == "hold":
                            QTest.mousePress(window, Qt.LeftButton, pos=point)
                            pump_events(900)
                            QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                        else:
                            QTest.mouseClick(window, Qt.LeftButton, pos=point)
                            pump_events(30)
                            QTest.mouseClick(window, Qt.LeftButton, pos=point)
                        pump_events(80)
                        assert visible("accessoryDeviceInfoTab").property("checked"), (kind, gesture)
                        click(visible("accessoryDeviceControlTab0"))
                click(visible("accessoryDeviceInfoTab"))
                assert evaluate("window.stateInfoVisible && window.stateInfoFromTab")
                assert visible("accessoryDeviceInfoTab").property("checked")
                info_tab = visible("accessoryDeviceInfoTab")
                info_panel = visible("accessoryDeviceStateInfo")
                tab_bottom = info_tab.mapToScene(info_tab.boundingRect().bottomLeft()).y()
                info_top = info_panel.mapToScene(info_panel.boundingRect().topLeft()).y()
                assert 0 <= info_top - tab_bottom <= 5, (kind, info_top, tab_bottom)
                assert visible("accessoryDeviceControlTab0").isVisible()
                assert not any(item.isVisible() for item in descendants(window.contentItem())
                               if item.objectName() == "closeStateInfoButton")
                if kind in ("AMC2", "SENSOR", "ASC2", "BPC2", "TMCC"):
                    for width, height in ((720, 1280), (639, 800)):
                        window.resize(width, height)
                        pump_events(100)
                        panel = visible("accessoryDeviceStateInfo")
                        check_clear_geometry(panel, kind, width, height)
                        assert visible("accessoryBackButton").property("beveled")
                        assert not panel.property("scrollable")
                        assert not any(item.isVisible() for item in descendants(panel)
                                       if item.objectName() == "stateInfoScrollingDetails")
                        footer = visible("stateInfoFooter")
                        footer_top = footer.mapToScene(footer.boundingRect().topLeft()).y()
                        for section in descendants(panel):
                            if section.isVisible() and section.objectName() in (
                                    "lcsBoardInformation", "lcsDeviceConfiguration", "accessoryRoadNumber"):
                                bottom = section.mapToScene(section.boundingRect().bottomLeft()).y()
                                assert bottom <= footer_top, (
                                    kind, width, height, section.objectName(), bottom, footer_top)
                        name_top = visible("accessoryRoadName").mapToScene(QPointF(0, 0)).y()
                        panel_top = panel.mapToScene(QPointF(0, 0)).y()
                        assert name_top >= panel_top
                    window.resize(720, 1280)
                    pump_events(100)
                else:
                    assert artwork is None or artwork.height() == artwork_height
                wait_info()
                entry = visible("accessoryRoadName")
                assert entry.property("text") == "Accessory " + str(address)
                entry.setProperty("text", "Unsaved accessory name")
                click(visible("accessoryDeviceControlTab" + str(control_index)))
                confirmation = next(obj for obj in window.findChildren(QObject)
                                    if obj.objectName() == "discardChangesConfirmation")
                assert confirmation.property("visible")
                click_label("Keep Editing")
                assert visible("accessoryDeviceInfoTab").property("checked")
                assert entry.property("text") == "Unsaved accessory name"
                click(visible("accessoryDeviceControlTab" + str(control_index)))
                click_label("Discard")
                assert not evaluate("window.stateInfoVisible")
                assert visible("accessoryDeviceControlTab" + str(control_index)).property("checked")
                assert store.get_state(CommandScope.ACC, address).comp_data.road_name == "Accessory " + str(address)
                click(visible("accessoryDeviceInfoTab"))
                wait_info()
                if kind == "SENSOR":
                    visible("accessoryRoadName").setProperty("text", "Another draft")
                    evaluate('window.navigateFromMenu("Manage PyTrain")')
                    assert confirmation.property("visible")
                    click_label("Keep Editing")
                    assert evaluate("window.stateInfoVisible")
                    evaluate('window.navigateFromMenu("Manage PyTrain")')
                    click_label("Discard")
                    assert evaluate("window.manageVisible")
                    evaluate("window.manageVisible = false")
                else:
                    QTest.keyClick(window, Qt.Key_Escape)
                    pump_events(60)
                    assert not evaluate("window.stateInfoVisible")
                    assert visible("accessoryDeviceControlTab" + str(control_index)).property("checked")

            # Roster Edit and standalone StateInfo share the same fixed layout.
            for address in (1, 30):
                evaluate('window.openStateInfo("ACC", ' + str(address) + ', false)')
                pump_events(60)
                for width, height in ((720, 1280), (639, 800)):
                    window.resize(width, height)
                    pump_events(60)
                    panel = visible("accessoryRoadName").parentItem()
                    while panel.objectName() != "stateInfoDetails":
                        panel = panel.parentItem()
                    for section in descendants(panel):
                        if section.isVisible() and section.objectName() == "lcsBoardInformation":
                            bottom = section.mapToItem(panel, section.boundingRect().bottomLeft()).y()
                            assert bottom <= panel.height() + 1, (address, width, height, bottom, panel.height())
                window.resize(720, 1280)
                pump_events(60)
                click(visible("closeStateInfoButton"))

            evaluate('window.navigateFromMenu("Route Builder")')
            pump_events(60)
            assert window.property("title") == "PyTrain — Route Builder"
            assert visible("routeBuilderAddButton").property("beveled") is False
            route_footer = visible("routeBuilderFooter")
            route_buttons = [item for item in route_footer.childItems()
                             if item.isVisible() and item.metaObject().indexOfSignal("clicked()") >= 0]
            assert len(route_buttons) == 3
            route_widths = [button.width() for button in route_buttons]
            assert max(route_widths) - min(route_widths) <= 1
            assert len({button.height() for button in route_buttons}) == 1
            evaluate('window.navigateFromMenu("LCS Device Manager")')
            pump_events(60)
            assert window.property("title") == "PyTrain — LCS Device Manager"
            evaluate('window.changeScope("SWITCH", false)')
            assert window.property("title") == "PyTrain — Switches"
            evaluate('window.changeScope("ACCESSORY", false)')
            assert window.property("title") == "PyTrain — Accessories"
        except Exception as error:
            traceback.print_exc()
            failures.append(error)
        finally:
            app.exit(1 if failures else 0)

    QTimer.singleShot(150, checks)
    return app

with (
    patch("PySide6.QtGui.QGuiApplication", side_effect=app_factory),
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch("pytrain_ui.qt.session.restore_engine", return_value=None),
    patch("pytrain_ui.qt.session.save_engine"),
    patch("pytrain.protocol.command_req.CommandReq.send"),
    patch("pytrain.comm.comm_buffer.CommBuffer.build", return_value=Mock()),
    patch("pytrain.pdi.base_req.BaseReq.process_sync_reqs"),
):
    result = run_cab(CommandScope.ENGINE, 1, [])
sys.exit(result)
"""


# Keep this native Qt application scenario isolated and retain its own subprocess diagnostics.
# noinspection DuplicatedCode
@pytest.mark.qt_gui
def test_cab_and_accessory_info_tabs_preserve_navigation_and_confirm_discard() -> None:
    pytest.importorskip("PySide6")
    result = subprocess.run(
        [sys.executable, "-c", INFO_TABS_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("Binding loop detected", "TypeError:", "ReferenceError:"):
        assert diagnostic not in result.stderr, result.stderr
