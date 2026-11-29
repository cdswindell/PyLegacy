"""Verify partial memory decoding and state updates for Base and D4 layouts."""

from unittest.mock import Mock

import pytest

from src.pytrain.comm.comm_buffer import CommBuffer
from src.pytrain.db.comp_data import CompDataHandler, EngineData, TrainData, SCOPE_TO_COMP_MAP
from src.pytrain.db.component_state_store import ComponentStateStore
from src.pytrain.db.engine_state import EngineState, TrainState
from src.pytrain.pdi.base_req import BaseReq
from src.pytrain.pdi.constants import D4Action, PdiCommand
from src.pytrain.pdi.d4_req import D4Req
from src.pytrain.pdi.pdi_listener import PdiDispatcher
from src.pytrain.protocol.constants import CommandScope


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch):
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    monkeypatch.setattr(CommBuffer, "is_server", staticmethod(lambda: False))
    monkeypatch.setattr(ComponentStateStore, "is_state_synchronized", classmethod(lambda cls: False))


@pytest.mark.parametrize(
    "data_cls, address, start, payload, expected",
    [
        (EngineData, 7, 0x1C, b"\xff\xff", [("_train_tmcc_id", 255), ("_train_unit", 255)]),
        (EngineData, 1234, 0xB4, b"\xff\xff\xff", [("_train_record_no", 65535), ("_train_unit_4d", 255)]),
        (TrainData, 7, 0x6F, b"\x12", [("_consist_flags", 18)]),
        (TrainData, 1234, 0x6D, b"\x12", [("_consist_flags", 18)]),
        (TrainData, 1234, 0xB6, b"\x64", [("_pseudo_train_id", 100)]),
        (EngineData, 7, 0x10, b"\xaa\x12\x34", [("_unk_11", 18), ("_unk_12", 52)]),
        (EngineData, 7, 0x05, b"\xaa\x12\x34", [("_unk_6", 18), ("_speed", 52)]),
        (EngineData, 7, 0x04, b"\x12", []),
        (EngineData, 1234, 0xB4, b"\x12", []),
        (EngineData, 7, 0x1C, b"", []),
    ],
)
def test_partial_decoder_returns_complete_fields_without_mutating_record(data_cls, address, start, payload, expected):
    component = data_cls(None, address)
    before = component.as_bytes()

    assert component.parse_partial(payload, start) == expected

    assert component.as_bytes() == before


@pytest.mark.parametrize("d4, expected", [(False, []), (True, [("_train_record_no", 0x1234)])])
def test_partial_decoder_explicit_layout_overrides_retained_layout(d4, expected):
    component = EngineData(None, 1234, d4=not d4)

    assert component.parse_partial(b"\x34\x12", 0xB4, d4=d4) == expected


def test_partial_decoder_does_not_pad_incomplete_text():
    component = EngineData(None, 7)

    assert component.parse_partial(b"Pennsy", 0x1F) == []
    assert component.parse_partial(b"Pennsy" + b"\xff" * 25, 0x1F) == [("_road_name", "Pennsy")]


def test_partial_decoder_continues_after_one_field_fails(monkeypatch):
    component = EngineData(None, 7)
    handler = SCOPE_TO_COMP_MAP[CommandScope.ENGINE][0x1C]
    assert isinstance(handler, CompDataHandler)
    monkeypatch.setattr(handler, "from_bytes", Mock(side_effect=ValueError("bad byte")))

    assert component.parse_partial(b"\x0c\x03\x06", 0x1C) == [("_train_unit", 3), ("_road_name_len", 6)]


def test_partial_decoder_rejects_negative_start():
    with pytest.raises(ValueError, match="start must not be negative"):
        EngineData(None, 7).parse_partial(b"\x00", -1)


# These state setup fields establish an existing record without starting listeners.
# noinspection PyProtectedMember
def known_state(scope: CommandScope, address: int) -> tuple[EngineState, EngineData]:
    state = TrainState(scope) if scope == CommandScope.TRAIN else EngineState(scope)
    state.initialize(scope, address)
    state._address = address
    state._empty = False
    if address > 99:
        state._d4_rec_no = 574
        state._is_d4 = True
    ComponentStateStore.build()
    ComponentStateStore.set_state(scope, address, state)
    component = state.comp_data
    assert isinstance(component, EngineData)
    return state, component


def test_two_byte_base_clear_updates_both_fields_and_remains_serializable():
    state, component = known_state(CommandScope.ENGINE, 7)
    component.train_tmcc_id = 12
    component.train_unit = 1
    request = BaseReq(7, PdiCommand.BASE_MEMORY, start=0x1C, data_length=2, data_bytes=b"\xff\xff")

    state.update(BaseReq(request.as_bytes))
    assert state.comp_data is component

    assert component.train_tmcc_id == 255
    assert component.train_unit == 255
    assert component.as_bytes()[0x1C:0x1E] == b"\xff\xff"


def test_base_partial_update_respects_declared_payload_length():
    state, component = known_state(CommandScope.ENGINE, 7)
    component.train_tmcc_id = 12
    component.train_unit = 1
    request = BaseReq(7, PdiCommand.BASE_MEMORY, start=0x1C, data_length=1, data_bytes=b"\xff\xff")

    state.update(BaseReq(request.as_bytes))
    assert state.comp_data is component

    assert component.train_tmcc_id == 255
    assert component.train_unit == 1


@pytest.mark.parametrize("action", [D4Action.QUERY, D4Action.UPDATE])
@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
def test_d4_partial_routes_by_record_number_and_updates_state(scope, action):
    state, component = known_state(scope, 1234)
    if scope == CommandScope.ENGINE:
        component.train_record_no = 12
        component.train_unit_4d = 1
        start, payload = 0xB4, b"\xff\xff\xff"
    else:
        start, payload = 0x6D, b"\x12"
    command = PdiCommand.D4_TRAIN if scope == CommandScope.TRAIN else PdiCommand.D4_ENGINE
    request = D4Req(574, command, action, start=start, data_length=len(payload), data_bytes=payload, timestamp=0)
    response = D4Req(request.as_bytes)
    dispatcher = Mock(spec=PdiDispatcher)
    dispatcher.is_broadcasts_enabled = False
    dispatcher.is_server = False
    dispatcher._publish_request_topics.side_effect = lambda req, addressed: state.update(req) if addressed else None

    # Exercise the dispatcher synchronously without a worker thread or client sockets.
    # noinspection PyProtectedMember
    PdiDispatcher._dispatch_request(dispatcher, response)

    assert state.comp_data is component
    assert response.tmcc_id == 1234
    dispatcher._publish_request_topics.assert_called_once_with(response, True)
    if scope == CommandScope.ENGINE:
        assert component.train_record_no == 65535
        assert component.train_unit_4d == 255
    else:
        assert component.consist_flags == 0x12
    assert component.as_bytes()[start : start + len(payload)] == payload


def test_unknown_d4_partial_does_not_create_or_route_state():
    response = D4Req(574, PdiCommand.D4_ENGINE, D4Action.UPDATE, start=0x07, data_bytes=b"\x12")
    dispatcher = Mock(spec=PdiDispatcher)
    dispatcher.is_broadcasts_enabled = False
    dispatcher.is_server = False

    # Exercise record-number resolution without starting a dispatcher thread.
    # noinspection PyProtectedMember
    PdiDispatcher._dispatch_request(dispatcher, response)

    dispatcher._publish_request_topics.assert_not_called()
    assert not ComponentStateStore.is_built()


def test_standard_train_partial_updates_its_consist_flags():
    state, component = known_state(CommandScope.TRAIN, 7)
    request = BaseReq(
        7, PdiCommand.BASE_MEMORY, scope=CommandScope.TRAIN, start=0x6F, data_length=1, data_bytes=b"\x12"
    )

    state.update(BaseReq(request.as_bytes))
    assert state.comp_data is component

    assert component.consist_flags == 0x12
    assert component.as_bytes()[0x6F] == 0x12


@pytest.mark.parametrize("action", [D4Action.QUERY, D4Action.UPDATE])
def test_partial_pseudo_response_updates_all_covered_fields_and_index(action):
    state, component = known_state(CommandScope.TRAIN, 1234)
    component.pseudo_train_id = 100
    ComponentStateStore.set_state(CommandScope.TRAIN, 1234, state)
    store = ComponentStateStore.build()
    payload = b"\x65\xff1234\x78\x56\x34\x12"
    response = D4Req(
        574, PdiCommand.D4_TRAIN, action, start=0xB6, data_length=len(payload), data_bytes=payload, timestamp=0
    )

    store(D4Req(response.as_bytes))

    assert component.pseudo_train_id == 101
    assert component.timestamp == 0x12345678
    assert ComponentStateStore.by_pseudo_train_id(100) is None
    assert ComponentStateStore.by_pseudo_train_id(101) is state
    assert component.as_bytes()[0xB6:0xC0] == payload


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
@pytest.mark.parametrize("start", [0x07, 0x08, 0x0C])
def test_d4_update_ack_without_data_preserves_component(scope, start):
    state, component = known_state(scope, 1234)
    record_no = state.record_no
    assert record_no is not None

    command = PdiCommand.D4_TRAIN if scope == CommandScope.TRAIN else PdiCommand.D4_ENGINE
    request = D4Req(
        record_no,
        command,
        D4Action.UPDATE,
        start=start,
        data_length=1,
        data_bytes=None,
        timestamp=0,
    )
    response = D4Req(request.as_bytes)

    # The dispatcher resolves the record number before updating state.
    response.tmcc_id = state.tmcc_id

    assert response.data_length == 1
    assert response.data_bytes is None
    before = component.as_bytes()

    state.update(response)

    assert state.comp_data is component
    assert component.as_bytes() == before
