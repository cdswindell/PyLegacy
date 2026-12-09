"""Deck commands share ordered delivery while throttle intent stays coalesced."""

from threading import Event, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReqBase

from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum
from pytrain_ui.qt.command_sender import CommandDeliveryGroup, QueuedCommandSender


def test_halt_discards_pending_commands_while_bypassing_blocked_delivery():
    sender = QueuedCommandSender()
    started, unblock, halted, ordinary_done = (Event() for _ in range(4))
    delivered = []

    def slow_send():
        delivered.append("RESET")
        started.set()
        assert unblock.wait(2)

    def send_halt():
        delivered.append("HALT")
        halted.set()

    def send_smoke():
        delivered.append("SMOKE")
        ordinary_done.set()

    try:
        sender.submit(SimpleNamespace(command="RESET", send=slow_send))
        assert started.wait(1)
        sender.submit(SimpleNamespace(command="BELL", send=lambda: delivered.append("BELL")))
        sender.submit(SimpleNamespace(command="SMOKE", send=send_smoke))
        sender.submit(SimpleNamespace(command=TMCC1HaltCommandEnum.HALT, send=send_halt))
        assert halted.wait(1), "HALT must not wait for an ordinary command's acknowledgment"
        assert delivered == ["RESET", "HALT"] and not unblock.is_set()
        sender.submit(SimpleNamespace(command="FRESH", send=ordinary_done.set))
        unblock.set()
        assert ordinary_done.wait(1)
        assert delivered == ["RESET", "HALT"], "Halt cancels even queued horn/light commands"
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


@pytest.mark.parametrize("cancel", ["target", "close"])
def test_cancellation_retires_late_startup_and_discards_pending_intent(cancel):
    sender = QueuedCommandSender()
    started, unblock, retired = (Event() for _ in range(3))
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
        else:
            sender.close()
        assert not sender.throttle_pending("ENGINE", 1)
        assert not unblock.is_set(), "Cancellation must return without joining ramp startup"
        unblock.set()
        assert retired.wait(1), "A canceled startup must retire its late ramp"
        assert not stale.is_set()
        assert aborts == [{"reason": "Throttle intent canceled"}]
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


def test_single_pane_ramp_delivery_keeps_every_request_in_order():
    sender = QueuedCommandSender(coalesce_throttles=False)
    started, unblock, complete = Event(), Event(), Event()
    delivered = []

    def first():
        started.set()
        assert unblock.wait(2)
        delivered.append(1)

    def third():
        delivered.append(3)
        complete.set()

    try:
        sender.submit(_ramp_request(1, 1, first))
        assert started.wait(1)
        sender.submit(_ramp_request(1, 2, lambda: delivered.append(2)))
        sender.submit(_ramp_request(1, 3, third))
        unblock.set()
        assert complete.wait(1)
        assert delivered == [1, 2, 3], "Single-pane delivery must preserve existing FIFO ramp requests"
    finally:
        unblock.set()
        sender.close()


@pytest.mark.parametrize("failure", [False, True])
def test_completion_reports_delivery_result_from_the_worker(failure):
    sender = QueuedCommandSender()
    entered, release, completed = Event(), Event(), Event()
    error = OSError("offline") if failure else None
    results = []

    def send():
        entered.set()
        assert release.wait(2)
        if error is not None:
            raise error

    def delivered(result):
        results.append((get_ident(), result))
        completed.set()

    try:
        sender.submit(SimpleNamespace(command="WRITE", send=send), on_complete=delivered)
        assert entered.wait(1)
        assert not completed.is_set()
        release.set()
        assert completed.wait(1)
        assert results[0][0] != get_ident() and results[0][1] is error
    finally:
        release.set()
        sender.close()


def test_cleanup_runs_without_waiting_for_normal_transport_and_retains_failed_ownership():
    sender = QueuedCommandSender()
    entered, release, failed, cleaned = (Event() for _ in range(4))
    attempts = []

    def ordinary():
        entered.set()
        assert release.wait(2)

    def cleanup():
        attempts.append(get_ident())
        if len(attempts) == 1:
            failed.set()
            raise OSError("temporary cleanup failure")
        cleaned.set()

    try:
        sender.submit(SimpleNamespace(command="ON", send=ordinary))
        assert entered.wait(1)
        sender.close(cleanup=[SimpleNamespace(send=cleanup)])
        assert failed.wait(1) and not release.is_set()
        # Wait for failure bookkeeping before asking for an explicit retry.
        deadline = monotonic() + 1
        # noinspection PyProtectedMember
        while sender._cleanup_running and monotonic() < deadline:
            sleep(0.001)
        sender.close()
        assert cleaned.wait(1), "The failed release request must remain owned for retry"
        assert len(attempts) == 2 and all(thread != get_ident() for thread in attempts)
        assert not release.is_set(), "Shutdown must not wait for an ordinary acknowledgment"
    finally:
        release.set()
        sender.close()


@pytest.mark.parametrize("coalesce", [False, True])
def test_halt_cancels_all_senders_and_throttle_generations(coalesce):
    group = CommandDeliveryGroup()
    cab = QueuedCommandSender(coalesce_throttles=coalesce, delivery_group=group)
    accessory = QueuedCommandSender(coalesce_throttles=False, delivery_group=group)
    entered, other_entered, release, halted, completed = (Event() for _ in range(5))
    stale, completions = [], []

    def block(event):
        event.set()
        assert release.wait(3)

    try:
        cab.submit(SimpleNamespace(send=lambda: block(entered)))
        accessory.submit(SimpleNamespace(send=lambda: block(other_entered)))
        assert entered.wait(1) and other_entered.wait(1)
        for sender in (cab, accessory):
            sender.submit(
                SimpleNamespace(send=lambda: stale.append("relative")),
                on_complete=lambda error: completions.append(error),
            )
            sender.submit(SimpleNamespace(send=lambda: stale.append("horn/lights")))
        # A ramp in readiness must also be invalidated, not just the ordinary FIFO.
        state = SimpleNamespace(
            ramp_claim="local", ramp=SimpleNamespace(claim="local", is_active=False, abort_reason=None)
        )
        cab.submit(_ramp_request(2, 50, lambda: stale.append("absolute"), state))
        accessory.submit(SimpleNamespace(command=TMCC1HaltCommandEnum.HALT, send=halted.set))
        assert halted.wait(1) and not release.is_set()
        assert not cab.throttle_pending("ENGINE", 2)
        release.set()
        cab.submit(SimpleNamespace(send=completed.set))
        assert completed.wait(1)
        accessory_done = Event()
        accessory.submit(SimpleNamespace(send=accessory_done.set))
        assert accessory_done.wait(1)
        assert stale == []
        assert len(completions) == 2 and all(isinstance(error, RuntimeError) for error in completions)
    finally:
        release.set()
        cab.close()
        accessory.close()
