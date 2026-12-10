#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import logging
from abc import ABC, ABCMeta, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Callable, Generic, TYPE_CHECKING, TypeVar, cast

from ..pdi.constants import D4Action, PdiCommand
from ..pdi.pdi_req import PdiReq
from ..protocol.command_req import CommandReq
from ..protocol.constants import CommandScope, LEGACY_CONTROL_TYPE
from ..protocol.multibyte.multibyte_constants import TMCC2EffectsControl
from ..protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from ..utils.text_utils import title
from .components import ConsistComponent, RouteComponent
from ..utils.validations import Validations

log = logging.getLogger(__name__)

BASE_TO_TMCC2_SMOKE_MAP = {
    0: TMCC2EffectsControl.SMOKE_OFF,
    1: TMCC2EffectsControl.SMOKE_LOW,
    2: TMCC2EffectsControl.SMOKE_MEDIUM,
    3: TMCC2EffectsControl.SMOKE_HIGH,
}

TMCC2_TO_BASE_SMOKE_MAP = {v: k for k, v in BASE_TO_TMCC2_SMOKE_MAP.items()}

BASE_TO_TMCC1_SMOKE_MAP = {
    0: TMCC1EngineCommandEnum.SMOKE_OFF,
    1: TMCC1EngineCommandEnum.SMOKE_ON,
    2: TMCC1EngineCommandEnum.SMOKE_ON,
    3: TMCC1EngineCommandEnum.SMOKE_ON,
}

TMCC1_TO_BASE_SMOKE_MAP = {
    TMCC1EngineCommandEnum.SMOKE_OFF: 0,
    TMCC1EngineCommandEnum.SMOKE_ON: 1,  # Peg the mapping we want
}

# A smoke command can arrive in either syntax, whatever syntax the engine's record
# claims to speak; as the two maps have no key in common, the Base 3 value is resolved
# from both. Only the reverse direction is flavor-specific, as the level is rendered
# in the syntax the engine speaks.
TMCC_TO_BASE_SMOKE_MAP = TMCC1_TO_BASE_SMOKE_MAP | TMCC2_TO_BASE_SMOKE_MAP

FIRST_DATUM_ADDR = 0x03

if TYPE_CHECKING:  # pragma: no cover
    from .component_state import ComponentState
    from .component_state_store import ComponentStateStore


def decode_tmcc_speed(speed: int, is_legacy: bool) -> int | None:
    if speed is not None and speed != 255 and not is_legacy:
        speed = min(max(int(round(speed * 31 / 199)), 0), 31)
    return speed


def encode_tmcc_speed(speed: int | None, is_legacy: bool) -> int:
    if speed is None or speed >= 255:
        speed = 255
    elif not is_legacy:
        speed = min(max(int(round(speed * 199 / 31)), 0), 199)
    return max(min(speed, 255), 0)


def default_from_func(t: bytes) -> int:
    return int.from_bytes(t, byteorder="little")


def default_to_func(t: int) -> bytes:
    return t.to_bytes(1, byteorder="little")


@dataclass(frozen=True)
class BitUpdate:
    """Set or clear one bit in a stored byte, preserving all other bits."""

    bit: int
    enabled: bool

    def __post_init__(self) -> None:
        if not isinstance(self.bit, int) or isinstance(self.bit, bool) or not 0 <= self.bit <= 7:
            raise ValueError("Bit position must be an integer from 0 to 7.")

    def __call__(self, current: int) -> int:
        if not isinstance(current, int) or isinstance(current, bool) or not 0 <= current <= 255:
            raise ValueError("Current byte must be an integer from 0 to 255.")
        mask = 1 << self.bit
        return current | mask if self.enabled else current & ~mask


C = TypeVar("C", bound="CompData")
R = TypeVar("R", bound=CommandReq)


class CompDataHandler:
    """
    Helper class to read and write configuration data from and to bytes.
    Lionel component state is read from the Base 3 using the BASE_MEMORY,
    D4_ENGINE, and D4_TRAIN pdi commands. State is returned as a byte string.
    The CompDataHandler class defines the byte address where specific state
    is stored and allows lambda functions to convert the raw byte string to
    Python types as well as to write Python types to the byte string.
    """

    def __init__(
        self,
        field: str,
        length: int = 1,
        from_bytes: Callable = default_from_func,
        to_bytes: Callable = default_to_func,
        *,
        d4_only: bool = False,
        default: Any = 0xFF,
    ) -> None:
        self.field: str = field
        self.length: int = length
        self.from_bytes: Callable = from_bytes
        self.to_bytes: Callable = to_bytes
        self._d4_only: bool = d4_only
        self._default: Any = default

    @property
    def is_d4_only(self) -> bool:
        return self._d4_only

    @property
    def default(self) -> Any:
        return self._default

    def __repr__(self) -> str:
        return f"<{self.field}: Length: {self.length}>"


class UpdatePkg:
    def __init__(self, field: str, offset: int, length: int, data_bytes: bytes) -> None:
        self.field: str = field
        self.offset: int = offset
        self.length: int = length
        self.data_bytes: bytes = data_bytes

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, UpdatePkg) or self.__class__ != other.__class__:
            return False
        return self.field == other.field and self.offset == other.offset and self.length == other.length

    def __hash__(self):
        return hash((self.field, self.offset, self.length))

    def __repr__(self) -> str:
        return f"{self.field}: Address: {hex(self.offset)} Length: {self.length} data: {self.data_bytes.hex()}"

    # noinspection unresolved-references
    def as_request(
        self,
        tmcc_id: int,
        scope: CommandScope = CommandScope.ENGINE,
        record_no: int | None = None,
    ) -> PdiReq:
        from ..pdi.base_req import BaseReq
        from ..pdi.d4_req import D4Req

        if 1 <= tmcc_id <= 99:
            return BaseReq(
                tmcc_id,
                pdi_command=PdiCommand.BASE_MEMORY,
                flags=0xC3,
                scope=scope,
                start=self.offset,
                data_length=self.length,
                data_bytes=self.data_bytes,
            )
        elif 100 <= tmcc_id <= 9999:
            if record_no is None:
                from ..db.component_state_store import ComponentStateStore

                state = ComponentStateStore.get_state(scope, tmcc_id, False)
                record_no = state.record_no if state and state.record_no is not None else 0xFFFF
            assert record_no != 0xFFFF
            pdi_cmd = PdiCommand.D4_ENGINE if scope == CommandScope.ENGINE else PdiCommand.D4_TRAIN
            return D4Req(
                record_no,
                pdi_cmd,
                D4Action.UPDATE,
                start=self.offset,
                data_length=self.length,
                data_bytes=self.data_bytes,
            )
        else:
            return None


class CompDataMixin(Generic[C]):
    """
    Provides a mixin class for managing component-related data and
    recording state in generic types.

    This mixin class is designed to extend the functionality of a
    base class by adding attributes for component-related data
    and a recording state flag. The generic type `C` is used to
    allow flexibility in the type of component data stored.
    The mixin includes properties to access the component data
    and determine whether the recording state is set.

    Attributes:
        _comp_data: A generic component-related data attribute
            of type `C`. Defaults to None.
        _comp_data_record: A flag indicating whether component
            data recording is active. Defaults to False.
    """

    def __init__(self):
        super().__init__()
        self._comp_data: C | None = None
        self._comp_data_record: bool = False
        self._empty: bool = True

    @property
    def comp_data(self) -> C | None:
        return self._comp_data

    @property
    def is_comp_data_record(self) -> bool:
        return self._comp_data is not None and self._comp_data_record is True

    @property
    def is_comp_data_empty(self) -> bool:
        return self._comp_data is None or self._empty is True

    def initialize(self, scope: CommandScope, tmcc_id: int) -> None:
        # data_len = PdiReq.scope_record_length(scope)
        if scope == CommandScope.SWITCH:
            self._comp_data = SwitchData(None, tmcc_id)
        elif scope == CommandScope.ENGINE:
            self._comp_data = EngineData(None, tmcc_id)
        elif scope == CommandScope.TRAIN:
            self._comp_data = TrainData(None, tmcc_id)
        elif scope == CommandScope.ROUTE:
            self._comp_data = RouteData(None, tmcc_id)
        elif scope == CommandScope.ACC:
            self._comp_data = AccessoryData(None, tmcc_id)
        else:
            raise NotImplementedError(f"Unknown scope {scope.name}")
        self._empty = True
        self._comp_data_record = True

    def clear_record(self, state: "ComponentState", background: bool = True):
        from ..pdi.base_req import BaseReq

        if self._comp_data:
            reqs = []
            if not (state.scope in {CommandScope.ENGINE, CommandScope.TRAIN} and state.is_d4):
                req = self._comp_data.on_clear_req()
                if req:
                    reqs.append(req)
            reqs.extend(self._comp_data.clear_record_reqs(state))
            if reqs:
                BaseReq.process_sync_reqs(reqs, do_async=background)


#
# Base 3 memory locations where device state is stored. When commands are issued that change
# device characteristics, like engine speed or momentum, these changes must be explicitly
# written to the Base 3 so it can update other attached controllers and software.
#
BASE_MEMORY_ENGINE_READ_MAP = {
    0x00: CompDataHandler("_prev_link"),
    0x01: CompDataHandler("_next_link"),
    0x02: CompDataHandler("_record_type", default=4),
    0x03: CompDataHandler("_lc_flags"),
    0x04: CompDataHandler(
        "_bt_id",
        2,
        lambda t: int.from_bytes(t[0:2], byteorder="little"),
        lambda t: t.to_bytes(2, byteorder="little"),
        default=0,
    ),
    0x06: CompDataHandler("_unk_6", default=0),
    0x07: CompDataHandler("_speed", default=0),
    0x08: CompDataHandler("_target_speed", default=0),
    0x09: CompDataHandler("_train_brake", default=0),
    0x0A: CompDataHandler("_control_id", default=0),
    0x0B: CompDataHandler("_soft_status", default=0),
    0x0C: CompDataHandler("_rpm_labor", default=0),  # Sound on/off on passenger and freight cars
    0x0D: CompDataHandler("_fuel_level"),
    0x0E: CompDataHandler("_water_level"),
    0x0F: CompDataHandler("_labor_level", default=0),
    0x11: CompDataHandler("_unk_11"),
    0x12: CompDataHandler("_unk_12", default=0),
    0x13: CompDataHandler("_unk_13", default=0),
    0x17: CompDataHandler("_momentum_setting", default=0x63),
    0x18: CompDataHandler("_momentum", default=0),
    0x1C: CompDataHandler("_train_tmcc_id"),
    0x1D: CompDataHandler("_train_unit"),
    0x1E: CompDataHandler("_road_name_len", default=0),
    0x1F: CompDataHandler(
        "_road_name",
        31,
        lambda t: PdiReq.decode_text(t),
        lambda t: PdiReq.encode_text(t, 31),
        default=None,
    ),
    0x3E: CompDataHandler("_road_number_len", default=0),
    0x3F: CompDataHandler(
        "_road_number",
        4,
        lambda t: PdiReq.decode_text(t),
        lambda t: PdiReq.encode_text(t, 4),
        default=None,
    ),
    0x43: CompDataHandler("_engine_type"),
    0x44: CompDataHandler("_control_type"),
    0x45: CompDataHandler("_sound_type"),
    0x46: CompDataHandler("_engine_class"),
    0x4A: CompDataHandler("_min_os"),
    0x59: CompDataHandler("_tsdb_left"),
    0x5B: CompDataHandler("_tsdb_right"),
    0x5C: CompDataHandler("_unk_5c"),
    0x5D: CompDataHandler("_unk_5d"),
    0x5E: CompDataHandler("_unk_5e"),
    0x5F: CompDataHandler("_unk_5f"),
    0x68: CompDataHandler("_unk_68"),
    0x69: CompDataHandler("_smoke"),
    0x6A: CompDataHandler("_speed_limit"),
    0x6B: CompDataHandler("_max_speed"),
    0x6C: CompDataHandler("_unk_6c"),
    0x6D: CompDataHandler("_lighting"),
}
# build an inverse map from the token name to the address
FIELD_TO_ADDR_ENGINE_MAP = {v.field[1:]: k for k, v in BASE_MEMORY_ENGINE_READ_MAP.items()}

BASE_MEMORY_D4_ENGINE_READ_MAP = BASE_MEMORY_ENGINE_READ_MAP.copy()
BASE_MEMORY_D4_ENGINE_READ_MAP.update(
    {
        0xB4: CompDataHandler(
            "_train_record_no",
            2,
            lambda t: int.from_bytes(t, byteorder="little"),
            lambda t: t.to_bytes(2, byteorder="little"),
            d4_only=True,
            default=0xFFFF,
        ),
        # D4 train unit follows the two-byte train record reference; 0xB7 remains unknown.
        0xB6: CompDataHandler("_train_unit_4d", d4_only=True),
        0xB7: CompDataHandler("_unk_b7", d4_only=True),
        0xB8: CompDataHandler(
            "_tmcc_id",
            4,
            lambda t: int(PdiReq.decode_int(t)),
            lambda t: PdiReq.encode_text(str(t).zfill(4), 4),
            d4_only=True,
        ),
        0xBC: CompDataHandler(
            "_timestamp",
            4,
            lambda t: int.from_bytes(t[0:4], byteorder="little"),
            lambda t: t.to_bytes(4, byteorder="little"),
            d4_only=True,
        ),
    }
)
FIELD_TO_ADDR_D4_ENGINE_MAP = {v.field[1:]: k for k, v in BASE_MEMORY_D4_ENGINE_READ_MAP.items()}

BASE_MEMORY_TRAIN_READ_MAP = BASE_MEMORY_ENGINE_READ_MAP.copy()
BASE_MEMORY_TRAIN_READ_MAP.update(
    {
        0x02: CompDataHandler("_record_type", default=3),
        0x6F: CompDataHandler("_consist_flags"),
        0x70: CompDataHandler(
            "_consist_comps",
            32,
            lambda t: ConsistComponent.from_bytes(t),
            lambda t: ConsistComponent.to_bytes(t),
            default=None,
        ),
    }
)
FIELD_TO_ADDR_TRAIN_MAP = {v.field[1:]: k for k, v in BASE_MEMORY_TRAIN_READ_MAP.items()}

BASE_MEMORY_D4_TRAIN_READ_MAP = BASE_MEMORY_ENGINE_READ_MAP.copy()
BASE_MEMORY_D4_TRAIN_READ_MAP.update(
    {
        0x02: CompDataHandler("_record_type", default=3),
        0x6D: CompDataHandler("_consist_flags"),
        0x6E: CompDataHandler(
            "_consist_comps",
            64,
            lambda t: ConsistComponent.from_d4_bytes(t),
            lambda t: ConsistComponent.to_d4_bytes(t),
            default=None,
        ),
        0xB6: CompDataHandler("_pseudo_train_id"),
        0xB8: BASE_MEMORY_D4_ENGINE_READ_MAP[0xB8],
        0xBC: BASE_MEMORY_D4_ENGINE_READ_MAP[0xBC],
    }
)
FIELD_TO_ADDR_D4_TRAIN_MAP = {v.field[1:]: k for k, v in BASE_MEMORY_D4_TRAIN_READ_MAP.items()}

BASE_MEMORY_ACC_READ_MAP = {
    0x00: CompDataHandler("_prev_link"),
    0x01: CompDataHandler("_next_link"),
    0x02: CompDataHandler("_record_type", default=1),
    0x1E: CompDataHandler("_road_name_len", default=0),
    0x1F: CompDataHandler(
        "_road_name",
        31,
        lambda t: PdiReq.decode_text(t),
        lambda t: PdiReq.encode_text(t, 31),
        default=None,
    ),
    0x3E: CompDataHandler("_road_number_len", default=0),
    0x3F: CompDataHandler(
        "_road_number",
        4,
        lambda t: PdiReq.decode_text(t),
        lambda t: PdiReq.encode_text(t, 4),
        default=None,
    ),
}
FIELD_TO_ADDR_ACC_MAP = {v.field[1:]: k for k, v in BASE_MEMORY_ACC_READ_MAP.items()}

BASE_MEMORY_SWITCH_READ_MAP = {
    0x00: CompDataHandler("_prev_link"),
    0x01: CompDataHandler("_next_link"),
    0x02: CompDataHandler("_record_type", default=0),
    0x04: CompDataHandler("_road_name_len", default=0),
    0x05: CompDataHandler(
        "_road_name",
        31,
        lambda t: PdiReq.decode_text(t),
        lambda t: PdiReq.encode_text(t, 31),
        default=None,
    ),
    0x24: CompDataHandler("_road_number_len", default=0),
    0x25: CompDataHandler(
        "_road_number",
        4,
        lambda t: PdiReq.decode_text(t),
        lambda t: PdiReq.encode_text(t, 4),
        default=None,
    ),
}
FIELD_TO_ADDR_SWITCH_MAP = {v.field[1:]: k for k, v in BASE_MEMORY_SWITCH_READ_MAP.items()}

BASE_MEMORY_ROUTE_READ_MAP = BASE_MEMORY_SWITCH_READ_MAP.copy()
BASE_MEMORY_ROUTE_READ_MAP.update(
    {
        0x02: CompDataHandler("_record_type", default=2),
        0x60: CompDataHandler(
            "_components",
            32,
            lambda t: RouteComponent.from_bytes(t),
            lambda t: RouteComponent.to_bytes(t),
            default=None,
        ),
    }
)
FIELD_TO_ADDR_ROUTE_MAP = {v.field[1:]: k for k, v in BASE_MEMORY_ROUTE_READ_MAP.items()}

SCOPE_TO_COMP_MAP = {
    CommandScope.ENGINE: BASE_MEMORY_ENGINE_READ_MAP,
    CommandScope.TRAIN: BASE_MEMORY_TRAIN_READ_MAP,
    (CommandScope.ENGINE, "D4"): BASE_MEMORY_D4_ENGINE_READ_MAP,
    (CommandScope.TRAIN, "D4"): BASE_MEMORY_D4_TRAIN_READ_MAP,
    CommandScope.ACC: BASE_MEMORY_ACC_READ_MAP,
    CommandScope.SWITCH: BASE_MEMORY_SWITCH_READ_MAP,
    CommandScope.ROUTE: BASE_MEMORY_ROUTE_READ_MAP,
}

SCOPE_TO_FIELDS_MAP = {
    CommandScope.ENGINE: FIELD_TO_ADDR_ENGINE_MAP,
    CommandScope.TRAIN: FIELD_TO_ADDR_TRAIN_MAP,
    (CommandScope.ENGINE, "D4"): FIELD_TO_ADDR_D4_ENGINE_MAP,
    (CommandScope.TRAIN, "D4"): FIELD_TO_ADDR_D4_TRAIN_MAP,
    CommandScope.ACC: FIELD_TO_ADDR_ACC_MAP,
    CommandScope.SWITCH: FIELD_TO_ADDR_SWITCH_MAP,
    CommandScope.ROUTE: FIELD_TO_ADDR_ROUTE_MAP,
}
#
# Map of Base 3 Command Requests to the corresponding Base 3
# memory locations that must be updated in turn.
#
REQUEST_TO_UPDATES_MAP = {
    "PREV_LINK": [("prev_link",)],
    "NEXT_LINK": [("next_link",)],
    "ABSOLUTE_SPEED": [
        ("speed", encode_tmcc_speed),
        ("target_speed", encode_tmcc_speed),
    ],
    "SPEED": [("speed", encode_tmcc_speed)],
    "RAMP_TARGET_SPEED": [("target_speed", encode_tmcc_speed)],
    "CLEAR_TRAIN_INFO_2D": [("train_tmcc_id", lambda _: b"\xff\xff")],
    "CLEAR_TRAIN_INFO_4D": [("train_record_no", lambda _: b"\xff\xff\xff")],
    "DIESEL_RPM": [("rpm",)],
    "ENGINE_LABOR": [("labor",)],
    "ENGINEER_FUEL_REFILLED": [("fuel_level", lambda x: 255)],
    "ENGINEER_WATER_REFILLED": [("water_level", lambda x: 255)],
    "HALT": [
        ("speed", lambda x: 0),
        ("target_speed", lambda x: 0),
        ("rpm_labor", lambda x: 0),
    ],
    "FORWARD_DIRECTION": [("soft_status", BitUpdate(bit=0, enabled=False))],
    "REVERSE_DIRECTION": [("soft_status", BitUpdate(bit=0, enabled=True))],
    "CONTROL_TYPE": [("control_type",)],
    "ENGINE_TYPE": [("engine_type",)],
    "SOUND_TYPE": [("sound_type",)],
    "MOMENTUM": [("momentum",)],
    "MOMENTUM_HIGH": [("momentum", lambda t: 127)],
    "MOMENTUM_LOW": [("momentum", lambda t: 0)],
    "MOMENTUM_MEDIUM": [("momentum", lambda t: 63)],
    "RESET": [
        ("speed", lambda x: 0),
        ("target_speed", lambda x: 0),
        ("rpm_labor", lambda x: 0),
        ("soft_status", lambda x: 0),
    ],
    "ROAD_NAME": [("road_name",)],
    "ROAD_NAME_LEN": [("road_name_len", lambda t: min(31, len(t)))],
    "ROAD_NUMBER": [("road_number",)],
    "ROAD_NUMBER_LEN": [("road_number_len", lambda t: min(4, len(t)))],
    "SHUTDOWN_DELAYED": [("rpm_labor", lambda x: 0)],
    "SHUTDOWN_IMMEDIATE": [("rpm_labor", lambda x: 0)],
    "SMOKE_HIGH": [("smoke", lambda t: 3)],
    "SMOKE_LOW": [("smoke", lambda t: 1)],
    "SMOKE_MEDIUM": [("smoke", lambda t: 2)],
    "SMOKE_OFF": [("smoke", lambda t: 0)],
    "SMOKE_ON": [("smoke", lambda t: 1)],
    "SPEED_LIMIT": [("speed_limit", encode_tmcc_speed)],
    "STOP_IMMEDIATE": [
        ("speed", lambda x: 0),
        ("target_speed", lambda x: 0),
        ("rpm_labor", lambda x: 0),
    ],
    "SYSTEM_HALT": [
        ("speed", lambda x: 0),
        ("target_speed", lambda x: 0),
        ("rpm_labor", lambda x: 0),
    ],
    "EMERGENCY_STOP": [
        ("speed", lambda x: 0),
        ("target_speed", lambda x: 0),
        ("rpm_labor", lambda x: 0),
    ],
    "TRAIN_ADDRESS": [("train_tmcc_id",)],
    "TRAIN_BRAKE": [("train_brake",)],
    "TRAIN_UNIT": [("train_unit",)],
}

CONVERSIONS: dict[str, tuple[Callable, Callable]] = {
    "train_brake": (lambda x: min(round(x * 0.4667), 7), lambda x: min(round(x * 2.143), 15)),
    "momentum": (lambda x: min(round(x * 0.05512), 7), lambda x: min(round(x * 18.14), 127)),
    "momentum_setting": (lambda x: min(round(x * 0.05512), 7), lambda x: min(round(x * 18.14), 127)),
    "smoke": (
        lambda map_dict, data, default: map_dict.get(data, default),
        lambda map_dict, data: map_dict.get(data, 0),
    ),
    "rpm": (lambda x: x & 0b111, lambda x: x & 0b111),
    "labor": (
        lambda x: (x >> 3) + 12 if (x >> 3) <= 19 else (x >> 3) - 20,
        lambda x: (x - 12 if x >= 12 else 20 + x) << 3,
    ),
    "rpm_labor": (
        lambda x: x,
        lambda rpm, labor: ((labor - 12 if labor >= 12 else 20 + labor) << 3) | rpm & 0b111,
    ),
}


class CompData(ABC, Generic[R]):
    """
    CompData and it's subclasses are used to hold component state
    received from the Lionel Base 3 on Engines, Trains, Routes, Switches,
    and Accessories. Using the appropriate dict of CompDataHandler objects,
    encoded byte strings from the Base 3 are parsed into Python types. This
    information is used by ComponentState subclasses to maintain the current
    state of a specific component, as well as communicate that state to
    PyTrain clients from the server

    Each CompData subclass defines a set of fields that will contain the
    state information. By overriding __getattr__ and __setattr__, we can
    access the state as simple python properties as well as set them. Only
    those fields defined in the subclass are accessible; attempting to access
    others results in an AttributeError exception.
    """

    __metaclass__ = ABCMeta

    _state_store = None

    @classmethod
    def state_store(cls) -> "ComponentStateStore":
        from ..db.component_state_store import ComponentStateStore

        if cls._state_store is None:
            cls._state_store = ComponentStateStore.build()
        return cls._state_store

    @classmethod
    def from_bytes(
        cls,
        data: bytes,
        scope: CommandScope,
        tmcc_id: int | None = None,
        *,
        d4: bool | None = None,
    ) -> C:
        """
        Parse byte packet into a CompData object, based on scope.
        """
        if scope == CommandScope.ENGINE:
            return EngineData(data, tmcc_id=tmcc_id, d4=d4)
        elif scope == CommandScope.TRAIN:
            return TrainData(data, tmcc_id=tmcc_id, d4=d4)
        elif scope == CommandScope.ACC:
            return AccessoryData(data, tmcc_id=tmcc_id)
        elif scope == CommandScope.SWITCH:
            return SwitchData(data, tmcc_id=tmcc_id)
        elif scope == CommandScope.ROUTE:
            return RouteData(data, tmcc_id=tmcc_id)
        else:
            raise ValueError(f"Invalid scope: {scope}")

    @classmethod
    def encode_rpm_labor(cls, rpm: int, labor: int) -> int:
        conv = CONVERSIONS.get("rpm_labor")
        return conv[1](rpm, labor)

    @classmethod
    def rpm_labor_to_pkg(cls, rpm: int, labor: int) -> UpdatePkg:
        return UpdatePkg("rpm_labor", 0x0C, 1, default_to_func(cls.encode_rpm_labor(rpm, labor)))

    # noinspection PyTypeChecker
    @classmethod
    def request_to_updates(cls, req: R) -> list[UpdatePkg]:
        """
        Pushes derivative state changes to Base 3 in response to a CommandReq.
        For example, when an engine is reset (Numeric 0), its speed and RPM
        must be reset to zero, and its labor must be set to 12. Derivative
        states are maintained in a dict keyed by the enum name corresponding
        to the CommandReq.
        """
        if not isinstance(req, CommandReq):
            raise AttributeError(f"'Argument is not a CommandReq: {req}'")

        update_pkgs: list[UpdatePkg] = []
        cmd = req.command
        # get a copy of the updates, as we don't want to modify the original dict
        updates = REQUEST_TO_UPDATES_MAP.get(cmd.name, []).copy()
        if req.has_command_alias:
            for update in REQUEST_TO_UPDATES_MAP.get(req.command_alias.name, []).copy():
                if update not in updates:
                    updates.append(update)
        updates = cls._filter_updates(updates, cmd.name, req.tmcc_id, req.scope)
        for update in updates:
            # Instantiates and collects valid update packages from definitions
            if isinstance(update, tuple) and len(update) >= 1:
                transform = update[1] if len(update) >= 2 else None
                pkg = cls._create_update_pkg(update[0], cmd.is_legacy, req.scope, req.address, req.data, transform)
                if pkg:
                    update_pkgs.append(pkg)
        return update_pkgs

    @classmethod
    def _filter_updates(
        cls,
        updates,
        field: str,
        tmcc_id: int,
        scope: CommandScope,
    ) -> list:
        """
        Filters the given updates based on the specified field, tmcc_id, and scope.

        Args:
            updates: The list of updates to filter.
            field: The field to filter the updates by.
            tmcc_id: The tmcc_id to filter the updates by.
            scope: The scope to filter the updates by.

        Returns:
            A list of filtered updates.

        Command-derived target speeds are filtered for known local or remote ramp activity.
        Explicit field writes bypass this filter.
        """
        from .engine_state import EngineState

        state = cls.state_store().get_state(scope, tmcc_id, create=False)
        if isinstance(state, EngineState):
            return [update for update in updates if cls._is_valid_update(update, field, state)]
        return updates

    @classmethod
    def _is_valid_update(cls, update: tuple, field: str, state: "ComponentState") -> bool:
        """
        Determines if an update is valid based on the field and state.

        Args:
            update: The update to check.
            field: The field to check the update against.
            state: The state to check the update against.

        Returns:
            True if the update is valid, False otherwise.

        Suppresses only ABSOLUTE_SPEED target packages for this engine or train.
        """
        from .engine_state import EngineState

        if field == "ABSOLUTE_SPEED" and isinstance(state, EngineState):
            if len(update) >= 1 and update[0] == "target_speed" and state:
                return not state.is_ramp_active
        return True

    @classmethod
    def _make_key(
        cls,
        scope: CommandScope,
        tmcc_id: int | None,
        *,
        d4: bool = False,
    ) -> CommandScope | tuple[CommandScope, str]:
        if scope in (CommandScope.ENGINE, CommandScope.TRAIN):
            if d4 or (tmcc_id is not None and 100 <= tmcc_id <= 9999):
                return (scope, "D4")
        return scope

    @classmethod
    def field_to_updates(
        cls,
        field: str,
        tmcc_id: int,
        scope: CommandScope = CommandScope.ENGINE,
        data: Any = None,
        legacy: bool = True,
    ) -> list[UpdatePkg]:
        update_pkgs: list[UpdatePkg] = []
        # get a copy of the updates, as we don't want to modify the original dict
        field_name = field.strip().upper()
        updates = REQUEST_TO_UPDATES_MAP.get(field_name, []).copy()
        for update in updates:
            if isinstance(update, tuple) and len(update) >= 1:
                # noinspection PyTypeChecker
                transform = update[1] if len(update) >= 2 else None
                pkg = cls._create_update_pkg(update[0], legacy, scope, tmcc_id, data, transform)
                if pkg:
                    update_pkgs.append(pkg)
        return update_pkgs

    # noinspection PyUnnecessaryCast
    @classmethod
    def _create_update_pkg(
        cls,
        field: str,
        is_legacy: bool,
        scope: CommandScope,
        address: int,
        data: Any,
        transform: Callable | None = None,
    ) -> UpdatePkg | None:
        sub_field = field = field.lower()
        key = cls._make_key(scope, address)
        scoped_field_map = SCOPE_TO_FIELDS_MAP.get(key, None)
        assert scoped_field_map is not None, f"Scope {scope} not found in SCOPE_TO_FIELDS_MAP"

        scoped_comp_map = SCOPE_TO_COMP_MAP.get(key, None)
        assert scoped_comp_map is not None, f"Scope {scope} not found in SCOPE_TO_COMP_MAP"

        addr = scoped_field_map.get(field, None)
        if addr is None and not field.startswith("_"):
            addr = scoped_field_map.get("_" + field, None)
        # special case for rpm/labor
        if addr is None and field in {"rpm", "labor"}:
            field = "rpm_labor"
            addr = scoped_field_map.get(field, None)
        if addr is None:
            log.warning(f"Field {field} not found in {scope.title} field map")
            return None
        handler = scoped_comp_map.get(addr, None)
        if handler is None:
            if addr is None:
                log.warning(f"Field {field} handler not found in {scope.title} comp map")
            return None
        if transform is None:
            # have to convert data from command into Base 3 format
            conv_tpl = CONVERSIONS.get(field, None)
            if conv_tpl:
                # more special case handling for rpm/labor
                if sub_field != field and field == "rpm_labor":
                    state = cls.state_store().get_state(scope, address, False)
                    if state is None:
                        if address != 99:
                            log.warning(f"State not found for {scope}:{address}, continuing...")
                        return None
                    # noinspection PyTypeChecker
                    with state.synchronizer:
                        from .engine_state import EngineState

                        if sub_field == "rpm":
                            rpm = data
                            labor = cast(EngineState, state).labor
                        else:
                            rpm = cast(EngineState, state).rpm
                            labor = data
                    base_value = conv_tpl[1](rpm, labor)
                elif sub_field == "smoke":
                    base_value = conv_tpl[1](TMCC_TO_BASE_SMOKE_MAP, data)
                else:
                    base_value = conv_tpl[1](data)
            else:
                base_value = data
        else:
            if isinstance(transform, BitUpdate):
                state = cls.state_store().get_state(scope, address, False)
                if state is None:
                    if address != 99:
                        log.warning(f"State not found for {scope}:{address}, continuing...")
                    return None
                with state.synchronizer:
                    current = getattr(state.comp_data, handler.field, None)
                    try:
                        base_value = transform(current)
                    except ValueError:
                        if address != 99:
                            log.warning(f"Valid {field} byte not found for {scope}:{address}, continuing...")
                        return None
            elif transform == encode_tmcc_speed:
                base_value = transform(data, is_legacy)
            else:
                base_value = transform(data)
        if base_value is None:
            return None

        # A bytes result is a complete, already encoded memory write.
        if isinstance(base_value, bytes):
            if not base_value:
                raise ValueError("Memory update must contain at least one byte.")
            return UpdatePkg(field, addr, len(base_value), base_value)

        # noinspection unbound-local-variable
        data_bytes = handler.to_bytes(base_value)
        if len(data_bytes) < handler.length:
            data_bytes += b"\xff" * (handler.length - len(data_bytes))
        return UpdatePkg(field, addr, handler.length, data_bytes)

    @classmethod
    def generate_update_req(
        cls,
        field: str,
        data: Any,
        state=None,
        scope: CommandScope | None = None,
        address: int | None = None,
        is_legacy: bool = False,
        transform: Callable | None = None,
    ) -> PdiReq | None:
        """Build a field write; an explicit transform overrides its command-level conversion."""
        from .engine_state import EngineState, TrainState

        pkg = None
        record_no = 0
        if isinstance(state, EngineState) or isinstance(state, TrainState):
            pkg = cls._create_update_pkg(field, state.is_legacy, state.scope, state.address, data, transform)
            address = state.address
            scope = state.scope
            record_no = state.record_no
        elif isinstance(scope, CommandScope) and isinstance(address, int):
            pkg = cls._create_update_pkg(field, is_legacy, scope, address, data, transform)
        return pkg.as_request(address, scope, record_no) if pkg else None

    @classmethod
    def clear_road_name_number_req(cls, address: int, scope: CommandScope = None) -> PdiReq:
        scope = scope or CompDataClassToScopeMap.get(cls, None)
        if scope:
            field_map = SCOPE_TO_FIELDS_MAP.get(cls._make_key(scope, address), None)
            if field_map:
                road_name_len_addr = field_map.get("road_name_len", None)
                assert road_name_len_addr
                road_number_len_addr = field_map.get("road_number_len", None)
                assert road_number_len_addr

                # build data packet, zeroing out length of road name and number
                data = b"\x00" + (b"\xff" * 31) + b"\x00" + (b"\xff" * 4)
                pkg = UpdatePkg("_road_name_len", road_name_len_addr, len(data), data)
                req = pkg.as_request(address, scope)
                return req
            else:
                raise AttributeError(f"No Field map for scope: {scope}")
        raise AttributeError(f"Invalid CompData: {cls}")

    @classmethod
    def _clear_record_req(cls, address: int, scope: CommandScope = None) -> PdiReq:
        scope = scope or CompDataClassToScopeMap.get(cls, None)
        if scope:
            cleared_bytes = SCOPE_TO_CLEARED_MAP.get(scope, None)
            if cleared_bytes:
                # build data packet, zeroing out length of road name and number
                data = cleared_bytes[FIRST_DATUM_ADDR:]
                pkg = UpdatePkg("CLEAR", FIRST_DATUM_ADDR, len(data), data)
                req = pkg.as_request(address, scope)
                return req
            else:
                raise AttributeError(f"No Clear Record data for scope: {scope}")
        raise AttributeError(f"Invalid CompData: {cls}")

    # noinspection PyListCreation
    @classmethod
    def clear_record_reqs(cls, state: "ComponentState") -> list[PdiReq | "ComponentState"]:
        scope = state.scope
        address = state.address
        if scope in {CommandScope.ENGINE, CommandScope.TRAIN} and getattr(state, "is_d4", False):
            from ..pdi.d4_req import D4Req

            record_no = state.record_no
            if record_no is None or not 0 <= record_no < 0xFFFF:
                raise ValueError(f"Invalid D4 record number: {record_no}")
            command = PdiCommand.D4_TRAIN if scope == CommandScope.TRAIN else PdiCommand.D4_ENGINE
            return [D4Req(record_no, command, D4Action.CLEAR)]
        if scope:
            reqs: list[PdiReq | ComponentState] = [cls.clear_road_name_number_req(address, scope)]
            reqs.append(cls._clear_record_req(address, scope))
            reqs.append(state)
            return reqs
        raise AttributeError(f"Invalid CompData: {cls}")

    @abstractmethod
    def __init__(self, data: bytes | None, scope: CommandScope, tmcc_id: int = None) -> None:
        super().__init__()
        self._tmcc_id: int | None = tmcc_id
        self._scope = scope
        self._road_name_len: int | None = None
        self._road_name: str | None = None
        self._road_number_len: int | None = None
        self._road_number: str | None = None
        self._next_link: int | None = None
        self._prev_link: int | None = None
        self._record_type: int | None = None

        # load the data from the byte string
        if data:
            if len(data) != PdiReq.scope_record_length(self.scope):
                log.warning(
                    f"Received malformed packet from Base for {self.scope}: "
                    f"got {len(data)} bytes, expected {PdiReq.scope_record_length(self.scope)}"
                )

            self._parse_bytes(data, self._record_map())
        else:
            self._set_defaults()

    def _record_map(self, *, d4: bool | None = None) -> dict[int, CompDataHandler]:
        """Select the explicit or retained layout independently of the decoded address."""
        use_d4 = getattr(self, "_is_d4_record", False) if d4 is None else d4
        key = (self.scope, "D4") if use_d4 and self.scope in {CommandScope.ENGINE, CommandScope.TRAIN} else self.scope
        return SCOPE_TO_COMP_MAP[key]

    def parse_partial(self, data: bytes, start: int, *, d4: bool | None = None) -> list[tuple[str, Any]]:
        """Decode fully covered fields without modifying this component.

        Field names include their leading underscore for use with setattr. Gaps and
        incomplete fields are skipped. The explicit packet layout overrides the retained
        layout when supplied. A decoding failure is logged without discarding other fields.
        """
        if start < 0:
            raise ValueError("Partial record start must not be negative.")
        end = start + len(data)
        updates: list[tuple[str, Any]] = []
        for addr, handler in sorted(self._record_map(d4=d4).items()):
            if start <= addr and addr + handler.length <= end and hasattr(self, handler.field):
                offset = addr - start
                try:
                    value = handler.from_bytes(data[offset : offset + handler.length])
                except Exception as exc:
                    log.exception(f"Exception decoding {self.scope.title} field '{handler.field}' {exc}")
                    continue
                updates.append((handler.field, value))
        return updates

    def _set_defaults(self) -> None:
        field_map = self._record_map()
        if field_map:
            for addr, field in field_map.items():
                if field.field == "_tmcc_id":
                    continue  # set to default value by __init__
                if hasattr(self, field.field):
                    default = field.default
                    if default == 0xFF and field.length > 1:
                        default = b"\xff" * field.length
                    setattr(self, field.field, default)
                else:
                    raise ValueError(f"Unknown field {field.field} for scope {self._scope.name}")

    def is_user_defined(self) -> bool:
        """
        If there is no name, road number, or prev/next links, the record is considered inactive.
        Subclasses should override this method to return True if there are other signs of
        activity that should be considered active.
        """
        if self.prev_link == 255 and self.next_link == 255 and not self.road_name and not self.road_number:
            return False
        return True

    def is_active(self) -> bool:
        ud = self.is_user_defined()
        if not ud and self.scope in {CommandScope.ACC, CommandScope.SWITCH, CommandScope.TRAIN}:
            state = self.state_store().get_state(self.scope, self.tmcc_id, False)
            if state and state.is_lcs_component:
                return True
        return ud

    def __repr__(self) -> str:
        nm = nu = ""
        if self.road_name is not None:
            nm = f" {title(self.road_name)}"
        if self.road_number is not None:
            nu = f" #{self.road_number}"
        if self.scope in {CommandScope.ENGINE, CommandScope.TRAIN}:
            return f"{self.scope.title} {self.tmcc_id:04}:{self.payload()}{nm}{nu}"
        else:
            return f"{self.scope.title} {self.tmcc_id:>2}:{self.payload()}{nm}{nu}"

    def __getattr__(self, name: str) -> Any:
        if name in self.__dict__:
            return self.__dict__[name]
        if "_" + name in self.__dict__:
            return self.__dict__["_" + name]
        elif name.endswith("_tmcc") and name.replace("_tmcc", "") in CONVERSIONS:
            name = name.replace("_tmcc", "")
            tpl = CONVERSIONS[name]
            # special case labor/rpm
            if name in {"rpm", "labor"}:
                name = "rpm_labor"
            value = self.__dict__["_" + name]
            if name == "smoke" and isinstance(self, EngineData):
                if self.is_legacy:
                    map_dict = BASE_TO_TMCC2_SMOKE_MAP
                    default = TMCC2EffectsControl.SMOKE_OFF
                else:
                    map_dict = BASE_TO_TMCC1_SMOKE_MAP
                    default = TMCC1EngineCommandEnum.SMOKE_OFF
                return tpl[0](map_dict, value, default) if value is not None else value
            elif name in {"target_speed"}:
                return tpl[0](value, self.is_legacy) if value is not None else value
            else:
                return tpl[0](value) if value is not None else value
        else:
            raise AttributeError(f"'{type(self).__name__}' has no attribute '{name}'")

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith("_"):
            super().__setattr__(name, value)
            return
        if "_" + name in self.__dict__:
            self.__dict__["_" + name] = value
        elif name.endswith("_tmcc") and name.replace("_tmcc", "") in CONVERSIONS:
            name = name.replace("_tmcc", "")
            tpl = CONVERSIONS[name]
            # Special case rpm and labor, as they are encoded into a single value.
            # We determine the original values of each, then use our conversion
            # mechanism to use the conversion function to set the combined value.
            if name in {"rpm", "labor"}:
                rpm = self.rpm_tmcc if name == "labor" else value
                labor = self.labor_tmcc if name == "rpm" else value
                self.rpm_labor_tmcc = (rpm, labor)
            elif name == "smoke" and isinstance(self, EngineData):
                self.__dict__["_" + name] = tpl[1](TMCC_TO_BASE_SMOKE_MAP, value) if value is not None else value
            else:
                # For RPM or Labor, we have to pass the 2 raw values to the conversion function
                # as a tuple, thus requiring the isinstance check below.
                if isinstance(value, tuple):
                    self.__dict__["_" + name] = tpl[1](*value) if value is not None else value
                else:
                    self.__dict__["_" + name] = tpl[1](value) if value is not None else value
        else:
            raise AttributeError(f"'{type(self).__name__}' has no attribute '{name}'")

    def _signal_initializing(self) -> None:
        self.__dict__["__initializing__"] = True

    def __signal_initialized(self) -> None:
        self.__dict__["__initializing__"] = False

    def payload(self) -> str:
        return ""

    # noinspection PyMethodMayBeStatic
    def on_clear_req(self) -> CommandReq | PdiReq | None:
        return None

    def set_road_name_req(self, road_name: str | None) -> PdiReq:
        if self.scope:
            field_map = SCOPE_TO_FIELDS_MAP.get(self._make_key(self.scope, self.tmcc_id), None)
            if field_map:
                road_name_len_addr = field_map.get("road_name_len", None)
                assert road_name_len_addr

                # build data packet, setting length of road name
                rnl = len(road_name.strip()) if road_name else 0
                if rnl > 31:
                    road_name = road_name[:31]
                    rnl = 31
                data = rnl.to_bytes(1, "big") + PdiReq.encode_text(road_name, 31)
                pkg = UpdatePkg("_road_name_len", road_name_len_addr, len(data), data)
                req = pkg.as_request(self.tmcc_id, self.scope)
                self._road_name = road_name
                self._road_name_len = rnl
                return req
            else:
                raise AttributeError(f"No Field map for scope: {self.scope}")
        raise AttributeError(f"Invalid CompData: {self}")

    def set_road_number_req(self, road_number: int | None) -> PdiReq:
        # validate road number
        road_number = Validations.validate_int(road_number, 0, 9999, "Road Number", True)
        if self.scope:
            field_map = SCOPE_TO_FIELDS_MAP.get(self._make_key(self.scope, self.tmcc_id), None)
            if field_map:
                road_number_len_addr = field_map.get("road_number_len", None)
                assert road_number_len_addr

                # build data packet, setting length of road number
                rnl = 4 if road_number else 0
                if rnl == 4:
                    road_number_text = str(road_number).zfill(4)
                else:
                    road_number_text = ""

                data = rnl.to_bytes(1, "big") + PdiReq.encode_text(road_number_text, 4)
                pkg = UpdatePkg("_road_number_len", road_number_len_addr, len(data), data)
                req = pkg.as_request(self.tmcc_id, self.scope)
                self._road_number = road_number_text
                self._road_number_len = rnl
                return req
            else:
                raise AttributeError(f"No Field map for scope: {self.scope}")
        raise AttributeError(f"Invalid CompData: {self}")

    def as_bytes(self) -> bytes:
        d4 = getattr(self, "_is_d4_record", False)
        comp_map = self._record_map()
        schema = {key: comp_map[key] for key in sorted(comp_map.keys())}
        if self.tmcc_id <= 99 and not d4:
            # delete any entries that are 4-digit specific
            for k in list(schema.keys()):
                if schema[k].is_d4_only:
                    del schema[k]
        byte_str = bytes()
        last_idx = 0
        for idx, tpl in schema.items():
            if idx > last_idx:
                byte_str += b"\xff" * (idx - last_idx)
            data_len = tpl.length
            raw_data = getattr(self, tpl.field)
            if isinstance(raw_data, bytes):
                new_bytes = raw_data
            else:
                new_bytes = tpl.to_bytes(raw_data)
            if len(new_bytes) < data_len:
                new_bytes += b"\xff" * (data_len - len(new_bytes))
            byte_str += new_bytes
            last_idx = idx + data_len
        # final check
        rec_len = PdiReq.scope_record_length(self.scope)
        if len(byte_str) < rec_len:
            byte_str += b"\xff" * (rec_len - len(byte_str))

        return byte_str

    def _parse_bytes(self, data: bytes, pmap: dict) -> None:
        data_len = len(data)
        for k, v in pmap.items():
            if not isinstance(v, CompDataHandler):
                continue
            item_len = v.length
            if data_len >= (k + item_len) and hasattr(self, v.field) and getattr(self, v.field) is None:
                func = v.from_bytes
                try:
                    value = func(data[k : k + item_len])
                    if hasattr(self, v.field):
                        setattr(self, v.field, value)
                except Exception as e:
                    log.exception(f"Exception decoding {self.scope.title} field '{v.field}' {e}", exc_info=e)


class EngineData(CompData):
    def __init__(
        self,
        data: bytes | None,
        tmcc_id: int | None = None,
        scope: CommandScope = CommandScope.ENGINE,
        *,
        d4: bool | None = None,
    ) -> None:
        self._signal_initializing()
        self._bt_id: int | None = None
        self._control_id: int | None = None
        self._control_type: int | None = None
        self._engine_class: int | None = None
        self._engine_type: int | None = None
        self._fuel_level: int | None = None
        self._labor_level: int | None = None
        self._lc_flags: int | None = None
        self._lighting: int | None = None
        self._max_speed: int | None = None
        self._min_os: int | None = None
        self._momentum: int | None = None
        self._momentum_setting: int | None = None
        self._rpm_labor: int | None = None
        self._smoke: int | None = None
        self._soft_status: int | None = None
        self._sound_type: int | None = None
        self._speed: int | None = None
        self._speed_limit: int | None = None
        self._target_speed: int | None = None
        self._timestamp: int | None = None
        self._train_brake: int | None = None
        self._train_unit: int | None = None
        self._train_tmcc_id: int | None = None
        self._train_record_no: int | None = None
        self._train_unit_4d: int | None = None
        self._unk_b7: int | None = None
        # Packet readers supply the layout; direct callers retain address-based inference.
        self._is_d4_record = scope in (CommandScope.ENGINE, CommandScope.TRAIN) and (
            d4 if d4 is not None else tmcc_id is None or 100 <= tmcc_id <= 9999
        )
        self._tsdb_left: int | None = None
        self._tsdb_right: int | None = None
        self._water_level: int | None = None

        self._unk_11: int | None = None
        self._unk_12: int | None = None
        self._unk_13: int | None = None
        self._unk_5c: int | None = None
        self._unk_5d: int | None = None
        self._unk_5e: int | None = None
        self._unk_5f: int | None = None
        self._unk_68: int | None = None
        self._unk_6c: int | None = None
        self._unk_6: int | None = None
        super().__init__(data, scope, tmcc_id=tmcc_id)

    def set_momentum(self, value: int | None = None, *, record_no: int | None = None) -> PdiReq:
        """Build a momentum write without changing unconfirmed local values.

        None applies the exact saved Medium byte. Low and High change only
        current momentum; an adjustable Medium level updates both bytes.
        """
        if value is not None and (not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 7):
            raise ValueError("Momentum must be an integer from 0 to 7.")
        if value is None:
            raw = self.momentum_setting
            if not isinstance(raw, int) or not 0 <= raw <= 127:
                raise ValueError("The saved Medium momentum has not been reported.")
            current = self._create_update_pkg(
                "momentum", self.is_legacy, self.scope, self.tmcc_id, raw, transform=lambda encoded: encoded
            )
        else:
            current = self._create_update_pkg("momentum", self.is_legacy, self.scope, self.tmcc_id, value)
        if current is None:
            raise ValueError("The momentum field is missing from the database record.")
        if value is None or value in {0, 7}:
            return current.as_request(self.tmcc_id, self.scope, record_no=record_no)
        setting = self._create_update_pkg("momentum_setting", self.is_legacy, self.scope, self.tmcc_id, value)
        if setting is None or setting.offset + setting.length != current.offset:
            raise ValueError("Momentum fields must be adjacent in the database record.")
        payload = setting.data_bytes + current.data_bytes
        return UpdatePkg("momentum_setting", setting.offset, len(payload), payload).as_request(
            self.tmcc_id, self.scope, record_no=record_no
        )

    @property
    def is_legacy(self) -> bool:
        return self._control_type == LEGACY_CONTROL_TYPE

    @property
    def is_forward(self) -> bool | None:
        return self._soft_status & 0x01 == 0 if isinstance(self._soft_status, int) else None

    @property
    def is_reverse(self) -> bool | None:
        return self._soft_status & 0x01 == 1 if isinstance(self._soft_status, int) else None


class TrainData(EngineData):
    """
    Represents train data within a Lionel layout.

    This class extends the functionality of `EngineData` to handle train-specific
    information. It is designed to process and manage data related to the train's
    operation, such as consist flags and consist components, in addition to providing
    integration capabilities with the engine control system.

    Attributes:
        _consist_flags (int | None): Flags representing the state or configuration of the
            train. This value is optional and may be set to `None` if not applicable.
        _consist_comps (list[ConsistComponent] | None): A list of components that make
            up the train's consist. This is optional and can remain `None` if no consist
            components are defined.
    """

    def __init__(self, data: bytes | None, tmcc_id: int | None = None, *, d4: bool | None = None) -> None:
        self._signal_initializing()
        self._consist_flags: int | None = None
        self._consist_comps: list[ConsistComponent] | None = None
        self._pseudo_train_id: int | None = None
        super().__init__(data, tmcc_id=tmcc_id, scope=CommandScope.TRAIN, d4=d4)


class SwitchData(CompData):
    """
    Represents the SwitchData class, which extends the CompData class.

    This class is designed to handle and initialize switch-related data operations,
    using the base functionality provided by the CompData class. It incorporates
    specialized operations required for switch data management and processing. Primarily,
    it initializes TMCC ID, Name, Number, and state during its construction phase.
    """

    def __init__(self, data: bytes | None, tmcc_id: int | None = None) -> None:
        self._signal_initializing()
        super().__init__(data, scope=CommandScope.SWITCH, tmcc_id=tmcc_id)


class AccessoryData(CompData):
    def __init__(self, data: bytes | None, tmcc_id: int | None = None) -> None:
        self._signal_initializing()
        super().__init__(data, scope=CommandScope.ACC, tmcc_id=tmcc_id)


class RouteData(CompData):
    def __init__(self, data: bytes | None, tmcc_id: int | None = None) -> None:
        self._signal_initializing()
        self._components: list[RouteComponent] | None = None
        super().__init__(data, scope=CommandScope.ROUTE, tmcc_id=tmcc_id)

    def set_components_req(self, components: Iterable[RouteComponent] | None) -> PdiReq:
        """Build a component-only memory update without changing this record."""
        if not isinstance(self.tmcc_id, int) or isinstance(self.tmcc_id, bool) or not 1 <= self.tmcc_id <= 99:
            raise ValueError("Route ID must be an integer from 1 to 99.")
        components = components if components is not None else ()
        return self.generate_update_req("components", components, scope=self.scope, address=self.tmcc_id)

    def payload(self) -> str:
        sw = ""
        ro = ""
        if self._components:
            sw = ro = sep = ""
            for c in self._components:
                if c.is_route:
                    if not ro:
                        ro = "Routes: "
                        sep = ""
                    ro += f"{sep}{c.tmcc_id:>2}"
                    sep = ", "
                elif c.is_switch:
                    if not sw:
                        sw = "Switches: "
                        sep = ""
                    state = "thru" if c.is_thru else "out"
                    sw += f"{sep}{c.tmcc_id:>2} [{state}]"
                    sep = ", "
        return (" ".join([ro, sw])).strip()


CompDataClassToScopeMap = {
    AccessoryData: CommandScope.ACC,
    EngineData: CommandScope.ENGINE,
    RouteData: CommandScope.ROUTE,
    SwitchData: CommandScope.SWITCH,
    TrainData: CommandScope.TRAIN,
}


SCOPE_TO_CLEARED_MAP = {
    CommandScope.ENGINE: EngineData(None, 0).as_bytes(),
    CommandScope.TRAIN: TrainData(None, 0).as_bytes(),
    CommandScope.ACC: AccessoryData(None, 0).as_bytes(),
    CommandScope.ROUTE: RouteData(None, 0).as_bytes(),
    CommandScope.SWITCH: SwitchData(None, 0).as_bytes(),
}
