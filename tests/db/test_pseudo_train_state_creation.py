"""Pseudo train traffic never creates independent train database state."""

from unittest.mock import Mock

import pytest

from pytrain.comm.comm_buffer import CommBuffer
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.engine_state import TrainState
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum

from .test_pseudo_train_index import train_record


# Build a local store without sockets, receivers, timers, or sender threads.
# noinspection PyProtectedMember
@pytest.fixture
def pseudo_store(monkeypatch):
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    monkeypatch.setattr(CommBuffer, "is_server", staticmethod(lambda: False))
    monkeypatch.setattr(ComponentStateStore, "is_state_synchronized", classmethod(lambda cls: False))
    return ComponentStateStore.build()


def pseudo_command(address, command=TMCC2EngineCommandEnum.DIESEL_RPM):
    # Encode seven-bit pseudo addressing explicitly, including before discovery.
    bits = command.value.bits | (address << 9)
    return CommandReq.from_bytes(b"\xf9" + bits.to_bytes(2, "big"))


@pytest.mark.parametrize("address", [100, 101, 127])
@pytest.mark.parametrize("known_owner", [False, True])
def test_pseudo_command_echo_does_not_create_state(pseudo_store, address, known_owner):
    if known_owner:
        pseudo_store(train_record(address=451, pseudo_id=address))
    command = pseudo_command(address)
    assert command.is_pseudo_train

    pseudo_store(command)

    assert ComponentStateStore.get_state(CommandScope.TRAIN, address, create=False) is None
    assert address not in pseudo_store.addresses(CommandScope.TRAIN)


@pytest.mark.parametrize("address", [100, 101, 127])
@pytest.mark.parametrize("known_owner", [False, True])
def test_pseudo_database_sync_does_not_create_state_or_write(pseudo_store, address, known_owner):
    if known_owner:
        pseudo_store(train_record(address=451, pseudo_id=address))

    requests = BaseReq.update_eng(pseudo_command(address))

    assert requests == []
    assert ComponentStateStore.get_state(CommandScope.TRAIN, address, create=False) is None


@pytest.mark.parametrize("address", [100, 101, 127])
def test_lookup_never_constructs_placeholder_at_known_pseudo_id(pseudo_store, address):
    pseudo_store(train_record(address=451, pseudo_id=address))

    assert ComponentStateStore.get_state(CommandScope.TRAIN, address) is None
    assert address not in pseudo_store.addresses(CommandScope.TRAIN)


@pytest.mark.parametrize("address", [100, 101, 127])
def test_genuine_d4_train_in_pseudo_id_range_is_still_discovered(pseudo_store, address):
    pseudo_store(train_record(address=address, pseudo_id=255, record_no=7))

    state = ComponentStateStore.get_state(CommandScope.TRAIN, address)

    assert isinstance(state, TrainState)
    assert state.address == address
    assert state.record_no == 7
    assert state.is_d4


def test_pseudo_echo_cannot_update_genuine_d4_train_with_same_number(pseudo_store):
    pseudo_store(train_record(address=451, pseudo_id=100, record_no=7))
    pseudo_store(train_record(address=100, pseudo_id=255, record_no=8))
    real = ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False)
    assert isinstance(real, TrainState)
    before = real.last_updated

    pseudo_store(pseudo_command(100))
    assert BaseReq.update_eng(pseudo_command(100)) == []

    assert real.last_updated == before
    owner = ComponentStateStore.by_pseudo_train_id(100)
    assert isinstance(owner, TrainState)
    assert owner.address == 451
    assert ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False) is real


def test_pseudo_echo_does_not_change_owner_or_trigger_refresh(pseudo_store, monkeypatch):
    pseudo_store(train_record(address=451, pseudo_id=100))
    owner = ComponentStateStore.by_pseudo_train_id(100)
    assert isinstance(owner, TrainState)
    before = owner.last_updated
    refresh = Mock()
    monkeypatch.setattr(BaseReq, "create_base_query_request", refresh)

    pseudo_store(pseudo_command(100))
    assert BaseReq.update_eng(pseudo_command(100)) == []

    refresh.assert_not_called()
    assert owner.last_updated == before
    assert ComponentStateStore.by_pseudo_train_id(100) is owner
    assert pseudo_store.keys(CommandScope.TRAIN) == [451]


def test_normal_two_digit_train_echo_still_creates_state(pseudo_store):
    pseudo_store(pseudo_command(20))

    assert isinstance(ComponentStateStore.get_state(CommandScope.TRAIN, 20, create=False), TrainState)


def test_stale_two_digit_database_record_for_pseudo_id_is_ignored(pseudo_store):
    # Reuse a complete train payload but wrap it as an invalid two-digit record 100.
    payload = train_record(address=451).data_bytes
    reply = BaseReq(100, PdiCommand.BASE_MEMORY, scope=CommandScope.TRAIN, data_bytes=payload, data_length=192)

    pseudo_store(BaseReq(reply.as_bytes))

    assert ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False) is None


@pytest.mark.usefixtures("pseudo_store")
@pytest.mark.parametrize("address", [100, 101, 127])
def test_unassigned_numeric_slot_can_still_be_used_for_a_new_four_digit_train(address):
    assert not ComponentStateStore.is_pseudo_train_id(address)

    state = ComponentStateStore.get_state(CommandScope.TRAIN, address)

    assert isinstance(state, TrainState)
    assert state.address == address
    assert ComponentStateStore.get_state(CommandScope.TRAIN, address, create=False) is state
