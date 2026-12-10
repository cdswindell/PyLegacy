#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
#

import re
import types
from dataclasses import FrozenInstanceError
from inspect import signature
from threading import RLock
from typing import Optional
from unittest.mock import Mock

import pytest

from src.pytrain.db.comp_data import (
    AccessoryData,
    BitUpdate,
    CompData,
    CompDataHandler,
    CompDataMixin,
    EngineData,
    FIRST_DATUM_ADDR,
    RouteData,
    SwitchData,
    TrainData,
    UpdatePkg,
)
from src.pytrain.db.component_state_store import ComponentStateStore
from src.pytrain.db.components import RouteComponent
from src.pytrain.db.engine_state import EngineState
from src.pytrain.pdi.base_req import BaseReq
from src.pytrain.pdi.constants import D4Action, PdiCommand
from src.pytrain.pdi.d4_req import D4Req
from src.pytrain.pdi.pdi_req import PdiReq
from src.pytrain.protocol.command_req import CommandReq
from src.pytrain.protocol.constants import LEGACY_CONTROL_TYPE, CommandScope
from src.pytrain.protocol.multibyte.multibyte_constants import TMCC2EffectsControl, TMCC2EngineCommandEnumEx
from src.pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from src.pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum


CLEAR_ROAD_NAME_NUMBER_DATA = b"\x00" + (b"\xff" * 31) + b"\x00" + (b"\xff" * 4)
GET_STATE_SIGNATURE = signature(ComponentStateStore.get_state)


def assert_read_only_state_lookups(get_state: Mock, scope: CommandScope, address: int):
    get_state.assert_called()
    for lookup in get_state.call_args_list:
        bound = GET_STATE_SIGNATURE.bind(*lookup.args, **lookup.kwargs)
        bound.apply_defaults()
        assert bound.args == (scope, address, False)


@pytest.fixture(autouse=True)
def isolated_state_store(monkeypatch):
    # Packet construction can initialize the store; restore its cached references after the test.
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    for cls in (CompData, EngineData, TrainData):
        # Reset the inherited cache so packet construction cannot leak state between tests.
        # noinspection PyUnresolvedReferences
        monkeypatch.setattr(cls, "_state_store", None)


def road_number_update_data(road_number_text: Optional[str]) -> bytes:
    road_number_len = len(road_number_text) if road_number_text else 0
    return road_number_len.to_bytes(1, "big") + PdiReq.encode_text(road_number_text, 4)


def train_record(consist_flags_addr: int, consist_flags: int, tmcc_id: Optional[int] = None) -> bytes:
    """
    A train record as the Base sends it. A 4-digit train arrives over the D4 channel and
    carries its own id, as text, in the record; a 1-99 train arrives over the base memory
    channel, which supplies the id, and keeps its lighting byte where the D4 layout keeps
    the consist flags.
    """
    buf = bytearray(b"\xff" * PdiReq.scope_record_length(CommandScope.TRAIN))
    buf[0x00] = buf[0x01] = 0x00  # prev/next link
    buf[0x02] = 3  # record type: train
    buf[0x1E] = 6
    buf[0x1F : 0x1F + 6] = b"Pennsy"
    buf[consist_flags_addr] = consist_flags
    if tmcc_id is not None:
        buf[0xB8:0xBC] = str(tmcc_id).zfill(4).encode("ascii")
    return bytes(buf)


# Pytest creates these test instances; a constructor would prevent collection.
# noinspection PyClassHasNoInit
class TestBitUpdate:
    @pytest.mark.parametrize("bit", range(8))
    @pytest.mark.parametrize("enabled", [False, True])
    def test_preserves_other_bits_and_is_idempotent_for_every_byte(self, bit: int, enabled: bool):
        update = BitUpdate(bit=bit, enabled=enabled)
        mask = 1 << bit
        for current in range(256):
            result = update(current)
            assert 0 <= result <= 255
            assert result & ~mask == current & ~mask
            assert bool(result & mask) is enabled
            assert update(result) == result

    @pytest.mark.parametrize("bit", [-1, 8, 255, None, 1.0, "0", True, False])
    def test_rejects_invalid_bit(self, bit):
        with pytest.raises(ValueError, match="Bit position"):
            # Invalid types deliberately exercise runtime validation.
            # noinspection PyTypeChecker
            BitUpdate(bit=bit, enabled=True)

    @pytest.mark.parametrize("current", [-1, 256, None, 1.0, "0", b"\x00", True, False])
    @pytest.mark.parametrize("enabled", [False, True])
    def test_rejects_invalid_byte(self, current, enabled):
        with pytest.raises(ValueError, match="Current byte"):
            # Invalid types deliberately exercise runtime validation.
            # noinspection PyTypeChecker
            BitUpdate(bit=0, enabled=enabled)(current)

    @pytest.mark.parametrize(("field", "value"), [("bit", 1), ("enabled", False)])
    def test_is_immutable(self, field, value):
        update = BitUpdate(bit=0, enabled=True)
        with pytest.raises(FrozenInstanceError):
            setattr(update, field, value)


# Pytest creates these test instances; a constructor would prevent collection.
# noinspection PyClassHasNoInit
class TestCompData:
    @pytest.mark.parametrize("components", [None, [], [RouteComponent(99, 0x81), RouteComponent(1, 0x83)]])
    def test_route_components_request_is_component_only_and_nonmutating(self, components):
        data = RouteData(None, tmcc_id=7)
        data.set_road_name_req("Yard Route")
        data.set_road_number_req(1234)
        data.prev_link = 3
        data.next_link = 8
        data.components = [RouteComponent(2, 0)]
        before = data.as_bytes()
        original = data.components

        req = data.set_components_req(components)

        assert isinstance(req, BaseReq)
        assert req.pdi_command == PdiCommand.BASE_MEMORY
        assert req.scope == CommandScope.ROUTE
        assert req.tmcc_id == 7
        assert req.flags == 0xC3
        assert req.start == 0x60
        assert req.data_length == 32
        assert req.data_bytes == RouteComponent.to_bytes(components)
        decoded = BaseReq(req.as_bytes)
        assert decoded.start == 0x60
        assert decoded.data_bytes == req.data_bytes
        assert decoded.flags == 0xC3
        assert data.as_bytes() == before
        assert data.components is original

    def test_route_record_roundtrip_preserves_order_and_metadata(self):
        data = RouteData(None, 7)
        data.set_road_name_req("Yard Route")
        data.set_road_number_req(12)
        data.prev_link = 3
        data.next_link = 8
        data.components = [RouteComponent(99, 0x81), RouteComponent(1, 0x83), RouteComponent(99, 0x80)]
        raw = data.as_bytes()
        restored = RouteData(raw, 7)
        assert [(c.tmcc_id, c.flags) for c in restored.components] == [(99, 0x81), (1, 0x83), (99, 0x80)]
        assert restored.road_name == "Yard Route"
        assert restored.road_number == "0012"
        assert restored.prev_link == 3
        assert restored.next_link == 8
        assert restored.as_bytes() == raw
        req = restored.set_components_req(restored.components)
        assert isinstance(req, BaseReq)
        assert req.data_bytes == raw[0x60:0x80]

    @pytest.mark.parametrize("tmcc_id", [0, 100, None, True])
    def test_route_components_request_rejects_invalid_route_id(self, tmcc_id):
        with pytest.raises(ValueError, match="Route ID"):
            RouteData(None, tmcc_id).set_components_req([])

    def test_comp_data_handler(self):
        # default handler
        h = CompDataHandler("_speed")
        assert h.field == "_speed"
        assert h.length == 1
        assert callable(h.from_bytes)
        assert callable(h.to_bytes)
        assert h.is_d4_only is False

        # custom handler (multibyte, d4_only)
        to_bytes_called = []

        def _to_bytes(x: int) -> bytes:
            to_bytes_called.append(True)
            return x.to_bytes(2, "little")

        h2 = CompDataHandler("_bt_id", length=2, to_bytes=_to_bytes, d4_only=True)
        assert h2.field == "_bt_id"
        assert h2.length == 2
        assert h2.is_d4_only is True
        # smoke tests conversion callback
        bts = h2.to_bytes(513)  # 0x0201
        assert bts == b"\x01\x02"
        assert to_bytes_called, "custom to_bytes must be invoked"

    def test_update_pkg(self):
        pkg = UpdatePkg("speed", 0x07, 1, b"\x2a")
        s = repr(pkg)
        # format: "<field>: Address: <hex> Length: <len> data: <hex data>"
        assert "speed" in s
        assert "Address: 0x7" in s
        assert "Length: 1" in s
        assert re.search(r"data:\s*2a", s) is not None

    def test_comp_data_from_bytes_factory(self):
        # Build a buffer of correct length for each scope and ensure subclass is returned
        for scope, expected_cls in [
            (CommandScope.ENGINE, EngineData),
            (CommandScope.TRAIN, TrainData),
            (CommandScope.ACC, AccessoryData),
            (CommandScope.SWITCH, SwitchData),
            (CommandScope.ROUTE, RouteData),
        ]:
            buf = b"\xff" * PdiReq.scope_record_length(scope)
            tmcc_id = 1234 if scope in {CommandScope.ENGINE, CommandScope.TRAIN} else 12
            obj = CompData.from_bytes(buf, scope, tmcc_id=tmcc_id)
            assert isinstance(obj, expected_cls)
            assert obj._scope == scope  # internal scope set by base class

        with pytest.raises(ValueError):
            # Invalid scope must raise
            CompData.from_bytes(b"", types.SimpleNamespace(name="BOGUS"), tmcc_id=1)  # type: ignore[arg-type]

    # Base memory supplies the external ID separately; the D4 channel embeds it at 0xB8.
    # Preserve the channel's train layout when serializing, even for an ID below 100.
    def test_a_four_digit_train_record_is_read_and_written_with_the_d4_layout(self):
        rec = train_record(0x6D, 0b10101010, tmcc_id=1234)

        train = CompData.from_bytes(rec, CommandScope.TRAIN)  # the D4 channel supplies no id

        assert isinstance(train, TrainData)
        assert train.tmcc_id == 1234  # it came from the record
        assert train.consist_flags == 0b10101010
        assert train.as_bytes() == rec

    def test_a_two_digit_train_record_is_read_and_written_with_the_standard_layout(self):
        rec = train_record(0x6F, 0b11001100)

        train = CompData.from_bytes(rec, CommandScope.TRAIN, tmcc_id=21)

        assert isinstance(train, TrainData)
        assert train.consist_flags == 0b11001100
        assert train.lighting == 0xFF  # the byte the D4 layout spends on the consist flags
        assert train.as_bytes() == rec

    def test_a_record_from_the_d4_channel_preserves_its_layout_with_a_two_digit_id(self):
        # An embedded two-digit ID must not switch the D4 record to the standard layout.
        rec = train_record(0x6D, 0b10101010, tmcc_id=21)

        train = CompData.from_bytes(rec, CommandScope.TRAIN)  # the D4 channel supplies no id

        assert isinstance(train, TrainData)
        assert train.tmcc_id == 21
        assert train.consist_flags == 0b10101010
        assert train.as_bytes() == rec

    def test_engine_data_is_legacy_flag_and_smoke_mapping(self):
        # Initialize with padded bytes so all fields get some numeric defaults
        buf = b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE)
        eng = EngineData(buf, tmcc_id=1000)

        # Default: not legacy unless control_type matches constant
        assert eng.is_legacy is False
        # Force legacy and tests TMCC2 smoke mapping via _tmcc attribute access
        eng._control_type = LEGACY_CONTROL_TYPE

        # Set raw base smoke value (0..3) and read TMCC2 enum via property mapping
        eng.smoke = 3  # sets _smoke directly via overridden __setattr__
        assert eng.smoke_tmcc == TMCC2EffectsControl.SMOKE_HIGH

        # Now flip to non-legacy mapping (TMCC1). Reading should map to TMCC1 enums.
        eng._control_type = 0x00  # anything different
        eng.smoke = 0
        assert eng.smoke_tmcc == TMCC1EngineCommandEnum.SMOKE_OFF

        # Setting smoke via TMCC mapping should store base value correctly
        eng._control_type = LEGACY_CONTROL_TYPE  # legacy again => use TMCC2 -> base map
        eng.smoke_tmcc = TMCC2EffectsControl.SMOKE_MEDIUM
        assert eng.smoke == 2

        eng._control_type = 0x00  # non-legacy => TMCC1 -> base map
        eng.smoke_tmcc = TMCC1EngineCommandEnum.SMOKE_ON
        assert eng.smoke == 1

    @pytest.mark.parametrize(
        "smoke, raw",
        [
            (TMCC1EngineCommandEnum.SMOKE_OFF, 0),
            (TMCC1EngineCommandEnum.SMOKE_ON, 1),
            (TMCC2EffectsControl.SMOKE_OFF, 0),
            (TMCC2EffectsControl.SMOKE_LOW, 1),
            (TMCC2EffectsControl.SMOKE_MEDIUM, 2),
            (TMCC2EffectsControl.SMOKE_HIGH, 3),
        ],
    )
    @pytest.mark.parametrize("control_type", [LEGACY_CONTROL_TYPE, 0x00, 0xFF])
    def test_engine_data_stores_a_smoke_level_from_either_syntax(self, control_type, smoke, raw):
        # a smoke command arrives in whichever syntax the controller speaks, which is not
        # always the one the record claims -- and the record may claim nothing at all;
        # choosing the map by control type dropped every level the other syntax owns to
        # off, so the Base 3 value is resolved from both maps
        eng = EngineData(b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE), tmcc_id=1000)
        eng._control_type = control_type

        eng.smoke_tmcc = smoke

        assert eng.smoke == raw

    @pytest.mark.parametrize("level", [TMCC1EngineCommandEnum.SMOKE_OFF, TMCC1EngineCommandEnum.SMOKE_ON])
    def test_a_tmcc1_smoke_level_is_stored_as_the_value_the_base_3_is_written(self, level):
        # the two directions of the TMCC1 map have to agree: the read direction is many to
        # one, as every level above off reads back as on, so inverting it to build the
        # write direction pegs on to whichever level was declared last -- and the record
        # then holds a level the Base 3 was never told, which a refresh silently undoes
        eng = EngineData(b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE), tmcc_id=1000)

        eng.smoke_tmcc = level

        pkgs = CompData.request_to_updates(CommandReq.build(level, 24))
        assert eng.smoke == pkgs[0].data_bytes[0]

    @pytest.mark.parametrize(
        "raw, level",
        [
            (0, TMCC1EngineCommandEnum.SMOKE_OFF),
            (1, TMCC1EngineCommandEnum.SMOKE_ON),
            (2, TMCC1EngineCommandEnum.SMOKE_ON),
            (3, TMCC1EngineCommandEnum.SMOKE_ON),
        ],
    )
    def test_engine_data_reads_any_smoke_level_as_on_without_a_legacy_record(self, raw, level):
        # the set path above resolves a level from either syntax, so a record can
        # legitimately hold 2 or 3 while its control type says nothing; the read path
        # chooses its map by that control type, and the TMCC1 map owned only 0 and 1, so
        # medium and high fell through its default and read back as off
        eng = EngineData(b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE), tmcc_id=1000)
        eng._control_type = 0x00
        eng._smoke = raw

        assert eng.smoke == raw
        assert eng.smoke_tmcc is level

    @pytest.mark.parametrize(
        "command, data, alias, expected",
        [
            (TMCC1EngineCommandEnum.SMOKE_ON, None, None, b"\x01"),
            (TMCC1EngineCommandEnum.NUMERIC, 9, TMCC1EngineCommandEnum.SMOKE_ON, b"\x01"),
            (TMCC1EngineCommandEnum.SMOKE_OFF, None, None, b"\x00"),
            (TMCC1EngineCommandEnum.NUMERIC, 8, TMCC1EngineCommandEnum.SMOKE_OFF, b"\x00"),
        ],
    )
    def test_a_tmcc1_smoke_keypress_writes_the_base_smoke_byte(self, command, data, alias, expected):
        # a TMCC1 numeric reaches this map only under the name the alias table gives it,
        # and the bare form only under its own, as it carries no data to be aliased by.
        # Saving the level makes it persist when a numeric requests a full record refresh.
        # That refresh replaces fields whose values were not saved to the Base 3.
        # None deliberately exercises commands with no data.
        # noinspection PyTypeChecker
        req = CommandReq.build(command, 24, data=data)
        assert req.command_alias is alias

        pkgs = CompData.request_to_updates(req)

        assert len(pkgs) == 1
        assert pkgs[0].field == "smoke"
        assert pkgs[0].offset == 0x69
        assert pkgs[0].length == 1
        assert pkgs[0].data_bytes == expected

    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
    @pytest.mark.parametrize(
        "command, address, speed",
        [
            (TMCC2EngineCommandEnumEx.TARGET_SPEED, 7, 51),
            (TMCC2EngineCommandEnumEx.TARGET_SPEED, 3180, 51),
            (TMCC1EngineCommandEnum.TARGET_SPEED, 7, 7),
        ],
    )
    def test_retired_target_command_has_no_db_updates(self, scope, command, address, speed):
        req = CommandReq.build(command, address, data=speed, scope=scope)
        assert CompData.request_to_updates(req) == []
        assert CompData.field_to_updates("target_speed", address, scope, speed, command.is_legacy) == []

    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
    @pytest.mark.parametrize("is_ramping", [False, True, None])
    @pytest.mark.parametrize(
        "command, address, speed, expected",
        [
            (TMCC2EngineCommandEnum.ABSOLUTE_SPEED, 7, 18, b"\x12"),
            (TMCC2EngineCommandEnum.ABSOLUTE_SPEED, 3180, 51, b"\x33"),
            (TMCC2EngineCommandEnum.ABSOLUTE_SPEED, 7, 199, b"\xc7"),
            (TMCC1EngineCommandEnum.ABSOLUTE_SPEED, 7, 7, b"\x2d"),
            (TMCC1EngineCommandEnum.ABSOLUTE_SPEED, 7, 31, b"\xc7"),
            (TMCC1EngineCommandEnum.ABSOLUTE_SPEED, 7, 0, b"\x00"),
        ],
    )
    def test_absolute_speed_always_encodes_both_db_speed_fields(
        self, monkeypatch, scope, is_ramping, command, address, speed, expected
    ):
        state = None if is_ramping is None else Mock(spec=EngineState, is_ramping=is_ramping, is_ramp_active=is_ramping)
        get_state = Mock(return_value=state)
        monkeypatch.setattr(ComponentStateStore, "get_state", get_state)

        expected_fields = [
            ("speed", 0x07, 1, expected),
            ("target_speed", 0x08, 1, expected),
        ]
        pkgs = CompData.field_to_updates("absolute_speed", address, scope, speed, command.is_legacy)
        assert [(pkg.field, pkg.offset, pkg.length, pkg.data_bytes) for pkg in pkgs] == expected_fields
        for pkg in pkgs:
            update = pkg.as_request(address, scope, 4)
            assert isinstance(update, (BaseReq, D4Req))
            assert update.scope == scope
            assert update.start == pkg.offset
            if address > 99:
                assert isinstance(update, D4Req)
                assert update.action == D4Action.UPDATE
                assert update.record_no == 4
                assert update._data_bytes == expected
            else:
                assert isinstance(update, BaseReq)
                assert update.pdi_command == PdiCommand.BASE_MEMORY
                assert update.tmcc_id == address
                assert update.data_bytes == expected
        get_state.assert_not_called()

    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
    @pytest.mark.parametrize(
        "is_ramping, worker_active, remote_claim",
        [(False, False, False), (True, False, False), (False, True, False), (False, False, True), (None, False, False)],
        ids=["inactive", "local-flag", "active-worker", "remote-claim", "missing-state"],
    )
    @pytest.mark.parametrize(
        "command, address, speed, expected",
        [
            (TMCC2EngineCommandEnum.ABSOLUTE_SPEED, 7, 18, b"\x12"),
            (TMCC2EngineCommandEnum.ABSOLUTE_SPEED, 3180, 51, b"\x33"),
            (TMCC2EngineCommandEnum.ABSOLUTE_SPEED, 7, 199, b"\xc7"),
            (TMCC1EngineCommandEnum.ABSOLUTE_SPEED, 7, 7, b"\x2d"),
            (TMCC1EngineCommandEnum.ABSOLUTE_SPEED, 7, 31, b"\xc7"),
            (TMCC1EngineCommandEnum.ABSOLUTE_SPEED, 7, 0, b"\x00"),
        ],
    )
    def test_absolute_speed_commands_preserve_target_during_ramp(
        self, monkeypatch, scope, is_ramping, worker_active, remote_claim, command, address, speed, expected
    ):
        active = bool(is_ramping or worker_active or remote_claim)
        state = None if is_ramping is None else Mock(spec=EngineState, is_ramping=is_ramping, is_ramp_active=active)
        get_state = Mock(return_value=state)
        monkeypatch.setattr(ComponentStateStore, "get_state", get_state)
        req = CommandReq.build(command, address, data=speed, scope=scope)
        expected_fields = [("speed", 0x07, 1, expected)]
        if not active:
            expected_fields.append(("target_speed", 0x08, 1, expected))
        if command == TMCC1EngineCommandEnum.ABSOLUTE_SPEED and speed == 0:
            assert req.command_alias == TMCC1EngineCommandEnum.EMERGENCY_STOP
            # Current behavior also filters the alias's target zero during a ramp.
            # This may leave a stale target after an operator's emergency stop.
            expected_fields.extend(expected_fields.copy())
            expected_fields.append(("rpm_labor", 0x0C, 1, b"\x00"))

        pkgs = CompData.request_to_updates(req)

        assert [(pkg.field, pkg.offset, pkg.length, pkg.data_bytes) for pkg in pkgs] == expected_fields
        get_state.assert_called_once_with(scope, address, create=False)
        for pkg in pkgs:
            update = pkg.as_request(address, scope, 4)
            assert isinstance(update, (BaseReq, D4Req))
            assert update.scope == scope
            assert update.start == pkg.offset
            if address > 99:
                assert isinstance(update, D4Req)
                assert update.action == D4Action.UPDATE
                assert update.record_no == 4
                assert update._data_bytes == expected
            else:
                assert isinstance(update, BaseReq)
                assert update.pdi_command == PdiCommand.BASE_MEMORY
                assert update.tmcc_id == address
                assert update.data_bytes == expected

    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("data_cls, scope", [(EngineData, CommandScope.ENGINE), (TrainData, CommandScope.TRAIN)])
    @pytest.mark.parametrize("current", [0x00, 0x01, 0xA4, 0xA5, 0xFE, 0xFF])
    @pytest.mark.parametrize(
        "command, address, reverse",
        [
            (TMCC1EngineCommandEnum.FORWARD_DIRECTION, 7, False),
            (TMCC1EngineCommandEnum.REVERSE_DIRECTION, 7, True),
            (TMCC2EngineCommandEnum.FORWARD_DIRECTION, 7, False),
            (TMCC2EngineCommandEnum.REVERSE_DIRECTION, 7, True),
            (TMCC2EngineCommandEnum.FORWARD_DIRECTION, 1234, False),
            (TMCC2EngineCommandEnum.REVERSE_DIRECTION, 1234, True),
        ],
    )
    def test_direction_updates_preserve_cached_bits_and_serialize(
        self, monkeypatch, data_cls, scope, current, command, address, reverse
    ):
        comp_data = data_cls(b"\xff" * PdiReq.scope_record_length(scope), tmcc_id=address)
        comp_data.soft_status = current
        before = comp_data.as_bytes()
        state = types.SimpleNamespace(comp_data=comp_data, synchronizer=RLock())
        get_state = Mock(return_value=state)
        monkeypatch.setattr(ComponentStateStore, "get_state", get_state)
        req = CommandReq.build(command, address, scope=scope)
        expected = bytes([(current & 0xFE) | int(reverse)])

        for pkgs in (
            CompData.request_to_updates(req),
            CompData.field_to_updates(command.name.lower(), address, scope, data=0x5A, legacy=command.is_legacy),
        ):
            assert [(pkg.field, pkg.offset, pkg.length, pkg.data_bytes) for pkg in pkgs] == [
                ("soft_status", 0x0B, 1, expected)
            ]
            update = pkgs[0].as_request(address, scope, record_no=654)
            assert isinstance(update, (BaseReq, D4Req))
            assert update.scope == scope
            assert update.start == 0x0B
            assert update.data_length == 1
            if address > 99:
                assert isinstance(update, D4Req)
                assert update.pdi_command == (
                    PdiCommand.D4_ENGINE if scope == CommandScope.ENGINE else PdiCommand.D4_TRAIN
                )
                assert update.action == D4Action.UPDATE
                assert update.record_no == 654
                assert update._data_bytes == expected
                decoded = D4Req(update.as_bytes)
                assert decoded.action == D4Action.UPDATE
                assert decoded.record_no == 654
                assert decoded._data_bytes == expected
            else:
                assert isinstance(update, BaseReq)
                assert update.pdi_command == PdiCommand.BASE_MEMORY
                assert update.tmcc_id == address
                assert update.flags == 0xC3
                assert update.data_bytes == expected
                decoded = BaseReq(update.as_bytes)
                assert decoded.tmcc_id == address
                assert decoded.flags == 0xC3
                assert decoded.data_bytes == expected
            assert decoded.scope == scope
            assert decoded.start == 0x0B
            assert decoded.data_length == 1
            assert state.comp_data is comp_data
            assert comp_data.soft_status == current
            assert comp_data.as_bytes() == before
        assert_read_only_state_lookups(get_state, scope, address)

    # The pytest log capture fixture requires this parameter name.
    # noinspection SpellCheckingInspection
    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
    @pytest.mark.parametrize("address", [7, 99, 1234])
    @pytest.mark.parametrize(
        "command", [TMCC2EngineCommandEnum.FORWARD_DIRECTION, TMCC2EngineCommandEnum.REVERSE_DIRECTION]
    )
    def test_direction_updates_do_not_create_missing_state(self, caplog, scope, address, command):
        store = CompData.state_store()
        assert store.get_state(scope, address, False) is None
        req = CommandReq.build(command, address, scope=scope)

        assert CompData.request_to_updates(req) == []
        assert CompData.field_to_updates(command.name, address, scope) == []

        assert store.get_state(scope, address, False) is None
        assert ("State not found" in caplog.text) is (address != 99)

    # The pytest log capture fixture requires this parameter name.
    # noinspection SpellCheckingInspection
    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
    @pytest.mark.parametrize("comp_data", [None, types.SimpleNamespace()])
    @pytest.mark.parametrize(
        "command", [TMCC2EngineCommandEnum.FORWARD_DIRECTION, TMCC2EngineCommandEnum.REVERSE_DIRECTION]
    )
    def test_direction_updates_skip_missing_component_data_or_field(
        self, monkeypatch, caplog, scope, comp_data, command
    ):
        state = types.SimpleNamespace(comp_data=comp_data, synchronizer=RLock())
        get_state = Mock(return_value=state)
        monkeypatch.setattr(ComponentStateStore, "get_state", get_state)
        req = CommandReq.build(command, 7, scope=scope)

        assert CompData.request_to_updates(req) == []
        assert CompData.field_to_updates(command.name, 7, scope) == []

        assert "soft_status" in caplog.text
        assert_read_only_state_lookups(get_state, scope, 7)

    # The pytest log capture fixture requires this parameter name.
    # noinspection SpellCheckingInspection
    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("data_cls, scope", [(EngineData, CommandScope.ENGINE), (TrainData, CommandScope.TRAIN)])
    @pytest.mark.parametrize("current", [None, -1, 256, 1.0, "1", True])
    @pytest.mark.parametrize(
        "command", [TMCC2EngineCommandEnum.FORWARD_DIRECTION, TMCC2EngineCommandEnum.REVERSE_DIRECTION]
    )
    def test_direction_updates_skip_unavailable_or_invalid_status(
        self, monkeypatch, caplog, data_cls, scope, current, command
    ):
        comp_data = data_cls(bytes(8), tmcc_id=7)
        assert getattr(comp_data, "soft_status") is None
        if current is not None:
            comp_data.soft_status = current
        state = types.SimpleNamespace(comp_data=comp_data, synchronizer=RLock())
        get_state = Mock(return_value=state)
        monkeypatch.setattr(ComponentStateStore, "get_state", get_state)
        req = CommandReq.build(command, 7, scope=scope)

        assert CompData.request_to_updates(req) == []
        assert CompData.field_to_updates(command.name, 7, scope) == []

        assert comp_data.soft_status == current
        assert "soft_status" in caplog.text
        assert_read_only_state_lookups(get_state, scope, 7)

    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
    def test_direction_reads_and_transforms_status_under_state_lock(self, monkeypatch, scope):
        synchronizer = RLock()
        reads = []

        # This property-only stub carries no instance state.
        # noinspection PyClassHasNoInit
        class GuardedData:
            @property
            def _soft_status(self):
                # CPython's ownership probe verifies that the current thread holds the lock.
                # noinspection PyUnresolvedReferences
                assert synchronizer._is_owned()
                reads.append("soft_status")
                return 0xA5

        # The test assigns the lock explicitly after constructing this minimal stub.
        # noinspection PyClassHasNoInit
        class GuardedState:
            synchronizer: object

            @property
            def comp_data(self):
                # CPython's ownership probe verifies that the current thread holds the lock.
                # noinspection PyUnresolvedReferences
                assert synchronizer._is_owned()
                reads.append("comp_data")
                return GuardedData()

        state = GuardedState()
        state.synchronizer = synchronizer
        monkeypatch.setattr(ComponentStateStore, "get_state", Mock(return_value=state))
        original_call = BitUpdate.__call__

        def checked_call(update, current):
            # CPython's ownership probe verifies that the current thread holds the lock.
            # noinspection PyUnresolvedReferences
            assert synchronizer._is_owned()
            reads.append("transform")
            return original_call(update, current)

        monkeypatch.setattr(BitUpdate, "__call__", checked_call)
        req = CommandReq.build(TMCC2EngineCommandEnum.FORWARD_DIRECTION, 7, scope=scope)
        for pkgs in (
            CompData.request_to_updates(req),
            CompData.field_to_updates("forward_direction", 7, scope),
        ):
            assert pkgs[0].data_bytes == b"\xa4"
        assert reads == ["comp_data", "soft_status", "transform"] * 2
        # The ownership probe also verifies that conversion releases the lock.
        # noinspection PyUnresolvedReferences
        assert not synchronizer._is_owned()

    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
    @pytest.mark.parametrize("command", [TMCC1EngineCommandEnum.RESET, TMCC2EngineCommandEnum.RESET])
    def test_reset_still_writes_zero_without_cached_state(self, monkeypatch, scope, command):
        get_state = Mock(return_value=None)
        monkeypatch.setattr(ComponentStateStore, "get_state", get_state)
        req = CommandReq.build(command, 7, scope=scope)

        for pkgs in (
            CompData.request_to_updates(req),
            CompData.field_to_updates("reset", 7, scope, legacy=command.is_legacy),
        ):
            assert [(pkg.field, pkg.offset, pkg.length, pkg.data_bytes) for pkg in pkgs] == [
                ("speed", 0x07, 1, b"\x00"),
                ("target_speed", 0x08, 1, b"\x00"),
                ("rpm_labor", 0x0C, 1, b"\x00"),
                ("soft_status", 0x0B, 1, b"\x00"),
            ]
        assert_read_only_state_lookups(get_state, scope, 7)

    @pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
    @pytest.mark.parametrize("is_ramping", [True, False, None])
    @pytest.mark.parametrize(
        "command",
        [
            TMCC1EngineCommandEnum.RESET,
            TMCC2EngineCommandEnum.RESET,
            TMCC1EngineCommandEnum.EMERGENCY_STOP,
            TMCC2EngineCommandEnum.EMERGENCY_STOP,
        ],
    )
    def test_safety_commands_zero_target_regardless_of_ramp_state(self, monkeypatch, scope, is_ramping, command):
        state = None if is_ramping is None else Mock(spec=EngineState, is_ramping=is_ramping, is_ramp_active=is_ramping)
        get_state = Mock(return_value=state)
        monkeypatch.setattr(ComponentStateStore, "get_state", get_state)
        req = CommandReq.build(command, 7, scope=scope)
        expected = [
            ("speed", 0x07, 1, b"\x00"),
            ("target_speed", 0x08, 1, b"\x00"),
            ("rpm_labor", 0x0C, 1, b"\x00"),
        ]
        if command.name == "RESET":
            expected.append(("soft_status", 0x0B, 1, b"\x00"))

        pkgs = CompData.request_to_updates(req)

        assert [(pkg.field, pkg.offset, pkg.length, pkg.data_bytes) for pkg in pkgs] == expected
        assert_read_only_state_lookups(get_state, scope, 7)

    @pytest.mark.usefixtures("isolated_state_store")
    @pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
    @pytest.mark.parametrize(
        "command, data, expected",
        [(TMCC2EngineCommandEnum.DIESEL_RPM, 5, b"\x15"), (TMCC2EngineCommandEnum.ENGINE_LABOR, 16, b"\x23")],
    )
    def test_rpm_labor_updates_preserve_the_other_cached_value(self, monkeypatch, scope, command, data, expected):
        state = types.SimpleNamespace(rpm=3, labor=14, synchronizer=RLock())
        get_state = Mock(return_value=state)
        monkeypatch.setattr(ComponentStateStore, "get_state", get_state)
        req = CommandReq.build(command, 7, data=data, scope=scope)

        for pkgs in (
            CompData.request_to_updates(req),
            CompData.field_to_updates(command.name, 7, scope, data=data),
        ):
            assert [(pkg.field, pkg.offset, pkg.length, pkg.data_bytes) for pkg in pkgs] == [
                ("rpm_labor", 0x0C, 1, expected)
            ]
        assert (state.rpm, state.labor) == (3, 14)
        assert_read_only_state_lookups(get_state, scope, 7)

    def test_ordinary_transform_still_receives_command_data(self, monkeypatch):
        get_state = Mock()
        monkeypatch.setattr(ComponentStateStore, "get_state", get_state)
        transform = Mock(return_value=0xAB)

        pkg = CompData._create_update_pkg("soft_status", True, CommandScope.ENGINE, 7, 0x12, transform)

        assert pkg is not None
        assert pkg.data_bytes == b"\xab"
        transform.assert_called_once_with(0x12)
        get_state.assert_not_called()

    def test_engine_data_direction_reads_bit_zero_of_the_soft_status(self):
        buf = b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE)
        eng = EngineData(buf, tmcc_id=1000)

        eng._soft_status = 0
        assert eng.is_forward is True
        assert eng.is_reverse is False

        eng._soft_status = 1
        assert eng.is_forward is False
        assert eng.is_reverse is True

    def test_engine_data_direction_is_unknown_without_a_soft_status(self):
        # a truncated record never reaches the soft status byte, so the direction is
        # unknown rather than forward - and asking for it must not raise
        eng = EngineData(bytes(8), tmcc_id=7)

        assert eng._soft_status is None
        assert eng.is_forward is None
        assert eng.is_reverse is None

    def test_engine_data_reads_bit_zero_of_a_soft_status_with_every_bit_set(self):
        # only bit zero carries the direction, so a soft status of 0xFF reads as reverse
        # rather than as unknown: 0xFF is the "not set" marker for other fields of this
        # record, but it is not treated as one here, as the base may legitimately send it
        eng = EngineData(b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE), tmcc_id=1000)

        assert eng._soft_status == 255
        assert eng.is_reverse is True
        assert eng.is_forward is False

    def test_engine_data_conversions_basic(self):
        buf = b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE)
        eng = EngineData(buf, tmcc_id=1000)

        # momentum conversion: external "tmcc" value <-> base value
        eng.momentum_tmcc = 6
        # base value should be roughly round(6 * 18.14) = 3 (capped 0..127)
        assert eng.momentum == 109
        # reading back should invert: round(109 * 0.05512) -> ~54 (capped 0..7)
        assert eng.momentum_tmcc == 6

        # train_brake conversion
        eng.train_brake_tmcc = 5
        # base ~ round(5 * 2.143)=11
        assert eng.train_brake == 11
        # invert
        assert eng.train_brake_tmcc == 5

        # rpm/labor combined conversion
        eng.rpm_tmcc = 5
        eng.labor_tmcc = 14
        # verify combined field was encoded
        assert isinstance(eng._rpm_labor, int)
        # accessing rpm/labor again returns masked/decoded
        assert eng.rpm_tmcc == 5
        assert eng.labor_tmcc == 14

    def test_a_field_whose_last_byte_is_missing_is_not_decoded(self):
        # a record can arrive shorter than the layout it is read with, and a field is
        # only decoded when the buffer holds every one of its bytes: the length check
        # used to admit one byte fewer than the field owns, so a two byte Bluetooth id
        # was decoded from a single byte and a road number from three characters
        assert EngineData(bytes(range(1, 6)), tmcc_id=7)._bt_id is None  # 0x04 - 0x05
        assert EngineData(bytes(range(1, 7)), tmcc_id=7)._bt_id == 0x0605

        assert EngineData(bytes(range(1, 67)), tmcc_id=7)._road_number is None  # 0x3F - 0x42
        assert EngineData(bytes(range(1, 68)), tmcc_id=7)._road_number == "@ABC"

    def test_repr_formats_by_scope(self):
        # Engine/Train use 4 digits, others 2, include payload, name, and number
        ebuf = b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE)
        eng = EngineData(ebuf, tmcc_id=7)
        eng.road_name = "abc railroad"
        eng.road_number = "123"
        s_eng = repr(eng)
        assert "Engine 0007:" in s_eng
        assert "#123" in s_eng
        # Title-cased road name
        assert "ABC Railroad" in s_eng

        sbuf = b"\xff" * PdiReq.scope_record_length(CommandScope.SWITCH)
        sw = SwitchData(sbuf, tmcc_id=7)
        sw.road_name = "yard"
        sw.road_number = "5"
        s_sw = repr(sw)
        assert "Switch  7:" in s_sw
        assert "Yard" in s_sw
        assert "#5" in s_sw

    def test_as_bytes_round_length_and_padding(self):
        # For each scope, ensure as_bytes returns a buffer sized to scope_record_length
        for scope, cls in [
            (CommandScope.ENGINE, EngineData),
            (CommandScope.TRAIN, TrainData),
            (CommandScope.ACC, AccessoryData),
            (CommandScope.SWITCH, SwitchData),
            (CommandScope.ROUTE, RouteData),
        ]:
            data_len = PdiReq.scope_record_length(scope)
            b = b"\xff" * data_len
            # tmcc_id: >99 for engine/train to keep 4-digit fields present, <=99 for others
            tmcc_id = 1234 if scope in {CommandScope.ENGINE, CommandScope.TRAIN} else 12
            obj = cls(b, tmcc_id=tmcc_id)  # type: ignore[call-arg]
            out = obj.as_bytes()
            assert isinstance(out, bytes)
            assert len(out) == data_len

    def test_route_payload_renders_components(self):
        # Build a RouteData and inject simple components with the required attributes
        buf = b"\xff" * PdiReq.scope_record_length(CommandScope.ROUTE)
        route = RouteData(buf, tmcc_id=42)

        class _FakeSwitch:
            is_route = False
            is_switch = True

            def __init__(self, tid: int, thru: bool):
                self.tmcc_id = tid
                self.is_thru = thru

        class _FakeRoute:
            is_route = True
            is_switch = False

            def __init__(self, tid: int):
                self.tmcc_id = tid

        # Set via CompData __setattr__ (non-underscore attribute supported)
        route.components = [
            _FakeRoute(3),
            _FakeSwitch(7, True),
            _FakeSwitch(9, False),
            _FakeRoute(11),
        ]
        payload = route.payload()
        # Expected fragments appear
        assert "Routes:" in payload and " 3" in payload and "11" in payload
        assert "Switches:" in payload and " 7 [thru]" in payload and " 9 [out]" in payload

    def test_comp_data_mixin_initialize_sets_types_and_flag(self):
        class Holder(CompDataMixin):
            def __init__(self):
                super().__init__()

        for scope, expected_cls in [
            (CommandScope.ENGINE, EngineData),
            (CommandScope.TRAIN, TrainData),
            (CommandScope.ACC, AccessoryData),
            (CommandScope.SWITCH, SwitchData),
            (CommandScope.ROUTE, RouteData),
        ]:
            h = Holder()
            h.initialize(scope, tmcc_id=55 if scope != CommandScope.ENGINE else 1234)
            assert h.is_comp_data_record is True
            assert isinstance(h.comp_data, expected_cls)

    @pytest.mark.parametrize(
        ("scope", "tmcc_id"),
        [
            (CommandScope.ENGINE, 1234),
            (CommandScope.TRAIN, 1234),
            (CommandScope.ACC, 55),
            (CommandScope.SWITCH, 55),
            (CommandScope.ROUTE, 55),
        ],
    )
    def test_comp_data_mixin_initialized_records_serialize(self, scope, tmcc_id):
        class Holder(CompDataMixin):
            def __init__(self):
                super().__init__()

        h = Holder()
        h.initialize(scope, tmcc_id=tmcc_id)

        comp_data = h.comp_data
        assert isinstance(comp_data, CompData)
        out = comp_data.as_bytes()

        assert len(out) == PdiReq.scope_record_length(scope)

    def test_comp_data_mixin_initialized_route_and_train_have_empty_component_blocks(self):
        class Holder(CompDataMixin):
            def __init__(self):
                super().__init__()

        route = Holder()
        route.initialize(CommandScope.ROUTE, tmcc_id=55)
        route_record = route.comp_data
        assert isinstance(route_record, RouteData)
        route_data = route_record.as_bytes()
        assert route_record.components is None
        assert route_record.payload() == ""
        assert route_data[0x60:0x80] == b"\xff" * 32

        train = Holder()
        train.initialize(CommandScope.TRAIN, tmcc_id=55)
        train_record_data = train.comp_data
        assert isinstance(train_record_data, TrainData)
        train_data = train_record_data.as_bytes()
        assert train_record_data.consist_comps is None
        assert train_data[0x70:0x90] == b"\xff" * 32

    @pytest.mark.parametrize(
        ("scope", "tmcc_id", "expected_defaults"),
        [
            (
                CommandScope.ENGINE,
                1234,
                {
                    "_record_type": 4,
                    "_bt_id": 0,
                    "_unk_6": 0,
                    "_speed": 0,
                    "_target_speed": 0,
                    "_train_brake": 0,
                    "_control_id": 0,
                    "_soft_status": 0,
                    "_rpm_labor": 0,
                    "_labor_level": 0,
                    "_unk_12": 0,
                    "_unk_13": 0,
                    "_momentum": 0,
                    "_road_name_len": 0,
                    "_road_number_len": 0,
                },
            ),
            (
                CommandScope.TRAIN,
                1234,
                {
                    "_record_type": 3,
                    "_bt_id": 0,
                    "_unk_6": 0,
                    "_speed": 0,
                    "_target_speed": 0,
                    "_train_brake": 0,
                    "_control_id": 0,
                    "_soft_status": 0,
                    "_rpm_labor": 0,
                    "_labor_level": 0,
                    "_unk_12": 0,
                    "_unk_13": 0,
                    "_momentum": 0,
                    "_road_name_len": 0,
                    "_road_number_len": 0,
                },
            ),
            (
                CommandScope.ACC,
                55,
                {
                    "_record_type": 1,
                    "_road_name_len": 0,
                    "_road_number_len": 0,
                },
            ),
            (
                CommandScope.SWITCH,
                55,
                {
                    "_record_type": 0,
                    "_road_name_len": 0,
                    "_road_number_len": 0,
                },
            ),
            (
                CommandScope.ROUTE,
                55,
                {
                    "_record_type": 2,
                    "_road_name_len": 0,
                    "_road_number_len": 0,
                },
            ),
        ],
    )
    def test_comp_data_mixin_initialize_sets_handler_defaults(self, scope, tmcc_id, expected_defaults):
        class Holder(CompDataMixin):
            def __init__(self):
                super().__init__()

        h = Holder()
        h.initialize(scope, tmcc_id=tmcc_id)

        for field, expected_value in expected_defaults.items():
            assert getattr(h.comp_data, field) == expected_value

    @pytest.mark.parametrize(
        ("data_cls", "expected_scope", "expected_start"),
        [
            (EngineData, CommandScope.ENGINE, 0x1E),
            (TrainData, CommandScope.TRAIN, 0x1E),
            (AccessoryData, CommandScope.ACC, 0x1E),
            (SwitchData, CommandScope.SWITCH, 0x04),
            (RouteData, CommandScope.ROUTE, 0x04),
        ],
    )
    def test_clear_road_name_number_req_builds_base_memory_update(
        self,
        data_cls,
        expected_scope,
        expected_start,
    ):
        req = data_cls.clear_road_name_number_req(55)

        assert isinstance(req, BaseReq)
        assert req.pdi_command == PdiCommand.BASE_MEMORY
        assert req.tmcc_id == 55
        assert req.scope == expected_scope
        assert req.flags == 0xC3
        assert req.start == expected_start
        assert req.data_length == len(CLEAR_ROAD_NAME_NUMBER_DATA)
        assert req.data_bytes == CLEAR_ROAD_NAME_NUMBER_DATA

    @pytest.mark.parametrize(
        ("data_cls", "expected_scope", "expected_pdi_command"),
        [
            (EngineData, CommandScope.ENGINE, PdiCommand.D4_ENGINE),
            (TrainData, CommandScope.TRAIN, PdiCommand.D4_TRAIN),
        ],
    )
    def test_clear_road_name_number_req_builds_d4_update_for_four_digit_entries(
        self,
        monkeypatch,
        data_cls,
        expected_scope,
        expected_pdi_command,
    ):
        calls = []

        def get_state(scope, tmcc_id, create):
            calls.append((scope, tmcc_id, create))
            return types.SimpleNamespace(record_no=321)

        monkeypatch.setattr(ComponentStateStore, "get_state", staticmethod(get_state))

        req = data_cls.clear_road_name_number_req(1234)

        assert calls == [(expected_scope, 1234, False)]
        assert isinstance(req, D4Req)
        assert req.pdi_command == expected_pdi_command
        assert req.action == D4Action.UPDATE
        assert req.record_no == 321
        assert req.scope == expected_scope
        assert req.start == 0x1E
        assert req.data_length == len(CLEAR_ROAD_NAME_NUMBER_DATA)
        assert req._data_bytes == CLEAR_ROAD_NAME_NUMBER_DATA  # pylint: disable=protected-access

    def test_clear_road_name_number_req_rejects_unmapped_class(self):
        with pytest.raises(AttributeError, match="Invalid CompData"):
            CompData.clear_road_name_number_req(55)

    @pytest.mark.parametrize(
        ("data_cls", "scope"),
        [
            (EngineData, CommandScope.ENGINE),
            (TrainData, CommandScope.TRAIN),
        ],
    )
    def test_clear_record_reqs_include_full_record_clear_for_engine_train(self, data_cls, scope):
        state = types.SimpleNamespace(scope=scope, address=55)

        # This double supplies only the state fields needed to build clear requests.
        # noinspection PyTypeChecker
        reqs = data_cls.clear_record_reqs(state)

        assert len(reqs) == 3
        assert reqs[-1] is state
        clear_req = reqs[1]
        assert isinstance(clear_req, BaseReq)
        assert clear_req.tmcc_id == 55
        assert clear_req.scope == scope
        assert clear_req.start == FIRST_DATUM_ADDR
        assert clear_req.data_length == PdiReq.scope_record_length(scope) - FIRST_DATUM_ADDR

    @pytest.mark.parametrize(
        ("data_cls", "scope"),
        [
            (EngineData, CommandScope.ENGINE),
            (TrainData, CommandScope.TRAIN),
            (AccessoryData, CommandScope.ACC),
            (SwitchData, CommandScope.SWITCH),
            (RouteData, CommandScope.ROUTE),
        ],
    )
    def test_clear_record_reqs_full_clear_payload_matches_scope_record_size(self, data_cls, scope):
        state = types.SimpleNamespace(scope=scope, address=42)

        # This double supplies only the state fields needed to build clear requests.
        # noinspection PyTypeChecker
        clear_req = data_cls.clear_record_reqs(state)[1]

        assert isinstance(clear_req, BaseReq)
        data_bytes = clear_req.data_bytes
        data_length = clear_req.data_length
        start = clear_req.start
        assert data_bytes is not None
        assert data_length is not None
        assert start is not None
        assert data_length == len(data_bytes)
        assert start + data_length == PdiReq.scope_record_length(scope)

    def test_clear_record_reqs_route_uses_state_address_without_raising(self):
        state = types.SimpleNamespace(scope=CommandScope.ROUTE, address=42)

        # This double supplies only the state fields needed to build clear requests.
        # noinspection PyTypeChecker
        reqs = RouteData.clear_record_reqs(state)

        assert reqs[-1] is state
        req = reqs[0]
        assert isinstance(req, BaseReq)
        assert req.tmcc_id == 42
        assert req.scope == CommandScope.ROUTE
        assert req.start == 0x04

    @pytest.mark.parametrize(
        ("data_cls", "scope", "expected_start"),
        [
            (EngineData, CommandScope.ENGINE, 0x3E),
            (TrainData, CommandScope.TRAIN, 0x3E),
            (AccessoryData, CommandScope.ACC, 0x3E),
            (SwitchData, CommandScope.SWITCH, 0x24),
            (RouteData, CommandScope.ROUTE, 0x24),
        ],
    )
    def test_set_road_number_req_builds_base_memory_update(self, data_cls, scope, expected_start):
        data = b"\xff" * PdiReq.scope_record_length(scope)
        comp_data = data_cls(data, tmcc_id=55)

        req = comp_data.set_road_number_req(7)

        assert isinstance(req, BaseReq)
        assert req.pdi_command == PdiCommand.BASE_MEMORY
        assert req.tmcc_id == 55
        assert req.scope == scope
        assert req.flags == 0xC3
        assert req.start == expected_start
        assert req.data_length == 5
        assert req.data_bytes == road_number_update_data("0007")
        assert comp_data.road_number == "0007"
        assert comp_data.road_number_len == 4

    @pytest.mark.parametrize(
        ("data_cls", "scope", "expected_pdi_command"),
        [
            (EngineData, CommandScope.ENGINE, PdiCommand.D4_ENGINE),
            (TrainData, CommandScope.TRAIN, PdiCommand.D4_TRAIN),
        ],
    )
    def test_set_road_number_req_builds_d4_update_for_four_digit_entries(
        self,
        monkeypatch,
        data_cls,
        scope,
        expected_pdi_command,
    ):
        calls = []

        def get_state(state_scope, tmcc_id, create):
            calls.append((state_scope, tmcc_id, create))
            return types.SimpleNamespace(record_no=654)

        monkeypatch.setattr(ComponentStateStore, "get_state", staticmethod(get_state))
        comp_data = data_cls(b"\xff" * PdiReq.scope_record_length(scope), tmcc_id=1234)

        req = comp_data.set_road_number_req(7)

        assert calls == [(scope, 1234, False)]
        assert isinstance(req, D4Req)
        assert req.pdi_command == expected_pdi_command
        assert req.action == D4Action.UPDATE
        assert req.record_no == 654
        assert req.scope == scope
        assert req.start == 0x3E
        assert req.data_length == 5
        assert req._data_bytes == road_number_update_data("0007")  # pylint: disable=protected-access
        assert comp_data.road_number == "0007"
        assert comp_data.road_number_len == 4

    def test_set_road_number_req_with_none_clears_road_number(self):
        comp_data = EngineData(b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE), tmcc_id=55)

        req = comp_data.set_road_number_req(None)

        assert isinstance(req, BaseReq)
        assert req.data_bytes == road_number_update_data(None)
        assert comp_data.road_number == ""
        assert comp_data.road_number_len == 0

    def test_set_road_number_req_rejects_out_of_range_value(self):
        comp_data = EngineData(b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE), tmcc_id=55)

        with pytest.raises(ValueError, match="Road Number must be less than or equal to 9999"):
            comp_data.set_road_number_req(10000)

    def test_comp_data_encode_rpm_labor_and_pkg(self):
        # Encode rpm/labor -> combined byte and into UpdatePkg
        val = CompData.encode_rpm_labor(rpm=5, labor=14)
        assert isinstance(val, int)
        pkg = CompData.rpm_labor_to_pkg(rpm=5, labor=14)
        assert isinstance(pkg, UpdatePkg)
        # data_bytes should be 1 byte representing encoded value
        assert len(pkg.data_bytes) == 1
        assert pkg.length == 1

    def test_missing_attribute_raises_attribute_error(self):
        buf = b"\xff" * PdiReq.scope_record_length(CommandScope.ENGINE)
        eng = EngineData(buf, tmcc_id=1000)
        with pytest.raises(AttributeError):
            _ = eng.this_attribute_does_not_exist  # noqa: B018
