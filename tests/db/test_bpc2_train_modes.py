"""BPC2 district ownership and power feedback remain separate from locomotive state."""

import pytest

from src.pytrain.comm.command_listener import SYNCING, SYNC_COMPLETE
from src.pytrain.controls.lcs_id_map import trains
from src.pytrain.db.component_state import ComponentState
from src.pytrain.db.component_state_store import ComponentStateStore
from src.pytrain.pdi.asc2_req import Asc2Req
from src.pytrain.pdi.bpc2_req import Bpc2Req
from src.pytrain.pdi.constants import Asc2Action, Bpc2Action, PdiCommand
from src.pytrain.pdi.pdi_device import Bpc2DeviceConfig
from src.pytrain.pdi.pdi_req import PdiReq
from src.pytrain.protocol.command_req import CommandReq
from src.pytrain.protocol.constants import CommandScope
from src.pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum


@pytest.fixture
def power_store(monkeypatch):
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    monkeypatch.setattr("src.pytrain.comm.comm_buffer.CommBuffer.is_server", lambda: False)
    monkeypatch.setattr(ComponentState, "request_config", lambda _state, _command: None)
    return ComponentStateStore.build()


def config(mode=0, address=20):
    return Bpc2Req(Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=mode, restore=True).as_bytes)


def feedback(address, value, mode=0, command=PdiCommand.BPC2_RX):
    action = Bpc2Action.CONTROL1 if mode == 0 else Bpc2Action.CONTROL3
    if value is None:
        # This reply deliberately has no power byte; constructing RX with state=None defaults to zero.
        # noinspection PyProtectedMember
        body, checksum = PdiReq._calculate_checksum(command.as_bytes + bytes([address]) + action.as_bytes)
        return Bpc2Req(bytes([0xD1]) + body + checksum + bytes([0xDF]))
    return Bpc2Req(Bpc2Req(address, command, action, state=value).as_bytes)


def metadata(action, address=20):
    payload = {
        Bpc2Action.INFO: bytes([17, 8, 5, 120]),
        Bpc2Action.FIRMWARE: bytes([2, 9, 1]),
        Bpc2Action.STATUS: bytes([17, 8, 5]),
    }[action]
    # Independent reply payloads exercise common-field decoding from the wire.
    # noinspection PyProtectedMember
    body, checksum = PdiReq._calculate_checksum(bytes([PdiCommand.BPC2_RX, address, action.bits]) + payload)
    return Bpc2Req(bytes([0xD1]) + body + checksum + bytes([0xDF]))


@pytest.mark.parametrize("mode,scope", [(0, CommandScope.TRAIN), (2, CommandScope.ACC)])
@pytest.mark.parametrize("after_sync", [False, True])
def test_config_owns_all_eight_ports_before_feedback(power_store, mode, scope, after_sync):
    power_store(SYNCING)
    if after_sync:
        power_store(SYNC_COMPLETE)
    packet = config(mode)
    power_store(packet)
    if not after_sync:
        power_store(SYNC_COMPLETE)
    board = power_store.query(scope, 20)
    for offset in range(8):
        state = power_store.query(scope, 20 + offset)
        assert state.is_bpc2 and state.is_power_district and state.is_lcs
        assert not state.is_deletable
        assert state.parent_id == 20 and state.port == offset + 1 and state.mode == mode
        assert state.parent is (board if offset else None)
        assert not state.is_aux_on and not state.is_aux_off
    wrapper = Bpc2DeviceConfig(packet)
    assert wrapper.scope == scope and wrapper.state is board
    assert wrapper.config.restore
    assert [request.tmcc_id for request in wrapper.state_requests[2:]] == list(range(20, 28))
    assert all(request.scope == scope for request in wrapper.state_requests)
    action = Bpc2Action.CONTROL1 if mode == 0 else Bpc2Action.CONTROL3
    assert all(request.action == action for request in wrapper.state_requests[2:])
    assert trains(store=power_store) == []


@pytest.mark.parametrize("mode,scope", [(0, CommandScope.TRAIN), (2, CommandScope.ACC)])
def test_each_district_feedback_changes_only_its_own_power_and_survives_reload(power_store, mode, scope):
    power_store(config(mode))
    original = [power_store.query(scope, address) for address in range(20, 28)]
    for address in range(20, 28):
        power_store(feedback(address, 1, mode))
        for other in range(20, 28):
            state = power_store.query(scope, other)
            assert state.is_aux_on is (other <= address)
            assert not state.is_aux_off
    power_store(config(mode))
    for offset, state in enumerate(original):
        assert power_store.query(scope, 20 + offset) is state
        power_store(feedback(20 + offset, 0, mode))
        assert state.is_aux_off and not state.is_aux_on


@pytest.mark.parametrize("mode,scope", [(0, CommandScope.TRAIN), (2, CommandScope.ACC)])
def test_queries_set_requests_and_empty_replies_do_not_fabricate_power(power_store, mode, scope):
    power_store(config(mode))
    state = power_store.query(scope, 21)
    for packet in (
        feedback(21, None, mode, PdiCommand.BPC2_GET),
        feedback(21, 1, mode, PdiCommand.BPC2_SET),
        feedback(21, None, mode),
    ):
        power_store(packet)
        assert not state.is_aux_on and not state.is_aux_off
    power_store(feedback(21, 1, mode))
    power_store(feedback(21, None, mode))
    power_store(feedback(21, 0, mode, PdiCommand.BPC2_SET))
    assert state.is_aux_on and not state.is_aux_off
    # The device's RX response to the Off SET completes the operation; no extra GET is required.
    power_store(feedback(21, 0, mode))
    assert state.is_aux_off and not state.is_aux_on


@pytest.mark.parametrize("metadata_first", [False, True])
def test_board_metadata_uses_train_namespace_and_preserves_collocated_accessory(power_store, metadata_first):
    accessory = power_store.get_state(CommandScope.ACC, 20)
    accessory.initialize(CommandScope.ACC, 20)
    packets = [metadata(action) for action in (Bpc2Action.INFO, Bpc2Action.FIRMWARE, Bpc2Action.STATUS)]
    original = [(packet.scope, packet.as_bytes) for packet in packets]
    if metadata_first:
        for packet in packets:
            power_store(packet)
        assert power_store.query(CommandScope.TRAIN, 20) is None
    power_store(config())
    if not metadata_first:
        for packet in packets:
            power_store(packet)
    for address in range(20, 28):
        state = power_store.query(CommandScope.TRAIN, address)
        assert state.firmware == "2.9.1" and state.board_id == 17 and state.model == 5
        assert not state.is_aux_on and not state.is_aux_off
    assert power_store.query(CommandScope.ACC, 20) is accessory
    assert not accessory.is_bpc2 and accessory.firmware == "NA" and accessory.board_id is None
    assert [(packet.scope, packet.as_bytes) for packet in packets] == original
    assert Bpc2DeviceConfig(config()).state is power_store.query(CommandScope.TRAIN, 20)


def test_metadata_for_different_module_families_never_crosses_owners(power_store):
    power_store(metadata(Bpc2Action.FIRMWARE))
    power_store(Asc2Req(20, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=0))
    assert power_store.query(CommandScope.ACC, 20).firmware == "NA"
    power_store(config())
    assert power_store.query(CommandScope.TRAIN, 20).firmware == "2.9.1"


def test_sync_retires_unresolved_board_metadata_and_halt_turns_off_all_train_districts(power_store):
    power_store(metadata(Bpc2Action.FIRMWARE))
    power_store(SYNCING)
    power_store(config())
    power_store(SYNC_COMPLETE)
    for address in range(20, 28):
        state = power_store.query(CommandScope.TRAIN, address)
        assert state.firmware == "NA"
        power_store(feedback(address, 1))
    power_store(CommandReq.build(TMCC1HaltCommandEnum.HALT))
    assert all(power_store.query(CommandScope.TRAIN, address).is_aux_off for address in range(20, 28))


def test_highest_supported_base_has_eight_independent_train_ports(power_store):
    power_store(config(address=91))
    for address in range(91, 99):
        state = power_store.query(CommandScope.TRAIN, address)
        assert state.parent_id == 91 and state.port == address - 90
        assert state.is_bpc2 and not state.is_deletable
        power_store(feedback(address, address % 2))
        assert state.is_aux_on is (address % 2 == 1)
        assert state.is_aux_off is (address % 2 == 0)


def test_retired_metadata_replay_cannot_cross_a_new_sync(power_store, monkeypatch):
    from threading import Event, Thread

    entered, release = Event(), Event()
    failures = []
    power_store(metadata(Bpc2Action.FIRMWARE))
    # Pause the actual extracted replay so the reset occurs at a known lifecycle boundary.
    # noinspection PyProtectedMember
    replay = power_store._replay_lcs_metadata

    def held_replay(packet, owner, epoch):
        entered.set()
        assert release.wait(2), "The staged BPC2 replay was not released"
        replay(packet, owner, epoch)

    def configure():
        try:
            power_store(config())
        except BaseException as error:
            failures.append(error)

    monkeypatch.setattr(power_store, "_replay_lcs_metadata", held_replay)
    worker = Thread(target=configure)
    try:
        worker.start()
        assert entered.wait(2), "CONFIG did not extract the staged BPC2 metadata"
        power_store(SYNCING)
        release.set()
        worker.join(2)
        assert not worker.is_alive() and not failures
        assert power_store.query(CommandScope.TRAIN, 20).firmware == "NA"
        monkeypatch.setattr(power_store, "_replay_lcs_metadata", replay)
        power_store(config())
        assert power_store.query(CommandScope.TRAIN, 20).firmware == "NA"
    finally:
        release.set()
        worker.join(2)
    assert not worker.is_alive()
