"""Delete trains without leaving members, ramps, or pseudo aliases behind."""

from unittest.mock import Mock

import pytest

from pytrain.comm.comm_buffer import CommBuffer
from pytrain.db import engine_state as engine_module
from pytrain.db.comp_data import CompData
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain.db.engine_state import EngineState, TrainState
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import D4Action, PdiCommand
from pytrain.pdi.d4_req import D4Req
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum

from .test_pseudo_train_index import train_record


@pytest.fixture
def deletion(monkeypatch):
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    monkeypatch.setattr(CommBuffer, "is_server", staticmethod(lambda: False))
    monkeypatch.setattr(ComponentStateStore, "is_state_synchronized", classmethod(lambda cls: False))
    store = ComponentStateStore.build()
    events = []
    timers = []

    def cancel(state, *_args, **_kwargs):
        events.append(("cancel", state.scope, state.address))

    def cleanup(state, delay=0.0):
        events.append(("cleanup", state.address, delay))
        return delay + 2.6

    def timer(delay, callback):
        handle = Mock()
        timers.append((delay, callback, handle))
        return handle

    monkeypatch.setattr(EngineState, "cancel_ramps", cancel)
    monkeypatch.setattr(EngineState, "clear_train_data", cleanup)
    # Timer is an imported alias; retain the existence check when replacing it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(engine_module, "Timer", timer)
    monkeypatch.setattr(
        BaseReq, "process_sync_reqs", classmethod(lambda cls, requests, **_kwargs: events.append(("delete", requests)))
    )
    return store, events, timers


def data_for(state: EngineState) -> CompData:
    data = state.comp_data
    assert isinstance(data, CompData)
    return data


# Create discovered component state directly so tests need no sockets or worker threads.
# noinspection PyProtectedMember
def add_state(scope, address, record_no=None, membership=255):
    state = TrainState() if scope is CommandScope.TRAIN else EngineState()
    state.initialize(scope, address)
    state._address = address
    state._empty = False
    state._is_d4 = record_no is not None
    state._d4_rec_no = record_no
    if scope is CommandScope.ENGINE:
        if record_no is not None:
            data_for(state).train_record_no = membership
        else:
            data_for(state).train_tmcc_id = membership
    ComponentStateStore.set_state(scope, address, state)
    return state


def owner_train(store):
    store(train_record(address=451, record_no=7))
    train = ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False)
    assert isinstance(train, TrainState)
    return train


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
@pytest.mark.parametrize("clear_db", [False, True])
def test_component_clear_cancels_ramps_before_deletion(deletion, scope, clear_db):
    _, events, _ = deletion
    state = add_state(scope, 37)

    assert state.clear(clear_db=clear_db)

    assert events[0] == ("cancel", scope, 37)
    assert state.is_deleted
    assert ComponentStateStore.get_state(scope, 37, create=False) is None
    assert not state.clear(clear_db=clear_db)
    assert events.count(("cancel", scope, 37)) == 1


def test_mixed_train_cleans_members_and_orphans_before_clearing_train_record(deletion):
    store, events, timers = deletion
    train = owner_train(store)
    members = [
        add_state(CommandScope.ENGINE, 3233, record_no=4, membership=7),
        add_state(CommandScope.ENGINE, 37, membership=100),
        add_state(CommandScope.ENGINE, 18, membership=100),
        add_state(CommandScope.ENGINE, 44, membership=100),  # An orphan omitted from the roster.
    ]
    other = add_state(CommandScope.ENGINE, 55, membership=9)
    data = train.comp_data
    assert data is not None
    data.consist_comps = [ConsistComponent(address, 2) for address in (3233, 37, 18, 37, 55)]
    shadow = add_state(CommandScope.TRAIN, 100)

    assert train.clear(clear_db=True)

    assert train.is_deleted
    assert shadow.is_deleted
    assert ComponentStateStore.by_pseudo_train_id(100) is None
    assert ComponentStateStore.pseudo_train_id_for_train(451) is None
    assert ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False) is None
    cleanups = [event for event in events if event[0] == "cleanup"]
    assert [event[1] for event in cleanups] == [3233, 37, 18, 44]
    assert [event[2] for event in cleanups] == pytest.approx([0.0, 2.6, 5.2, 7.8])
    first_cleanup = events.index(cleanups[0])
    assert all(events.index(("cancel", CommandScope.ENGINE, member.address)) < first_cleanup for member in members)
    assert events[0] == ("cancel", CommandScope.TRAIN, 451)
    assert all(not member.is_deleted for member in members)
    assert not other.is_deleted
    assert ("cancel", CommandScope.ENGINE, 55) not in events
    assert not any(event[0] == "delete" for event in events)
    assert len(timers) == 1
    delay, callback, handle = timers[0]
    assert delay == pytest.approx(10.4)
    assert handle.daemon is True
    handle.start.assert_called_once_with()

    callback()

    packets = [event[1] for event in events if event[0] == "delete"]
    assert len(packets) == 1
    assert len(packets[0]) == 1
    request = packets[0][0]
    assert isinstance(request, D4Req)
    assert request.pdi_command is PdiCommand.D4_TRAIN
    assert request.action is D4Action.CLEAR
    assert request.record_no == 7
    assert not train.clear(clear_db=True)
    assert len(timers) == 1


def test_local_only_train_clear_does_not_reset_members_or_delete_base_record(deletion):
    store, events, timers = deletion
    train = owner_train(store)
    member = add_state(CommandScope.ENGINE, 37, membership=100)
    data_for(train).consist_comps = [ConsistComponent(37, 2)]

    assert train.clear(clear_db=False)

    assert events == [("cancel", CommandScope.TRAIN, 451)]
    assert timers == []
    assert not member.is_deleted


def test_real_train_with_same_address_as_pseudo_id_is_preserved(deletion):
    store, _, _ = deletion
    train = owner_train(store)
    store(train_record(address=100, pseudo_id=101, record_no=12))
    real = ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False)

    assert train.clear(clear_db=True)

    assert ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False) is real
    assert ComponentStateStore.by_pseudo_train_id(101) is real
    assert ComponentStateStore.by_pseudo_train_id(100) is None


def test_missing_roster_member_aborts_before_deleting_anything(deletion):
    store, events, timers = deletion
    train = owner_train(store)
    data_for(train).consist_comps = [ConsistComponent(88, 2)]

    with pytest.raises(ValueError, match="88"):
        train.clear(clear_db=True)

    assert not train.is_deleted
    assert ComponentStateStore.by_pseudo_train_id(100) is train
    assert events == []
    assert timers == []


def test_deleted_train_rejects_stale_full_record_and_allows_explicit_recreation(deletion):
    store, _, _ = deletion
    train = owner_train(store)
    assert train.clear(clear_db=True)

    store(train_record(address=451, record_no=7))

    assert ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False) is None
    assert ComponentStateStore.by_pseudo_train_id(100) is None
    replacement = add_state(CommandScope.TRAIN, 451, record_no=8)
    data_for(replacement).pseudo_train_id = 101
    ComponentStateStore.set_state(CommandScope.TRAIN, 451, replacement)
    store(train_record(address=451, record_no=7))
    assert ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False) is replacement
    assert replacement.record_no == 8
    assert ComponentStateStore.by_pseudo_train_id(101) is replacement


def test_deletion_callback_does_not_remove_reused_pseudo_owner(deletion):
    store, _, timers = deletion
    train = owner_train(store)
    add_state(CommandScope.ENGINE, 37, membership=100)
    add_state(CommandScope.TRAIN, 100)
    assert train.clear(clear_db=True)
    store(train_record(address=452, pseudo_id=100, record_no=8))
    replacement = ComponentStateStore.by_pseudo_train_id(100)
    assert isinstance(replacement, TrainState)
    shadow = add_state(CommandScope.TRAIN, 100)

    timers[0][1]()

    assert ComponentStateStore.by_pseudo_train_id(100) is replacement
    assert ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False) is shadow
    store(CommandReq.build(TMCC2EngineCommandEnum.BELL_ON, 100, scope=CommandScope.TRAIN))
    assert not shadow.is_deleted


def test_invalid_d4_record_aborts_before_cancellation(deletion):
    _, events, timers = deletion
    train = add_state(CommandScope.TRAIN, 451, record_no=0xFFFF)

    with pytest.raises(ValueError, match="record"):
        train.clear(clear_db=True)

    assert not train.is_deleted
    assert events == []
    assert timers == []


def test_two_digit_train_uses_base_memory_deletion_after_member_cleanup(deletion):
    _, events, timers = deletion
    train = add_state(CommandScope.TRAIN, 9)
    member = add_state(CommandScope.ENGINE, 37, membership=9)
    data_for(train).consist_comps = [ConsistComponent(37, 2)]

    assert train.clear(clear_db=True)
    assert not member.is_deleted
    assert ("cleanup", 37, 0.0) in events
    assert not any(event[0] == "delete" for event in events)

    timers[0][1]()

    requests = next(event[1] for event in events if event[0] == "delete")
    writes = [request for request in requests if isinstance(request, BaseReq)]
    assert len(writes) == 2
    assert all(request.scope is CommandScope.TRAIN and request.tmcc_id == 9 for request in writes)
    assert all(request.flags & 0x80 for request in writes)
    assert not any(isinstance(request, D4Req) for request in requests)


def test_pseudo_placeholder_clear_is_local_only_and_preserves_its_owner(deletion):
    store, events, timers = deletion
    owner = owner_train(store)
    shadow = add_state(CommandScope.TRAIN, 100)

    assert shadow.clear(clear_db=True)

    assert not owner.is_deleted
    assert shadow.is_deleted
    assert ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False) is owner
    assert ComponentStateStore.by_pseudo_train_id(100) is owner
    assert events == [("cancel", CommandScope.TRAIN, 100)]
    assert timers == []


def test_non_deletable_train_has_no_cleanup_side_effects(deletion, monkeypatch):
    store, events, timers = deletion
    train = owner_train(store)
    # is_deletable is inherited from ComponentState; keep the existence check.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(TrainState, "is_deletable", property(lambda self: False))

    assert not train.clear(clear_db=True)

    assert events == []
    assert timers == []
    assert ComponentStateStore.by_pseudo_train_id(100) is train


def test_invalid_member_record_aborts_before_removing_train(deletion):
    store, events, timers = deletion
    train = owner_train(store)
    add_state(CommandScope.ENGINE, 3233)
    data_for(train).consist_comps = [ConsistComponent(3233, 1)]

    with pytest.raises(ValueError, match="3233"):
        train.clear(clear_db=True)

    assert not train.is_deleted
    assert events == []
    assert timers == []


def test_delayed_delete_snapshot_cannot_remove_a_replacement(deletion):
    _, _, _ = deletion
    old = add_state(CommandScope.ENGINE, 37)
    replacement = add_state(CommandScope.ENGINE, 37)

    ComponentStateStore.delete_state(old)

    assert ComponentStateStore.get_state(CommandScope.ENGINE, 37, create=False) is replacement


def test_retired_pseudo_without_cached_shadow_cancels_pending_commands_and_rejects_echoes(deletion, monkeypatch):
    store, _, _ = deletion
    train = owner_train(store)
    cancel = Mock()
    monkeypatch.setattr(CommBuffer, "cancel_delayed_requests", cancel)

    assert train.clear(clear_db=True)

    cancel.assert_called_once_with(100, scope=CommandScope.TRAIN)
    store(CommandReq.build(TMCC2EngineCommandEnum.BELL_ON, 100, scope=CommandScope.TRAIN))
    assert ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False) is None


def test_deleting_owner_does_not_cancel_real_train_at_pseudo_address(deletion, monkeypatch):
    store, events, _ = deletion
    train = owner_train(store)
    store(train_record(address=100, pseudo_id=101, record_no=12))
    cancel = Mock()
    monkeypatch.setattr(CommBuffer, "cancel_delayed_requests", cancel)

    assert train.clear(clear_db=True)

    cancel.assert_not_called()
    assert ("cancel", CommandScope.TRAIN, 100) not in events


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
# Install a live ramp and identity directly, without discovering a component database record.
# noinspection PyProtectedMember
def test_clear_aborts_live_ramp_without_component_data(monkeypatch, scope):
    from pytrain.protocol.sequence.speed_ramp import RampRegistry

    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    ComponentStateStore.build()
    registry = Mock()
    monkeypatch.setattr(RampRegistry, "build", classmethod(lambda cls: registry))
    cancel = Mock()
    monkeypatch.setattr(CommBuffer, "cancel_delayed_requests", cancel)
    state = TrainState() if scope is CommandScope.TRAIN else EngineState()
    state._address = 37
    ramp = Mock()
    state._ramp = ramp
    ComponentStateStore.set_state(scope, 37, state)

    assert state.clear()

    registry.abort.assert_called_once_with(state, "delete", target_speed=0, hard_stop=True, yield_speed=0)
    ramp.abort.assert_called_once_with("delete", target_speed=0, hard_stop=True, yield_speed=0)
    cancel.assert_called_once_with(state)
    assert state.ramp is None
    assert state.is_deleted


def test_record_zero_is_a_valid_train_membership_reference(deletion):
    store, events, timers = deletion
    store(train_record(address=451, record_no=0))
    train = ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False)
    assert isinstance(train, TrainState)
    add_state(CommandScope.ENGINE, 3233, record_no=4, membership=0)

    assert train.clear(clear_db=True)
    assert ("cleanup", 3233, 0.0) in events
    timers[0][1]()

    requests = next(event[1] for event in events if event[0] == "delete")
    assert requests[0].record_no == 0


def test_replacement_at_same_address_survives_old_delete_callback(deletion):
    store, events, timers = deletion
    old = owner_train(store)
    add_state(CommandScope.ENGINE, 37, membership=100)
    assert old.clear(clear_db=True)
    store(train_record(address=451, pseudo_id=101, record_no=8))
    replacement = ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False)
    assert isinstance(replacement, TrainState)
    assert replacement.record_no == 8

    timers[0][1]()

    assert ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False) is replacement
    requests = next(event[1] for event in events if event[0] == "delete")
    assert requests[0].record_no == 7
    assert ComponentStateStore.by_pseudo_train_id(101) is replacement


def test_delete_respects_notification_flag_for_train_and_shadow(deletion):
    store, _, _ = deletion
    train = owner_train(store)
    shadow = add_state(CommandScope.TRAIN, 100)
    train.changed.clear()
    shadow.changed.clear()

    assert train.clear(notify=False, clear_db=True)

    assert not train.changed.is_set()
    assert not shadow.changed.is_set()


# Simulate a cached engine identity whose configuration has not arrived yet.
# noinspection PyProtectedMember
def test_member_without_database_data_aborts_before_deletion(deletion):
    store, events, timers = deletion
    train = owner_train(store)
    engine = EngineState()
    engine._address = 37
    ComponentStateStore.set_state(CommandScope.ENGINE, 37, engine)
    data_for(train).consist_comps = [ConsistComponent(37, 2)]

    with pytest.raises(ValueError, match="37"):
        train.clear(clear_db=True)

    assert not train.is_deleted
    assert events == []
    assert timers == []


def test_four_digit_train_without_record_identity_aborts_before_deletion(deletion):
    _, events, timers = deletion
    train = add_state(CommandScope.TRAIN, 451)

    with pytest.raises(ValueError, match="record"):
        train.clear(clear_db=True)

    assert not train.is_deleted
    assert events == []
    assert timers == []


def test_delayed_d4_delete_does_not_clear_record_reallocated_to_another_train(deletion):
    store, events, timers = deletion
    old = owner_train(store)
    add_state(CommandScope.ENGINE, 37, membership=100)
    assert old.clear(clear_db=True)
    store(train_record(address=452, pseudo_id=101, record_no=7))
    replacement = ComponentStateStore.by_pseudo_train_id(101)

    timers[0][1]()

    assert not any(event[0] == "delete" for event in events)
    assert ComponentStateStore.by_pseudo_train_id(101) is replacement


def test_delayed_two_digit_delete_preserves_explicitly_recreated_train(deletion):
    _, events, timers = deletion
    old = add_state(CommandScope.TRAIN, 9)
    add_state(CommandScope.ENGINE, 37, membership=9)
    assert old.clear(clear_db=True)
    replacement = add_state(CommandScope.TRAIN, 9)

    timers[0][1]()

    assert not any(event[0] == "delete" for event in events)
    assert ComponentStateStore.get_state(CommandScope.TRAIN, 9, create=False) is replacement


def two_digit_train_record(address: int, active: bool = True) -> BaseReq:
    data = bytearray(b"\xff" * 192)
    if active:
        data[2] = 3
        data[0x1E] = 4
        data[0x1F:0x23] = b"TEST"
    request = BaseReq(
        address,
        PdiCommand.BASE_MEMORY,
        flags=2,
        scope=CommandScope.TRAIN,
        start=0,
        data_length=192,
        data_bytes=bytes(data),
    )
    return BaseReq(request.as_bytes)


@pytest.mark.parametrize("d4", [False, True], ids=["2d", "d4"])
# Exercise incoming-packet dispatch directly, without its queue worker or network I/O.
# noinspection PyProtectedMember
def test_confirmed_base_deletion_allows_fresh_discovery_of_same_record_identity(deletion, d4):
    from pytrain.pdi.pdi_listener import PdiDispatcher

    store, _, _ = deletion
    if d4:
        train = owner_train(store)
        stale = train_record(address=451, record_no=7)
        acknowledgment = D4Req(7, PdiCommand.D4_TRAIN, D4Action.CLEAR)
        address = 451
    else:
        store(two_digit_train_record(9))
        train = ComponentStateStore.get_state(CommandScope.TRAIN, 9, create=False)
        stale = two_digit_train_record(9)
        acknowledgment = two_digit_train_record(9, active=False)
        assert not acknowledgment.is_active
        address = 9
    assert isinstance(train, TrainState)
    assert train.clear(clear_db=True)
    store(stale)
    assert ComponentStateStore.get_state(CommandScope.TRAIN, address, create=False) is None
    dispatcher = Mock(spec=PdiDispatcher, is_broadcasts_enabled=False)

    PdiDispatcher._dispatch_request(dispatcher, acknowledgment)
    store(stale)  # A new read after the confirmed deletion is a fresh discovery.

    replacement = ComponentStateStore.get_state(CommandScope.TRAIN, address, create=False)
    assert isinstance(replacement, TrainState)
    assert not replacement.is_deleted
    assert replacement is not train


# Engine and train record numbers occupy separate tables.
# noinspection PyProtectedMember
def test_engine_delete_ack_does_not_release_train_retirement(deletion):
    from pytrain.pdi.pdi_listener import PdiDispatcher

    store, _, _ = deletion
    train = owner_train(store)
    assert train.clear(clear_db=True)
    dispatcher = Mock(spec=PdiDispatcher, is_broadcasts_enabled=False)

    PdiDispatcher._dispatch_request(dispatcher, D4Req(7, PdiCommand.D4_ENGINE, D4Action.CLEAR))
    store(train_record(address=451, record_no=7))

    assert ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False) is None


def test_member_and_pseudo_ramps_cancel_while_owner_is_still_registered(deletion, monkeypatch):
    store, _, _ = deletion
    train = owner_train(store)
    add_state(CommandScope.ENGINE, 37, membership=100)
    add_state(CommandScope.TRAIN, 100)
    canceled = []

    def cancel(state, *_args, **_kwargs):
        assert ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False) is train
        assert ComponentStateStore.by_pseudo_train_id(100) is train
        canceled.append((state.scope, state.address))

    monkeypatch.setattr(EngineState, "cancel_ramps", cancel)

    assert train.clear(clear_db=True)

    assert (CommandScope.TRAIN, 451) in canceled
    assert (CommandScope.TRAIN, 100) in canceled
    assert (CommandScope.ENGINE, 37) in canceled


def test_deletion_during_roster_update_does_not_recreate_default_state(deletion, monkeypatch):
    store, _, _ = deletion
    train = owner_train(store)

    def delete_during_update(state, _command):
        assert state is train
        assert state.clear(clear_db=True)

    # update is inherited from ComponentState; retain the existence check.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(TrainState, "update", delete_during_update)

    store(train_record(address=451, record_no=7))

    assert ComponentStateStore.get_state(CommandScope.TRAIN, 451, create=False) is None
    assert ComponentStateStore.by_pseudo_train_id(100) is None


# Exercise reindexing of an old snapshot after it was removed from the store.
# noinspection PyProtectedMember
def test_unregistered_train_snapshot_cannot_reclaim_pseudo_index(deletion):
    store, _, _ = deletion
    train = owner_train(store)
    ComponentStateStore.delete_state(train)

    store._index_pseudo_train(train)

    assert ComponentStateStore.by_pseudo_train_id(100) is None


def test_deleting_d4_owner_removes_pseudo_state_without_base_memory_clear(deletion):
    store, events, timers = deletion
    owner = owner_train(store)
    pseudo = add_state(CommandScope.TRAIN, 100)

    assert owner.clear(clear_db=True)

    assert pseudo.is_deleted
    assert ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False) is None
    assert ComponentStateStore.by_pseudo_train_id(100) is None
    assert timers == []
    requests = [request for event in events if event[0] == "delete" for request in event[1]]
    assert len(requests) == 1
    assert isinstance(requests[0], D4Req)
    assert requests[0].pdi_command is PdiCommand.D4_TRAIN
    assert requests[0].action is D4Action.CLEAR
    assert requests[0].record_no == 7
    assert requests[0].as_bytes[1] == 0x2F
    assert not any(request.as_bytes[1] == 0x26 for request in requests)


def test_orphaned_pseudo_state_is_removed_locally_even_when_database_clear_requested(deletion):
    _, events, timers = deletion
    pseudo = add_state(CommandScope.TRAIN, 100)

    assert pseudo.clear(clear_db=True)

    assert pseudo.is_deleted
    assert ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False) is None
    assert events == [("cancel", CommandScope.TRAIN, 100)]
    assert timers == []


def test_old_deleted_pseudo_object_cannot_delete_new_owner(deletion):
    store, _, _ = deletion
    original = owner_train(store)
    old_shadow = add_state(CommandScope.TRAIN, 100)
    assert old_shadow.clear(clear_db=False)
    assert original.clear(clear_db=True)
    store(train_record(address=452, pseudo_id=100, record_no=8))
    replacement = ComponentStateStore.by_pseudo_train_id(100)
    assert isinstance(replacement, TrainState)

    assert not old_shadow.clear(clear_db=True)

    assert not replacement.is_deleted
    assert ComponentStateStore.by_pseudo_train_id(100) is replacement


def test_delete_reports_orphan_cleanup_without_reporting_roster_members(deletion, caplog):
    store, events, _ = deletion
    train = owner_train(store)
    add_state(CommandScope.ENGINE, 37, membership=100)
    add_state(CommandScope.ENGINE, 44, membership=100)
    add_state(CommandScope.ENGINE, 55, membership=9)
    data_for(train).consist_comps = [ConsistComponent(37, 2)]

    with caplog.at_level("INFO", logger="pytrain.db.component_state"):
        assert train.clear(clear_db=True)

    messages = [record.getMessage() for record in caplog.records if "orphaned" in record.getMessage()]
    assert messages == ["Removing orphaned Engine 44 from Train 451 (not listed in consist roster)"]
    assert [event[1] for event in events if event[0] == "cleanup"] == [37, 44]
