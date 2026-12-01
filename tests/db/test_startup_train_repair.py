#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

"""Repair only unambiguous, wholly unset assignments from fresh server roster replies."""

import logging
from inspect import getattr_static
from threading import Thread
from unittest.mock import Mock, create_autospec

import pytest

from src.pytrain.comm.command_listener import CommandDispatcher
from src.pytrain.comm.comm_buffer import CommBufferProxy
from src.pytrain.db.comp_data import CompData, EngineData, TrainData, UpdatePkg
from src.pytrain.db.component_state_store import ComponentStateStore
from src.pytrain.db.components import ConsistComponent
from src.pytrain.db.startup_state import StartupState
from src.pytrain.pdi.base_req import BaseReq
from src.pytrain.pdi.constants import D4Action, PdiCommand, PDI_EOP, PDI_SOP
from src.pytrain.pdi.d4_req import D4Req
from src.pytrain.pdi.pdi_listener import PdiDispatcher, PdiListener
from src.pytrain.pdi.pdi_req import PdiReq
from src.pytrain.pdi.pdi_state_store import PdiStateStore
from src.pytrain.protocol.constants import CommandScope

ENGINE, TRAIN = CommandScope.ENGINE, CommandScope.TRAIN


def interface_mock(interface, *methods):
    """Check the interface and used method signatures without mocking its entire tree."""
    instance = Mock(spec=interface)
    for name in methods:
        method = getattr_static(interface, name).__get__(instance, interface)
        setattr(instance, name, create_autospec(method))
    return instance


@pytest.fixture
def startup(monkeypatch, request):
    monkeypatch.setattr(StartupState, Thread.start.__name__, lambda _self: None)
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    store = ComponentStateStore.build()
    listener = interface_mock(PdiListener, "enqueue_command", "subscribe_any", "unsubscribe_any")
    listener.dispatcher = Mock(spec=PdiDispatcher)
    listener.dispatcher.is_server = True
    enabled = getattr(request, "param", True)
    options = {} if enabled is None else {"repair": enabled}
    state = StartupState(
        listener,
        interface_mock(CommandDispatcher, "offer"),
        interface_mock(PdiStateStore, "register_pdi_device"),
        **options,
    )
    return state, listener, store


def engine_data(address=21, train_id=255, unit=255):
    data = EngineData(None, address)
    data.road_name, data.road_name_len = "Engine", 6
    data.train_tmcc_id, data.train_unit = train_id, unit
    return data


def train_data(address=20, members=None, pseudo_id=255):
    data = TrainData(None, address)
    data.road_name, data.road_name_len = "Train", 5
    components = [ConsistComponent(21, 5)] if members is None else members
    data.consist_comps = [
        ConsistComponent(c.tmcc_id, c.flags, c.rec_no, c.extra, d4_d2=c.tmcc_id <= 99 < address) for c in components
    ]
    data.pseudo_train_id = pseudo_id
    return data


def memory_reply(scope, address, data=None):
    payload = data.as_bytes() if data is not None else bytes([255]) * PdiReq.scope_record_length(scope)
    return BaseReq(BaseReq(address, PdiCommand.BASE_MEMORY, scope=scope, data_bytes=payload).as_bytes)


# Correlation is private startup bookkeeping; seed actual pending reads before delivering replies.
# noinspection PyProtectedMember
def deliver(state, response):
    state._waiting_for[response.as_key] = response
    state(response)


# Encode a real NEXT_REC response, including its pointer and complete configuration payload.
# noinspection PyProtectedMember
def d4_reply(data, record_no, next_record_no):
    command = PdiCommand.D4_TRAIN if data.scope == TRAIN else PdiCommand.D4_ENGINE
    payload = (
        command.as_bytes
        + record_no.to_bytes(2, "little")
        + D4Action.NEXT_REC.as_bytes
        + bytes(3)
        + bytes([192])
        + next_record_no.to_bytes(2, "little")
        + bytes(2)
        + data.as_bytes()
    )
    body, checksum = PdiReq._calculate_checksum(payload)
    return D4Req(bytes([PDI_SOP]) + body + checksum + bytes([PDI_EOP]))


# Repair decisions need completed-scan evidence, not another walk of every empty slot.
# The run-loop integration test below still decodes and delivers all 490 initial replies.
# noinspection PyProtectedMember
def load_rosters(state, listener, engines=None, trains=None):
    """Seed successful inactive reads and replay each case's actual wire records.

    Inactive slots cannot supply membership or authorize a repair. Record only their
    successful-read keys here; each active reply still passes through correlation,
    decoding, validation, and snapshot copying. No mutable records are shared.
    """
    state._repair_2d_reads.update((scope, address) for scope in (ENGINE, TRAIN) for address in range(1, 99))
    records = {(d.scope, d.tmcc_id): d for d in [*(engines or [engine_data()]), *(trains or [train_data()])]}
    for (scope, address), data in records.items():
        if address <= 98:
            deliver(state, memory_reply(scope, address, data))
    # Active callbacks enqueue their next 2D read. Its inactive reply is represented
    # by the completed-read evidence above, so retire that request as well.
    for key, request in tuple(state._waiting_for.items()):
        if isinstance(request, BaseReq) and request.pdi_command == PdiCommand.BASE_MEMORY:
            state._waiting_for.pop(key)
    for command, scope in ((PdiCommand.D4_ENGINE, ENGINE), (PdiCommand.D4_TRAIN, TRAIN)):
        selected = [d for (s, address), d in records.items() if s == scope and address > 99]
        deliver(state, D4Req(D4Req(0, command, D4Action.COUNT, count=len(selected)).as_bytes))
        if selected:
            deliver(state, D4Req(D4Req(0, command, D4Action.FIRST_REC).as_bytes))
            for index, data in enumerate(selected):
                deliver(state, d4_reply(data, index, index + 1 if index + 1 < len(selected) else 65535))
    listener.enqueue_command.reset_mock()


# Invoke the post-discovery phase directly to keep packet assertions deterministic.
# noinspection PyProtectedMember
def repair(state):
    state._repair_train_assignments()


def queued(listener):
    return [call.args[0] for call in listener.enqueue_command.call_args_list]


@pytest.mark.parametrize(
    "unit,label",
    [
        (0, "Single Forward"),
        (1, "Head Forward"),
        (2, "Middle Forward"),
        (3, "Tail Forward"),
        (4, "Single Reverse"),
        (5, "Head Reverse"),
        (6, "Middle Reverse"),
        (7, "Tail Reverse"),
    ],
)
def test_repairs_both_bytes_with_one_package_then_refetches_full_record(startup, caplog, unit, label):
    caplog.set_level(logging.INFO, logger="src.pytrain.db.startup_state")
    state, listener, store = startup
    data = engine_data()
    load_rosters(state, listener, [data], [train_data(members=[ConsistComponent(21, unit)])])
    repair(state)
    write, read = queued(listener)
    assert isinstance(write, BaseReq)
    assert (write.tmcc_id, write.scope, write.flags, write.start, write.data_length) == (21, ENGINE, 0xC3, 0x1C, 2)
    assert write.data_bytes == bytes((20, unit))
    assert isinstance(read, BaseReq)
    assert (read.tmcc_id, read.scope, read.flags, read.start, read.data_length) == (21, ENGINE, 2, 0, 192)
    assert data.train_tmcc_id == data.train_unit == 255
    assert store.query(ENGINE, 21) is None
    assert "failed" not in caplog.text

    assert (
        f"Engine 21: repairing train assignment; setting Train TMCC ID: 20, Train Unit: {label} ({unit})"
        in caplog.messages
    )


@pytest.mark.parametrize("train_id,unit", [(20, 255), (255, 1), (20, 1), (0, 255), (255, 0)])
def test_does_not_modify_partial_existing_or_invalid_assignments(startup, train_id, unit):
    state, listener, _store = startup
    load_rosters(state, listener, [engine_data(train_id=train_id, unit=unit)])
    repair(state)
    listener.enqueue_command.assert_not_called()


@pytest.mark.parametrize("pseudo_id", [100, 127])
def test_hybrid_member_uses_pseudo_id_and_consist_orientation(startup, pseudo_id):
    state, listener, _store = startup
    load_rosters(state, listener, trains=[train_data(550, pseudo_id=pseudo_id)])
    repair(state)
    write, _read = queued(listener)
    assert write.data_bytes == bytes((pseudo_id, 5))


@pytest.mark.parametrize("pseudo_id", [99, 128, 255])
def test_hybrid_member_without_valid_pseudo_id_is_not_repaired(startup, pseudo_id):
    state, listener, _store = startup
    load_rosters(state, listener, trains=[train_data(550, pseudo_id=pseudo_id)])
    repair(state)
    listener.enqueue_command.assert_not_called()


@pytest.mark.parametrize(
    "trains",
    [
        [train_data(), train_data(22)],
        [train_data(members=[ConsistComponent(21, 1), ConsistComponent(21, 3)])],
        [train_data(550, pseudo_id=100), train_data(660, members=[], pseudo_id=100)],
    ],
)
def test_ambiguous_membership_or_pseudo_id_is_not_repaired(startup, trains):
    state, listener, _store = startup
    load_rosters(state, listener, trains=trains)
    repair(state)
    listener.enqueue_command.assert_not_called()


@pytest.mark.parametrize("flags", [0x80, 8])
def test_accessory_and_train_link_entries_are_not_membership_evidence(startup, flags):
    state, listener, _store = startup
    load_rosters(state, listener, trains=[train_data(members=[ConsistComponent(21, flags)])])
    repair(state)
    listener.enqueue_command.assert_not_called()


def test_four_digit_engine_assignments_are_not_repaired(startup):
    state, listener, _store = startup
    load_rosters(state, listener, [engine_data(3233)], [train_data(550, [ConsistComponent(3233, 1, 0)], 100)])
    repair(state)
    listener.enqueue_command.assert_not_called()


def test_client_explicit_repair_uses_proxy_for_write_and_refetch(startup):
    _state, listener, _store = startup
    listener.dispatcher.is_server = False
    proxy = interface_mock(CommBufferProxy, "enqueue_command")
    state = StartupState(
        listener,
        interface_mock(CommandDispatcher, "offer"),
        interface_mock(PdiStateStore, "register_pdi_device"),
        repair=True,
        request_sender=proxy,
    )
    load_rosters(state, listener)
    proxy.enqueue_command.reset_mock()
    repair(state)
    write, read = queued(proxy)
    assert (write.start, write.data_bytes) == (0x1C, bytes((20, 5)))
    assert (read.flags, read.start, read.data_length) == (2, 0, 192)
    listener.enqueue_command.assert_not_called()


# Remove one successful read from the private evidence set to simulate an incomplete scan.
# noinspection PyProtectedMember
@pytest.mark.parametrize("missing_scope", [ENGINE, TRAIN])
def test_incomplete_roster_never_authorizes_writes(startup, missing_scope):
    state, listener, _store = startup
    load_rosters(state, listener)
    state._repair_2d_reads.remove((missing_scope, 98))
    repair(state)
    listener.enqueue_command.assert_not_called()


# Pending requests and count mismatches must override even a signaled completion event.
# noinspection PyProtectedMember
@pytest.mark.parametrize("incomplete", ["pending", "d4_count", "invalid"])
def test_timeout_or_invalid_discovery_never_authorizes_writes(startup, incomplete):
    state, listener, _store = startup
    load_rosters(state, listener)
    state._ev.set()
    if incomplete == "pending":
        req = BaseReq(1, PdiCommand.BASE_MEMORY, scope=CommandScope.SWITCH)
        state._waiting_for[req.as_key] = req
    elif incomplete == "d4_count":
        state._repair_d4_counts[PdiCommand.D4_TRAIN] = 1
    else:
        state._repair_snapshot_invalid = True
    repair(state)
    listener.enqueue_command.assert_not_called()


def test_repeated_repair_phase_does_not_queue_duplicate_writes(startup):
    state, listener, _store = startup
    load_rosters(state, listener)
    repair(state)
    repair(state)
    assert len(queued(listener)) == 2


def test_assignment_populated_during_discovery_is_not_overwritten(startup):
    state, listener, store = startup
    load_rosters(state, listener)
    engine = store.get_state(ENGINE, 21)
    assert engine is not None
    engine.update(memory_reply(ENGINE, 21, engine_data(train_id=22, unit=3)))
    repair(state)
    listener.enqueue_command.assert_not_called()


# Seed a real pending request so the reply must pass the startup evidence checks.
# noinspection PyProtectedMember
@pytest.mark.parametrize("bad_reply", ["error", "truncated", "unsolicited"])
def test_bad_or_unsolicited_replies_cannot_supply_repair_evidence(startup, bad_reply):
    state, _listener, _store = startup
    response = memory_reply(ENGINE, 21, engine_data())
    if bad_reply == "error":
        response._status = 1
    elif bad_reply == "truncated":
        response._data_bytes = bytes(1)
    if bad_reply == "unsolicited":
        state(response)
    else:
        deliver(state, response)
    assert (ENGINE, 21) not in state._repair_2d_reads
    assert (ENGINE, 21) not in state._repair_records


# Missing values cannot be encoded as bytes; model them in the detached evidence directly.
# noinspection PyProtectedMember
@pytest.mark.parametrize("scope,address,field", [(ENGINE, 21, "train_tmcc_id"), (TRAIN, 550, "pseudo_train_id")])
def test_missing_assignment_information_is_not_repaired(startup, scope, address, field):
    state, listener, _store = startup
    load_rosters(state, listener, trains=[train_data(550, pseudo_id=100)])
    setattr(state._repair_records[scope, address], field, None)
    repair(state)
    listener.enqueue_command.assert_not_called()


def test_failed_write_does_not_queue_a_refetch_or_change_local_assignment(startup, caplog):
    state, listener, _store = startup
    load_rosters(state, listener)
    listener.enqueue_command.side_effect = OSError("offline")
    repair(state)
    assert len(queued(listener)) == 1
    assert "Engine 21: startup train assignment repair failed" in caplog.text


# Use the real run loop and correlated callbacks, but keep all I/O in the fake enqueue function.
# noinspection PyProtectedMember
@pytest.mark.parametrize("startup,enabled", [(True, True), (False, False), (None, False)], indirect=["startup"])
@pytest.mark.parametrize("client", [False, True])
def test_run_repairs_only_after_discovery_unsubscribes_before_refetching(startup, enabled, client):
    state, listener, store = startup
    state._no_d4 = True
    sender = listener
    if client:
        listener.dispatcher.is_server = False
        sender = interface_mock(CommBufferProxy, "enqueue_command")
        state._request_sender = sender
    responses = []
    repaired = []
    unsubscribed = False
    distribution = interface_mock(PdiDispatcher, "_publish_request_topics", "update_client_state")
    distribution.is_server = True
    distribution.is_broadcasts_enabled = False

    def receive_record(reply, _addressed):
        current_engine = store.get_state(ENGINE, 21)
        assert current_engine is not None
        current_engine.update(reply)

    distribution._publish_request_topics.side_effect = receive_record

    def unsubscribe(_subscriber):
        nonlocal unsubscribed
        unsubscribed = True

    def enqueue(request):
        if not isinstance(request, BaseReq) or request.pdi_command != PdiCommand.BASE_MEMORY:
            return
        if request.flags == 0xC3:
            assert unsubscribed, "The startup walker must be removed before repair writes"
            assert len(responses) == 490, "Repair must wait for every initial 2D record"
            repaired.append(request)
            return
        if unsubscribed:
            assert repaired, "A complete reread must follow the memory write"
            assert request.tmcc_id == 21
            reply = memory_reply(ENGINE, 21, engine_data(train_id=20, unit=5))
            # The ordinary server dispatch path updates state and forwards the full
            # record to clients. Only socket delivery and topic callbacks are mocked.
            PdiDispatcher._dispatch_request(distribution, reply)
            return
        data = engine_data() if request.scope == ENGINE and request.tmcc_id == 21 else None
        if request.scope == TRAIN and request.tmcc_id == 20:
            data = train_data()
        response = memory_reply(request.scope, request.tmcc_id, data)
        responses.append(response)
        state(response)

    listener.unsubscribe_any.side_effect = unsubscribe
    sender.enqueue_command.side_effect = enqueue
    state.run()
    assert unsubscribed
    assert len(responses) == 490
    if not enabled:
        assert repaired == []
        assert state._repair_records == {}
        assert state._repair_2d_reads == set()
        distribution.update_client_state.assert_not_called()
        return
    assert len(repaired) == 1
    assert repaired[0].data_bytes == bytes((20, 5))
    assert len(responses) == 490
    current = store.query(ENGINE, 21)
    assert current is not None and not isinstance(current, list)
    updated = current.comp_data
    assert isinstance(updated, EngineData)
    assert updated.train_tmcc_id == 20
    assert updated.train_unit == 5

    distribution.update_client_state.assert_called_once()
    forwarded = distribution.update_client_state.call_args.args[0]
    assert forwarded.is_comp_data_record
    assert forwarded.comp_data.train_tmcc_id == 20
    assert forwarded.comp_data.train_unit == 5


def test_invalid_train_record_type_does_not_authorize_assignment_repair(startup):
    state, listener, _store = startup
    train = train_data()
    train.record_type = 255
    load_rosters(state, listener, trains=[train])
    repair(state)
    listener.enqueue_command.assert_not_called()


def test_inactive_engine_is_not_repaired(startup):
    state, listener, _store = startup
    data = engine_data()
    data.road_name, data.road_name_len = None, 0
    load_rosters(state, listener, engines=[data])
    repair(state)
    listener.enqueue_command.assert_not_called()


@pytest.mark.parametrize("previous,following", [(100, 92), (12, 255), (18, 45)])
def test_serialized_assignment_write_preserves_links_and_all_other_memory(startup, previous, following):
    """Apply the actual wire offset and payload, then exercise the full-record reread."""
    state, listener, store = startup
    data = engine_data()
    data.prev_link, data.next_link = previous, following
    before = data.as_bytes()
    load_rosters(state, listener, [data])
    repair(state)
    write, read = queued(listener)
    wire = write.as_bytes
    # These packets contain no escaped bytes; inspect the wire independently of BaseReq parsing.
    assert wire[:6] == bytes((0xD1, 0x26, 21, 0xC3, 0, 1))
    offset = int.from_bytes(wire[6:10], "little")
    length = wire[11]
    assert (offset, length, wire[12:-2]) == (0x1C, 2, bytes((20, 5)))
    after = bytearray(before)
    after[offset : offset + length] = wire[12:-2]
    assert after[:2] == before[:2] == bytes((previous, following))
    assert after[:0x1C] == before[:0x1C]
    assert after[0x1E:] == before[0x1E:]
    assert read.flags == 2 and read.data_bytes is None
    response = BaseReq(BaseReq(21, PdiCommand.BASE_MEMORY, scope=ENGINE, data_bytes=bytes(after)).as_bytes)
    current = store.get_state(ENGINE, 21)
    assert current is not None
    current.update(response)
    updated = current.comp_data
    assert isinstance(updated, EngineData)
    assert updated.as_bytes() == bytes(after)
    assert (updated.prev_link, updated.next_link) == (previous, following)


@pytest.mark.parametrize("offset,length", [(0, 2), (1, 2), (0x1C, 3)])
@pytest.mark.parametrize("prepend_valid", [False, True])
def test_rejects_packages_outside_assignment_bytes_before_any_write(
    startup, monkeypatch, offset, length, prepend_valid, caplog
):
    state, listener, _store = startup
    load_rosters(state, listener)
    packages = [UpdatePkg("bad", offset, length, bytes(length))]
    if prepend_valid:
        packages.insert(0, UpdatePkg("train_tmcc_id", 0x1C, 2, bytes((20, 5))))
    monkeypatch.setattr(CompData, "field_to_updates", lambda *_args, **_kwargs: packages)
    repair(state)
    listener.enqueue_command.assert_not_called()
    assert "must write only bytes 0x1C and 0x1D" in caplog.text


# Exercise the repair guard directly as well as the run-loop opt-in gate.
# noinspection PyProtectedMember
@pytest.mark.parametrize("startup", [False, None], indirect=True)
def test_repairs_disabled_explicitly_or_by_default_collect_no_snapshots_and_write_nothing(startup):
    state, listener, _store = startup
    load_rosters(state, listener)
    repair(state)
    listener.enqueue_command.assert_not_called()
    assert state._repair_records == {}
