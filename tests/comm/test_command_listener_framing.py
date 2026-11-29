"""Frame mixed command streams without sockets, threads, or timing waits."""

from collections import deque
from unittest.mock import MagicMock, Mock

import pytest

from pytrain.comm.command_listener import CommandListener
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.multibyte.dcds_command_req import VariableCommandReq
from pytrain.protocol.multibyte.multibyte_constants import (
    TMCC2DcdsCommandEnum,
    TMCC2LashupCommandEnum,
    TMCC2MaskingControl,
    TMCC2R4LCEnum,
)
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum


def clearing_commands(address=3233, scope=CommandScope.ENGINE):
    return [
        VariableCommandReq.build(TMCC2DcdsCommandEnum.FACTORY_DEFAULT, address, scope=scope),
        VariableCommandReq.build(TMCC2LashupCommandEnum.ASSIGN_TRAIN, address, b"0001\x00", scope),
        CommandReq.build(TMCC2EngineCommandEnum.NUMERIC, address, 0, scope),
        CommandReq.build(TMCC2MaskingControl.DEFAULT_DEFAULT, 18),
        VariableCommandReq.build(TMCC2DcdsCommandEnum.FACTORY_DEFAULT, 18),
    ]


# Bypass singleton/thread startup and provide only the framing loop's dependencies.
# noinspection PyProtectedMember
def listener_for(data=b""):
    listener = object.__new__(CommandListener)
    listener._deque = deque(data)
    listener._dispatcher = Mock()
    listener._is_running = True
    return listener


# Require a complete frame before unpacking the private framing result.
# noinspection PyProtectedMember
def next_frame(listener: CommandListener) -> tuple[bytes, bool]:
    frame = listener._extract_command()
    assert frame is not None
    return frame


# Exercise the private stream boundary directly without starting a receiver thread.
# noinspection PyProtectedMember
@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
@pytest.mark.parametrize("address", [37, 3233])
def test_variable_commands_are_separated_from_following_mixed_frames(address, scope):
    expected = clearing_commands(address, scope)
    listener = listener_for(b"".join(request.as_bytes for request in expected))

    for request in expected:
        frame, is_tmcc4 = next_frame(listener)
        assert frame == request.as_bytes
        assert is_tmcc4 is (request.address > 99)
        decoded = CommandReq.from_bytes(frame, is_tmcc4=is_tmcc4)
        assert decoded.command == request.command
        assert decoded.address == request.address
        assert decoded.scope == request.scope

    assert listener._extract_command() is None
    assert not listener._deque


# Retain the exact fragment until a full frame is available at every split point.
# noinspection PyProtectedMember
@pytest.mark.parametrize(
    "command,address",
    [(command, address) for command in ("factory", "assign", "numeric", "masking") for address in (37, 3233)]
    + [("r4lc", 37)],  # The R4LC decoder supports only two-digit requests.
)
def test_partial_frames_are_not_consumed_before_completion(address, command):
    requests = clearing_commands(address)
    variants = {
        "factory": requests[0],
        "assign": requests[1],
        "numeric": requests[2],
        "masking": CommandReq.build(TMCC2MaskingControl.DEFAULT_DEFAULT, address),
        "r4lc": CommandReq.build(TMCC2R4LCEnum.TRAIN_UNIT, address, 0),
    }
    raw = variants[command].as_bytes
    for split in range(1, len(raw)):
        listener = listener_for(raw[:split])
        assert listener._extract_command() is None, f"Consumed incomplete {command} at byte {split}"
        assert bytes(listener._deque) == raw[:split]
        listener._deque.extend(raw[split:])
        frame, is_tmcc4 = next_frame(listener)
        assert frame == raw
        assert is_tmcc4 is (address > 99)
        assert CommandReq.from_bytes(frame, is_tmcc4=is_tmcc4).address == address


# Validate recovery at the frame boundary after a rejected four-digit command.
# noinspection PyProtectedMember
def test_bad_four_digit_frame_does_not_mark_next_two_digit_frame_as_four_digit():
    bad = bytearray(clearing_commands()[0].as_bytes)
    bad[-5] ^= 1  # Corrupt the checksum, preserving the frame length and address.
    following = CommandReq.build(TMCC2EngineCommandEnum.NUMERIC, 37, 0)
    listener = listener_for(bytes(bad) + following.as_bytes)
    frame, is_tmcc4 = next_frame(listener)
    assert is_tmcc4
    with pytest.raises(ValueError):
        CommandReq.from_bytes(frame, is_tmcc4=is_tmcc4)

    frame, is_tmcc4 = next_frame(listener)
    assert not is_tmcc4
    assert frame == following.as_bytes
    assert CommandReq.from_bytes(frame, is_tmcc4=is_tmcc4).address == 37


# Drive the real receive loop synchronously; the fake wait stops instead of blocking.
# noinspection PyProtectedMember
def test_receive_loop_recovers_after_invalid_frame_and_waits_on_partial_input(caplog):
    bad = bytearray(clearing_commands()[0].as_bytes)
    bad[-5] ^= 1
    following = CommandReq.build(TMCC2EngineCommandEnum.NUMERIC, 37, 0)
    listener = listener_for(bytes(bad) + following.as_bytes + b"\xf8\x01")
    condition = MagicMock()
    condition.wait.side_effect = lambda: setattr(listener, "_is_running", False)
    listener._cv = condition

    listener.run()

    listener._dispatcher.offer.assert_called_once()
    decoded = listener._dispatcher.offer.call_args.args[0]
    assert decoded.address == 37
    assert decoded.command == TMCC2EngineCommandEnum.NUMERIC
    assert bytes(listener._deque) == b"\xf8\x01"
    condition.wait.assert_called_once_with()
    listener._dispatcher.shutdown.assert_called_once_with()
    assert "checksum" in caplog.text.lower()


# A regular speed byte can equal a multibyte index; its header bit distinguishes it.
# noinspection PyProtectedMember
@pytest.mark.parametrize("address", [37, 3233])
@pytest.mark.parametrize("speed", [0x43, 0x6F, 0x76])
def test_absolute_speed_does_not_get_mistaken_for_a_multibyte_header(address, speed):
    request = CommandReq.build(TMCC2EngineCommandEnum.ABSOLUTE_SPEED, address, speed)
    listener = listener_for(request.as_bytes)

    frame, is_tmcc4 = next_frame(listener)

    assert frame == request.as_bytes
    assert is_tmcc4 is (address > 99)
    assert CommandReq.from_bytes(frame, is_tmcc4=is_tmcc4).data == speed
