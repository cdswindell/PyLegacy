"""ASC2 switch modes preserve module ownership and authoritative position feedback."""

from threading import Event, Thread

import pytest

from src.pytrain.comm.command_listener import SYNC_COMPLETE, SYNCING
from src.pytrain.controls.lcs_device_registry import ASC2
from src.pytrain.controls.lcs_sequence_builder import build_program
from src.pytrain.db.comp_data import AccessoryData, RouteData
from src.pytrain.db.component_state import ComponentState, RouteState, SwitchState
from src.pytrain.db.component_state_store import ComponentStateStore
from src.pytrain.db.components import RouteComponent
from src.pytrain.db.validation import Record, StateValidator
from src.pytrain.pdi.asc2_req import Asc2Req
from src.pytrain.pdi.base_req import BaseReq
from src.pytrain.pdi.constants import Asc2Action, PdiCommand
from src.pytrain.pdi.pdi_device import Acs2DeviceConfig
from src.pytrain.pdi.pdi_req import PdiReq
from src.pytrain.protocol.command_req import CommandReq
from src.pytrain.protocol.constants import CommandScope
from src.pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SwitchCommandEnum


@pytest.fixture
def switch_store(monkeypatch):
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    monkeypatch.setattr("src.pytrain.comm.comm_buffer.CommBuffer.is_server", lambda: False)
    monkeypatch.setattr(ComponentState, "request_config", lambda _state, _command: None)
    return ComponentStateStore.build()


def config_packet(address=20, mode=3):
    return Asc2Req(Asc2Req(address, PdiCommand["ASC2_RX"], Asc2Action.CONFIG, mode=mode, delay=0.25).as_bytes)


def feedback_packet(address, position, mode=3):
    action = Asc2Action.CONTROL5 if mode == 3 else Asc2Action.CONTROL4
    return Asc2Req(Asc2Req(address, PdiCommand["ASC2_RX"], action, values=position).as_bytes)


@pytest.mark.parametrize("mode", [2, 3])
@pytest.mark.parametrize("after_sync", [False, True])
def test_switch_config_establishes_all_port_identity_without_inventing_positions(switch_store, mode, after_sync):
    switch_store(SYNCING)
    if after_sync:
        switch_store(SYNC_COMPLETE)
    config = config_packet(mode=mode)
    switch_store(config)
    if not after_sync:
        switch_store(SYNC_COMPLETE)
    parent = switch_store.query(CommandScope.SWITCH, 20)
    for offset in range(4):
        state = switch_store.query(CommandScope.SWITCH, 20 + offset)
        assert isinstance(state, SwitchState)
        assert state.parent_id == 20 and state.port == offset + 1
        assert state.parent is (parent if offset else None)
        assert state.is_asc2 and state.is_lcs and not state.is_deletable
        assert state.mode == mode
        assert state.is_unknown and not state.is_thru and not state.is_out
    assert switch_store.addresses(CommandScope.ACC) == set()
    wrapper = Acs2DeviceConfig(config)
    assert wrapper.scope == CommandScope.SWITCH and wrapper.state is parent
    assert (
        StateValidator(
            [Record.capture(switch_store.query(CommandScope.SWITCH, address)) for address in range(20, 24)],
            [wrapper],
        ).run_devices()
        == []
    )


@pytest.mark.parametrize("mode", [2, 3])
def test_each_switch_port_accepts_actual_feedback_and_config_refresh_preserves_it(switch_store, mode):
    switch_store(config_packet(mode=mode))
    original = []
    for offset in range(4):
        address = 20 + offset
        switch_store(feedback_packet(address, offset % 2, mode))
        state = switch_store.query(CommandScope.SWITCH, address)
        assert isinstance(state, SwitchState)
        assert state.is_thru is (offset % 2 == 0)
        assert state.is_out is (offset % 2 == 1)
        original.append(state)
    switch_store(config_packet(mode=mode))
    switch_store(SYNC_COMPLETE)
    for offset, state in enumerate(original):
        assert switch_store.query(CommandScope.SWITCH, 20 + offset) is state
        assert state.parent_id == 20 and state.mode == mode
        assert state.is_thru is (offset % 2 == 0)


@pytest.mark.parametrize("mode", [2, 3])
def test_switch_get_and_metadata_do_not_change_confirmed_position(switch_store, mode):
    switch_store(config_packet(mode=mode))
    switch_store(feedback_packet(20, 0, mode))
    state = switch_store.query(CommandScope.SWITCH, 20)
    action = Asc2Action.CONTROL5 if mode == 3 else Asc2Action.CONTROL4
    for request in (
        config_packet(mode=mode),
        Asc2Req(Asc2Req(20, PdiCommand.ASC2_GET, action).as_bytes),
        Asc2Req(20, PdiCommand.ASC2_SET, action, values=1),
        Asc2Req(20, PdiCommand["ASC2_RX"], Asc2Action.CONFIG, mode=mode, values=1),
        Asc2Req(20, PdiCommand["ASC2_RX"], Asc2Action.INFO, scope=CommandScope.SWITCH),
        Asc2Req(20, PdiCommand["ASC2_RX"], Asc2Action.FIRMWARE, scope=CommandScope.SWITCH),
    ):
        switch_store(request)
        assert state.is_thru and not state.is_out


def test_latching_switch_feedback_updates_routes_and_pending_commands_do_not_confirm_position(switch_store):
    switch_store(config_packet())
    route = RouteData(None, 1)
    route.road_name = "Latching switch route"
    route.components = [RouteComponent(20, 0), RouteComponent(23, 1)]
    packet = BaseReq(1, PdiCommand.BASE_MEMORY, scope=CommandScope.ROUTE, data_bytes=route.as_bytes())
    switch_store(BaseReq(packet.as_bytes))
    state = switch_store.query(CommandScope.ROUTE, 1)
    assert isinstance(state, RouteState)
    assert state.is_unknown and not state.is_aligned
    switch_store(feedback_packet(20, 0))
    switch_store(feedback_packet(23, 1))
    assert state.is_aligned
    # TMCC requests cannot replace PDI-confirmed positions on an LCS-backed switch.
    switch_store(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 23))
    assert state.is_aligned
    switch_store(feedback_packet(23, 0))
    assert not state.is_aligned and not state.is_unknown


@pytest.mark.parametrize("mode", [2, 3])
def test_switch_discovery_queries_use_the_mode_scope_and_correct_feedback_action(switch_store, mode):
    config = config_packet(mode=mode)
    switch_store(config)
    wrapper = Acs2DeviceConfig(config)
    requests = wrapper.state_requests
    assert [request.action for request in requests[:2]] == [Asc2Action.FIRMWARE, Asc2Action.INFO]
    assert all(request.scope == CommandScope.SWITCH for request in requests)
    assert [request.tmcc_id for request in requests[2:]] == [20, 21, 22, 23]
    action = Asc2Action.CONTROL5 if mode == 3 else Asc2Action.CONTROL4
    assert all(request.action == action for request in requests[2:])
    for request in requests[2:]:
        decoded = Asc2Req(request.as_bytes)
        assert decoded.scope == CommandScope.SWITCH
        assert decoded.is_thru is None and decoded.is_out is None
        assert decoded.action == action


def test_latching_port_boundary_and_overlap_do_not_steal_another_module(switch_store):
    switch_store(config_packet(95))
    assert switch_store.addresses(CommandScope.SWITCH) == {95, 96, 97, 98}
    assert all(switch_store.query(CommandScope.SWITCH, address).parent_id == 95 for address in range(95, 99))
    mode = ASC2.mode("sw_latching")
    assert mode.max_base == 95
    assert build_program(ASC2, mode, 95).display == ["1. SW 95 SET", "2. AUX2 (latching)"]
    with pytest.raises(ValueError):
        build_program(ASC2, mode, 96)
    for address in range(95, 99):
        before = {other: switch_store.query(CommandScope.SWITCH, other).state for other in range(95, 99)}
        switch_store(feedback_packet(address, address % 2))
        assert switch_store.query(CommandScope.SWITCH, address).is_out is (address % 2 == 1)
        assert all(
            switch_store.query(CommandScope.SWITCH, other).state is before[other]
            for other in range(95, 99)
            if other != address
        )
    switch_store(config_packet(24))
    other = switch_store.query(CommandScope.SWITCH, 24)
    switch_store(config_packet(22))
    assert switch_store.query(CommandScope.SWITCH, 23).parent_id == 22
    assert switch_store.query(CommandScope.SWITCH, 24) is other and other.parent is None
    assert switch_store.query(CommandScope.SWITCH, 25).parent is other
    assert switch_store.query(CommandScope.SWITCH, 100) is None


def test_latching_address_overflow_remains_a_validation_error(switch_store):
    config = config_packet(97)
    switch_store(config)
    records = [Record.capture(state) for state in switch_store.get_all(CommandScope.SWITCH)]
    findings = StateValidator(records, [Acs2DeviceConfig(config)]).run_devices()
    assert any("within 1 - 99; found: 97 - 100" in finding.message for finding in findings)
    assert switch_store.query(CommandScope.SWITCH, 100) is None


# This protocol fixture uses the real byte-stuffing/checksum encoder to create
# device metadata packets; Asc2Req deliberately has no metadata-reply builder.
# noinspection PyProtectedMember
def metadata_packet(action, address=20, error=False):
    payload = {
        Asc2Action.FIRMWARE: bytes([2, 9, 0]),
        Asc2Action.INFO: bytes([17, 4, 4, 120]),
        Asc2Action.STATUS: bytes([17, 4, 4]),
    }[action]
    packet = bytes([PdiCommand["ASC2_RX"], address, action.bits | (0x80 if error else 0)]) + payload
    stuffed, checksum = PdiReq._calculate_checksum(packet)
    return Asc2Req(bytes([0xD1]) + stuffed + checksum + bytes([0xDF]))


@pytest.mark.parametrize("mode", [0, 1, 2, 3])
@pytest.mark.parametrize("metadata_first", [False, True])
def test_board_metadata_is_owned_by_configured_scope_without_rewriting_shared_packets(
    switch_store, mode, metadata_first
):
    packets = [metadata_packet(action) for action in (Asc2Action.FIRMWARE, Asc2Action.INFO, Asc2Action.STATUS)]
    original = [packet.as_bytes for packet in packets]
    if metadata_first:
        for packet in packets:
            switch_store(packet)
        assert switch_store.query(CommandScope.ACC, 20) is None
        assert switch_store.query(CommandScope.SWITCH, 20) is None
    switch_store(config_packet(mode=mode))
    if not metadata_first:
        for packet in packets:
            switch_store(packet)
    scope = CommandScope.SWITCH if mode in {2, 3} else CommandScope.ACC
    count = 4 if mode in {2, 3} else 8 if mode == 0 else 1
    for address in range(20, 20 + count):
        state = switch_store.query(scope, address)
        assert state.firmware == "2.9.0" and state.board_id == 17 and state.model == 4
        assert state.parent_id == 20
        if scope == CommandScope.SWITCH:
            assert state.is_unknown
    if scope == CommandScope.SWITCH:
        assert switch_store.addresses(CommandScope.ACC) == set()
    assert [packet.as_bytes for packet in packets] == original
    assert all(packet.scope == CommandScope.ACC for packet in packets)


def test_switch_board_metadata_preserves_an_unrelated_accessory_at_the_same_address(switch_store):
    data = AccessoryData(None, 20)
    data.road_name = "Independent Accessory"
    data.road_name_len = len(data.road_name)
    packet = BaseReq(20, PdiCommand.BASE_MEMORY, scope=CommandScope.ACC, data_bytes=data.as_bytes())
    switch_store(BaseReq(packet.as_bytes))
    accessory = switch_store.query(CommandScope.ACC, 20)
    assert accessory.road_name == "Independent Accessory"
    for packet in (metadata_packet(Asc2Action.INFO), metadata_packet(Asc2Action.FIRMWARE)):
        switch_store(packet)
    switch_store(config_packet())
    assert switch_store.query(CommandScope.ACC, 20) is accessory
    assert accessory.road_name == "Independent Accessory"
    assert not accessory.is_lcs and accessory.firmware == "NA" and accessory.board_id is None
    assert switch_store.query(CommandScope.SWITCH, 20).firmware == "2.9.0"


def test_sync_start_discards_staged_metadata_and_new_feedback_repopulates_the_current_owner(switch_store):
    switch_store(metadata_packet(Asc2Action.INFO))
    switch_store(metadata_packet(Asc2Action.FIRMWARE))
    switch_store(SYNCING)
    switch_store(config_packet())
    state = switch_store.query(CommandScope.SWITCH, 20)

    def metadata_values():
        current = switch_store.query(CommandScope.SWITCH, 20)
        return current.firmware, current.board_id

    assert metadata_values() == ("NA", None)
    switch_store(metadata_packet(Asc2Action.FIRMWARE))
    switch_store(metadata_packet(Asc2Action.INFO))
    assert metadata_values() == ("2.9.0", 17)
    switch_store(config_packet(mode=2))
    assert switch_store.query(CommandScope.SWITCH, 20) is state
    assert state.mode == 2 and state.firmware == "2.9.0" and state.is_unknown


@pytest.mark.parametrize("action", [Asc2Action.FIRMWARE, Asc2Action.INFO, Asc2Action.STATUS])
def test_error_and_invalid_address_metadata_never_poison_the_owned_board(switch_store, action):
    switch_store(config_packet())
    switch_store(metadata_packet(action, error=True))
    state = switch_store.query(CommandScope.SWITCH, 20)
    assert state.firmware == "NA" and state.board_id is None
    for address in (0, 100):
        switch_store(metadata_packet(action, address))
        assert switch_store.query(CommandScope.ACC, address) is None
        assert switch_store.query(CommandScope.SWITCH, address) is None
    switch_store(config_packet())
    assert state.firmware == "NA" and state.board_id is None


# Intercept the real replay boundary to force a sync reset after extraction.
# Protected access is necessary to exercise that exact interleaving.
# noinspection PyProtectedMember
def test_sync_reset_retires_extracted_metadata_without_recaching_it(switch_store, monkeypatch):
    entered, release = Event(), Event()
    errors = []
    switch_store(metadata_packet(Asc2Action.FIRMWARE))
    replay = switch_store._replay_asc2_metadata

    def held_replay(metadata, config, epoch):
        entered.set()
        assert release.wait(2), "The controlled replay was not released"
        replay(metadata, config, epoch)

    def configure():
        try:
            switch_store(config_packet())
        except BaseException as error:
            errors.append(error)

    monkeypatch.setattr(switch_store, "_replay_asc2_metadata", held_replay)
    worker = Thread(target=configure)
    try:
        worker.start()
        assert entered.wait(2), "The real CONFIG path did not extract its metadata"
        switch_store(SYNCING)
        release.set()
        worker.join(2)
        assert not worker.is_alive() and not errors
        assert switch_store.query(CommandScope.SWITCH, 20).firmware == "NA"
        monkeypatch.setattr(switch_store, "_replay_asc2_metadata", replay)
        switch_store(config_packet())
        assert switch_store.query(CommandScope.SWITCH, 20).firmware == "NA"
        switch_store(metadata_packet(Asc2Action.FIRMWARE))
        assert switch_store.query(CommandScope.SWITCH, 20).firmware == "2.9.0"
    finally:
        release.set()
        worker.join(2)
    assert not worker.is_alive()
