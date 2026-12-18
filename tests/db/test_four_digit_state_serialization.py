"""State synchronization preserves four-digit engine and train identity."""

import pytest

from src.pytrain.db.engine_state import EngineState, TrainState
from src.pytrain.pdi.constants import PdiCommand
from src.pytrain.pdi.d4_req import D4Req
from src.pytrain.protocol.command_req import CommandReq
from src.pytrain.protocol.constants import CommandScope
from src.pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from src.pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum


# Cached aliases and record numbers must be seeded to reproduce the failing snapshot.
# noinspection PyProtectedMember
@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
@pytest.mark.parametrize("address", [100, 737, 3233, 5038, 9999])
@pytest.mark.parametrize("record_no", [None, 0, 17])
@pytest.mark.parametrize(
    "cached, expected",
    [
        (TMCC1EngineCommandEnum.START_UP_IMMEDIATE, TMCC2EngineCommandEnum.START_UP_IMMEDIATE),
        (TMCC1EngineCommandEnum.SHUTDOWN_IMMEDIATE, TMCC2EngineCommandEnum.SHUTDOWN_IMMEDIATE),
    ],
)
def test_four_digit_snapshot_serializes_cached_startup_and_shutdown(scope, address, record_no, cached, expected):
    state = EngineState(scope) if scope == CommandScope.ENGINE else TrainState(scope)
    state.initialize(scope, address)
    state._address = address
    state._start_stop = cached
    state._d4_rec_no = record_no

    packets = state.as_bytes()

    assert state.stop_start is cached
    if record_no is not None:
        record = D4Req(packets.pop(0))
        assert record.record_no == record_no
        assert record.pdi_command == (PdiCommand.D4_ENGINE if scope == CommandScope.ENGINE else PdiCommand.D4_TRAIN)
        assert record.tmcc_id == address
    assert len(packets) == 1
    command = CommandReq.from_bytes(packets[0], is_tmcc4=True)
    assert command.command is expected
    assert command.address == address
    assert command.scope == scope


# Seed the cached TMCC1 aliases to verify the existing two-digit replay contract.
# noinspection PyProtectedMember
@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
@pytest.mark.parametrize(
    "cached, number", [(TMCC1EngineCommandEnum.START_UP_IMMEDIATE, 3), (TMCC1EngineCommandEnum.SHUTDOWN_IMMEDIATE, 5)]
)
def test_two_digit_snapshot_retains_aux1_prefixed_numeric_startup_and_shutdown(scope, cached, number):
    state = EngineState(scope) if scope == CommandScope.ENGINE else TrainState(scope)
    state.initialize(scope, 7)
    state._address = 7
    state._start_stop = cached

    packets = state.as_bytes()

    commands = [CommandReq.from_bytes(packet) for packet in packets[1:]]
    assert len(commands) == 2
    assert commands[0].command is TMCC1EngineCommandEnum.AUX1_OPTION_ONE
    assert commands[1].command is TMCC1EngineCommandEnum.NUMERIC
    assert commands[1].data == number
    assert all(command.address == 7 and command.scope == scope for command in commands)
