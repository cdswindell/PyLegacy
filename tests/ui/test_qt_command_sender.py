"""Deck command transport must not stall Qt or queue HALT behind ordinary traffic."""

from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReqBase

from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum
from pytrain_ui.qt.command_sender import QueuedCommandSender


def test_halt_bypasses_blocked_sender_and_discards_pending_commands():
    sender = QueuedCommandSender()
    started, unblock, halted, stale, fresh = (Event() for _ in range(5))

    def slow_send():
        started.set()
        assert unblock.wait(2)

    try:
        sender.submit(SimpleNamespace(command="RESET", send=slow_send))
        assert started.wait(1)
        sender.submit(SimpleNamespace(command="BELL", send=stale.set))
        sender.submit(SimpleNamespace(command=TMCC1HaltCommandEnum.HALT, send=halted.set))
        assert halted.wait(1), "HALT must not wait for a blocked ordinary request"
        assert not unblock.is_set() and not stale.is_set()
        sender.submit(SimpleNamespace(command="NEW", send=fresh.set))
        unblock.set()
        assert fresh.wait(1)
        assert not stale.is_set(), "Commands queued before HALT must not run afterward"
    finally:
        unblock.set()
        sender.close()


def test_close_returns_while_transport_is_blocked_and_rejects_new_work():
    sender = QueuedCommandSender()
    started, unblock, late = Event(), Event(), Event()

    def slow_send():
        started.set()
        assert unblock.wait(2)

    try:
        sender.submit(SimpleNamespace(command="RESET", send=slow_send))
        assert started.wait(1)
        sender.close()
        assert not unblock.is_set(), "Shutdown must not join a blocked transport worker"
        sender.submit(SimpleNamespace(command="LATE", send=late.set))
        sender.close()
        assert not late.is_set()
    finally:
        unblock.set()
        sender.close()


def _ramp_request(address, value, send, state=None):
    request = Mock(spec=RampSpeedReqBase)
    request.scope = "ENGINE"
    request.address = address
    request.target_speed = value
    request.is_ramp = True
    request.requests = []
    request.state = state or SimpleNamespace(ramp=None, ramp_claim=None)
    request.send.side_effect = send
    return request


def test_blocked_ramp_coalesces_latest_intent_and_keeps_other_pane_responsive():
    sender = QueuedCommandSender()
    started, unblock, other, final = (Event() for _ in range(4))
    delivered = []

    def blocked_start():
        started.set()
        assert unblock.wait(3)
        delivered.append(1)

    def deliver_final():
        delivered.append(24)
        final.set()

    try:
        sender.submit(_ramp_request(1, 1, blocked_start))
        assert started.wait(1)
        assert sender.throttle_pending("ENGINE", 1)
        for value in range(2, 81):
            sender.submit(_ramp_request(1, value, lambda speed=value: delivered.append(speed)))
        sender.submit(_ramp_request(1, 24, deliver_final))
        sender.submit(_ramp_request(2, 8, other.set))
        assert other.wait(1), "Another pane must deliver while this target's startup is blocked"
        assert not unblock.is_set()
        unblock.set()
        assert final.wait(1)
        assert delivered == [1, 24], "Reversals and final settle must replace obsolete intermediate targets"
    finally:
        unblock.set()
        sender.close()


@pytest.mark.parametrize("cancel", ["target", "halt", "close"])
def test_cancellation_retires_late_startup_and_discards_pending_intent(cancel):
    sender = QueuedCommandSender()
    started, unblock, retired, halted = (Event() for _ in range(4))
    stale = Event()
    aborts = []

    def abort(**kwargs):
        aborts.append(kwargs)
        retired.set()

    ramp = SimpleNamespace(claim="local", is_active=True, abort=abort)
    state = SimpleNamespace(ramp=None, ramp_claim=None)

    def blocked_start():
        started.set()
        assert unblock.wait(3)
        state.ramp, state.ramp_claim = ramp, "local"

    try:
        sender.submit(_ramp_request(1, 10, blocked_start, state))
        assert started.wait(1)
        sender.submit(_ramp_request(1, 20, stale.set, state))
        if cancel == "target":
            sender.cancel_throttle("ENGINE", 1)
        elif cancel == "halt":
            sender.submit(SimpleNamespace(command=TMCC1HaltCommandEnum.HALT, send=halted.set))
            assert halted.wait(1)
        else:
            sender.close()
        assert not sender.throttle_pending("ENGINE", 1)
        assert not unblock.is_set(), "Cancellation must return without joining ramp startup"
        unblock.set()
        assert retired.wait(1), "A canceled startup must retire its late ramp"
        assert not stale.is_set()
        assert aborts == [{"reason": "Deck throttle intent canceled", "hard_stop": cancel == "halt"}]
    finally:
        unblock.set()
        sender.close()


def test_finishing_local_claim_retains_latest_target_without_blocking_commands():
    sender = QueuedCommandSender()
    sent, bell = Event(), Event()
    state = SimpleNamespace(ramp_claim="local", ramp=SimpleNamespace(claim="local", is_active=False, abort_reason=None))
    obsolete = Event()
    try:
        sender.submit(_ramp_request(1, 19, obsolete.set, state))
        sender.submit(_ramp_request(1, 50, sent.set, state))
        sender.submit(SimpleNamespace(command="BELL", send=bell.set))
        assert bell.wait(1), "Claim release must not block ordinary engine keys"
        assert not sent.is_set() and not obsolete.is_set()
        state.ramp_claim = None
        assert sent.wait(1)
        assert not obsolete.is_set()
    finally:
        sender.close()
