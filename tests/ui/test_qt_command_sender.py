"""Deck command transport must not stall Qt or queue HALT behind ordinary traffic."""

from threading import Event
from types import SimpleNamespace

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
