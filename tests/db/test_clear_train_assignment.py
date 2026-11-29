"""Clear onboard train assignments with Lionel's timing and database cleanup."""

import sched
from unittest.mock import Mock

import pytest

from pytrain.comm.comm_buffer import CommBuffer, DelayHandler
from pytrain.db import engine_state as engine_module
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.comp_data import EngineData
from pytrain.db.engine_state import EngineState
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import D4Action, PdiCommand
from pytrain.pdi.d4_req import D4Req
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope, LEGACY_CONTROL_TYPE
from pytrain.protocol.multibyte.dcds_command_req import VariableCommandReq
from pytrain.protocol.multibyte.multibyte_constants import (
    TMCC2DcdsCommandEnum,
    TMCC2MaskingControl,
    TMCC2R4LCEnum,
    TMCC2LashupCommandEnum,
    UnitAssignment,
)
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum


@pytest.fixture(autouse=True)
def refresh_callbacks(monkeypatch):
    callbacks = []

    def make_timer(delay, callback):
        handle = Mock()
        callbacks.append((delay, callback, handle))
        return handle

    # Patch the imported threading.Timer alias while retaining the attribute-existence check.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(engine_module, "Timer", make_timer)
    return callbacks


def run_refresh(callbacks, expected_delay):
    assert len(callbacks) == 1
    delay, callback, handle = callbacks[0]
    assert delay == pytest.approx(expected_delay)
    assert handle.daemon is True
    handle.start.assert_called_once_with()
    callback()


@pytest.fixture
def transmissions(monkeypatch):
    recorded = []

    def record(packet, **options):
        recorded.append((packet, options))

    monkeypatch.setattr(CommandReq, "send", record)
    monkeypatch.setattr(PdiReq, "send", record)
    return recorded


def assert_reset_prelude(transmissions, address, initial_delay):
    masking, masking_options = transmissions[0]
    assert isinstance(masking, CommandReq)
    assert masking.command is TMCC2MaskingControl.DEFAULT_DEFAULT
    assert masking.address == address
    assert masking.scope is CommandScope.ENGINE
    assert masking.as_bytes[0] == 0xF8
    assert masking.as_bytes[2] == 0x76  # Fixed-word encoding of masking parameter 0x36.
    word_size = 7 if address > 99 else 3
    assert masking.as_bytes[word_size] == 0xFB
    assert masking.as_bytes[word_size + 2] == 0x0F
    assert masking_options == {"delay": initial_delay}
    factory, factory_options = transmissions[1]
    assert isinstance(factory, VariableCommandReq)
    assert factory.command is TMCC2DcdsCommandEnum.FACTORY_DEFAULT
    assert factory.command_id == 0xF000
    assert bytes(factory.data_bytes) == bytes.fromhex("ef be")
    decoded = CommandReq.from_bytes(factory.as_bytes)
    assert isinstance(decoded, VariableCommandReq)
    assert decoded.command_id == 0xF000
    assert bytes(decoded.data_bytes) == bytes.fromhex("ef be")
    assert decoded.address == address
    assert decoded.scope is CommandScope.ENGINE
    assert factory_options["delay"] == pytest.approx(initial_delay + 0.1)
    assert factory_options.get("repeat", 1) == 1


def assert_numeric_reset(transmission, address, legacy, initial_delay):
    numeric, options = transmission
    assert isinstance(numeric, CommandReq)
    assert numeric.command is (TMCC2EngineCommandEnum.NUMERIC if legacy else TMCC1EngineCommandEnum.NUMERIC)
    assert numeric.data == 0
    assert numeric.address == address
    assert numeric.scope is CommandScope.ENGINE
    assert options["delay"] == pytest.approx(initial_delay + 1.6)
    assert options.get("repeat", 1) == 1


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("initial_delay", [0.0, 1.25])
def test_two_digit_clear_follows_lionel_sequence_without_extra_assignments(
    transmissions, refresh_callbacks, legacy, initial_delay
):
    state = Mock(
        spec=EngineState,
        scope=CommandScope.ENGINE,
        tmcc_id=37,
        is_legacy=legacy,
        is_d4=False,
        record_no=None,
        _comp_data=EngineData(None, 37),
    )

    next_delay = EngineState.clear_train_data(state, delay=initial_delay)

    assert len(transmissions) == 5  # The refresh has not fired yet.
    run_refresh(refresh_callbacks, initial_delay + 2.6)
    assert len(transmissions) == 6
    assert_reset_prelude(transmissions[1:5], 37, initial_delay)
    clear, options = transmissions[3]
    assert isinstance(clear, CommandReq)
    assert clear.as_bytes == bytes.fromhex("f84b2c" if legacy else "fe12ac")
    assert clear.scope is CommandScope.ENGINE
    assert clear.address == 37
    assert options["repeat"] == 3
    assert options["delay"] == pytest.approx(initial_delay + 0.8)
    assert_numeric_reset(transmissions[4], 37, legacy, initial_delay)
    extra_commands = {
        TMCC2R4LCEnum.TRAIN_ADDRESS,
        TMCC2R4LCEnum.TRAIN_UNIT,
        TMCC1EngineCommandEnum.ASSIGN_TRAIN,
        TMCC1EngineCommandEnum.SINGLE_FORWARD,
    }
    assert not any(packet.command in extra_commands for packet, _ in transmissions if isinstance(packet, CommandReq))
    membership, options = transmissions[0]
    assert isinstance(membership, BaseReq)
    assert membership.scope is CommandScope.ENGINE
    assert membership.tmcc_id == 37
    assert membership.start == 0x1C
    assert membership.data_bytes == b"\xff\xff"
    assert options["delay"] == pytest.approx(initial_delay)
    refresh, refresh_options = transmissions[5]
    assert isinstance(refresh, BaseReq)
    assert refresh.pdi_command is PdiCommand.BASE_MEMORY
    assert refresh.scope is CommandScope.ENGINE
    assert refresh.tmcc_id == 37
    assert refresh.start == 0
    assert refresh.data_length == 0xC0
    assert refresh.data_bytes is None
    assert refresh_options == {}  # Timer callback sends immediately, outside the cancelable queue.
    assert next_delay == pytest.approx(initial_delay + 2.6)


@pytest.mark.parametrize("initial_delay", [0.0, 2.6])
def test_four_digit_clear_assigns_reserved_train_once_then_clears_references(
    transmissions, refresh_callbacks, initial_delay
):
    state = Mock(
        spec=EngineState,
        scope=CommandScope.ENGINE,
        tmcc_id=3233,
        is_legacy=True,
        is_d4=True,
        record_no=7,
        _comp_data=EngineData(None, 3233),
    )

    next_delay = EngineState.clear_train_data(state, delay=initial_delay)

    assert len(transmissions) == 6
    run_refresh(refresh_callbacks, initial_delay + 2.6)
    assert len(transmissions) == 7
    assert_reset_prelude(transmissions[2:6], 3233, initial_delay)
    assignment, options = transmissions[4]
    assert isinstance(assignment, VariableCommandReq)
    assert assignment.command is TMCC2LashupCommandEnum.ASSIGN_TRAIN
    assert assignment.address == 3233
    assert assignment.scope is CommandScope.ENGINE
    assert assignment.assigned_train_id == 1
    assert assignment.unit_assignment is UnitAssignment.SINGLE_FORWARD
    assert options["delay"] == pytest.approx(initial_delay + 0.8)
    assert options.get("repeat", 1) == 1
    assert_numeric_reset(transmissions[5], 3233, True, initial_delay)
    for (packet, options), offset, data in zip(
        transmissions[0:2], (0x1C, 0xB4), (b"\xff\xff", b"\xff\xff\xff"), strict=True
    ):
        assert isinstance(packet, D4Req)
        assert packet.scope is CommandScope.ENGINE
        assert packet.record_no == 7
        assert packet.start == offset
        assert packet.data_bytes == data
        assert options["delay"] == pytest.approx(initial_delay)
    refresh, refresh_options = transmissions[6]
    assert isinstance(refresh, D4Req)
    assert refresh.pdi_command is PdiCommand.D4_ENGINE
    assert refresh.action is D4Action.QUERY
    assert refresh.scope is CommandScope.ENGINE
    assert refresh.record_no == 7
    assert refresh.start == 0
    assert refresh.data_length == 0xC0
    assert refresh.data_bytes is None
    assert refresh_options == {}
    assert next_delay == pytest.approx(initial_delay + 2.6)


@pytest.mark.parametrize("address, count, next_delay", [(37, 4, 2.6), (3233, 4, 2.6)])
def test_clear_without_database_record_still_schedules_onboard_cleanup(
    transmissions, refresh_callbacks, address, count, next_delay
):
    state = Mock(spec=EngineState, scope=CommandScope.ENGINE, tmcc_id=address, is_legacy=True, _comp_data=None)

    assert EngineState.clear_train_data(state) == pytest.approx(next_delay)

    assert len(transmissions) == count
    assert refresh_callbacks == []
    assert all(isinstance(packet, CommandReq) for packet, _ in transmissions)
    assert_reset_prelude(transmissions, address, 0.0)
    assert_numeric_reset(transmissions[3], address, True, 0.0)


def test_clear_ignores_train_states(transmissions):
    state = Mock(spec=EngineState, scope=CommandScope.TRAIN)

    assert EngineState.clear_train_data(state, delay=2.0) == 2.0

    assert transmissions == []


# Initialize a real engine and drive the scheduler clock without worker threads or hardware.
# noinspection PyProtectedMember
def test_clear_write_and_final_refresh_survive_reset_generated_stop(monkeypatch, refresh_callbacks):
    clock = [0.0]
    sent = []
    buffer = Mock(spec=CommBuffer)
    # start is inherited from Thread; prevent the real scheduler worker from starting.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(DelayHandler, "start", lambda self: None)
    scheduler = DelayHandler(buffer)
    scheduler._scheduler = sched.scheduler(lambda: clock[0], lambda _: None)
    monkeypatch.setattr(CommBuffer, "build", lambda **_kwargs: buffer)
    monkeypatch.setattr(CommBuffer, "is_server", staticmethod(lambda: False))
    monkeypatch.setattr(ComponentStateStore, "is_state_synchronized", classmethod(lambda cls: False))
    # The regression concerns queue cancellation, not ramp registry teardown.
    monkeypatch.setattr(EngineState, "abort_ramp", lambda *_args, **_kwargs: None)
    cancellation = Mock(side_effect=lambda engine: scheduler.cancel_delayed_requests(engine.tmcc_id, engine.scope))
    monkeypatch.setattr(CommBuffer, "cancel_delayed_requests", cancellation)
    state = EngineState(CommandScope.ENGINE)
    state.initialize(CommandScope.ENGINE, 37)
    state._address = 37
    state._empty = False
    state._is_legacy = True
    state.comp_data._control_type = LEGACY_CONTROL_TYPE
    state.comp_data.train_tmcc_id = 100
    state.comp_data.train_unit = 2

    def enqueue(packet, delay=0, was_delayed=False):
        if delay:
            scheduler.schedule(delay, packet)
            return
        raw = packet.as_bytes if isinstance(packet, (CommandReq, PdiReq)) else packet
        sent.append((clock[0], raw))
        # Base 3 transport dispatches sent TMCC commands back through engine state.
        if raw[0] != 0xD1:
            state.update(CommandReq.from_bytes(raw))
        assert isinstance(was_delayed, bool)

    buffer.enqueue_command.side_effect = enqueue

    assert state.clear_train_data() == pytest.approx(2.6)
    for moment in (0.1, 0.8, 1.6, 2.6):
        clock[0] = moment
        scheduler._scheduler.run(blocking=False)
    cancellation.assert_called()  # Numeric 0's generated stop really canceled pending motion requests.
    run_refresh(refresh_callbacks, 2.6)

    database_packets = [(moment, PdiReq.from_bytes(raw)) for moment, raw in sent if raw[:2] == b"\xd1\x26"]
    assert len(database_packets) == 2
    write_time, write = database_packets[0]
    assert isinstance(write, BaseReq)
    assert write_time == 0.0
    assert write.tmcc_id == 37
    assert write.start == 0x1C
    assert write.data_bytes == b"\xff\xff"
    assert sent[0][1] == write.as_bytes
    refresh_time, refresh = database_packets[1]
    assert isinstance(refresh, BaseReq)
    assert refresh_time == 2.6
    assert refresh.tmcc_id == 37
    assert refresh.start == 0
    assert refresh.data_length == 0xC0
    assert refresh.data_bytes is None
