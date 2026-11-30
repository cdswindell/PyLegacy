#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import sys
from typing import Dict

from .multibyte_command_req import MultiByteReq

if sys.version_info >= (3, 11):
    from typing import Self

from ..command_def import CommandDefEnum
from ..constants import DEFAULT_ADDRESS, CommandScope
from ..tmcc2.tmcc2_constants import LEGACY_TRAIN_COMMAND_PREFIX
from .multibyte_constants import (
    TMCC2EffectsControl,
    TMCC2LightingControl,
    TMCC2MaskingControl,
    TMCC2ParameterEnum,
    TMCC2ParameterIndex,
    TMCC2RailSoundsDialogControl,
    TMCC2RailSoundsEffectsControl,
)

# noinspection PyTypeChecker
PARAMETER_ENUM_TO_INDEX_MAP: Dict[TMCC2ParameterEnum, TMCC2ParameterIndex] = {
    TMCC2EffectsControl: TMCC2ParameterIndex.EFFECTS_CONTROLS,
    TMCC2LightingControl: TMCC2ParameterIndex.LIGHTING_CONTROLS,
    TMCC2MaskingControl: TMCC2ParameterIndex.MASKING_CONTROLS,
    TMCC2RailSoundsDialogControl: TMCC2ParameterIndex.DIALOG_TRIGGERS,
    TMCC2RailSoundsEffectsControl: TMCC2ParameterIndex.EFFECTS_TRIGGERS,
}

PARAMETER_INDEX_TO_ENUM_MAP = {s: p for p, s in PARAMETER_ENUM_TO_INDEX_MAP.items()}


# noinspection none-function-assignment,argument-list,method-overriding
class ParameterCommandReq(MultiByteReq):
    @classmethod
    def build(
        cls,
        command: TMCC2ParameterEnum,
        address: int = DEFAULT_ADDRESS,
        data: int = 0,
        scope: CommandScope | None = None,
    ) -> Self:
        return ParameterCommandReq(command, address, data, scope)

    @classmethod
    def from_bytes(
        cls,
        param: bytes,
        from_tmcc_rx: bool = False,
        is_tmcc4: bool = False,
        vet_bytes: tuple[bool, bool, bool] | None = None,
    ) -> Self:
        if vet_bytes is not None:
            is_pc, _, is_d4 = vet_bytes
        else:
            is_pc, _, is_d4 = cls.vet_bytes(param, "Parameter")
        if is_pc:
            index = 0x00FF & int.from_bytes(param[1:3], byteorder="big")
            try:
                pi = TMCC2ParameterIndex(index)
            except ValueError:
                raise ValueError(f"Invalid parameter command: : {param.hex(':')}")
            if pi in PARAMETER_INDEX_TO_ENUM_MAP:
                param_enum = PARAMETER_INDEX_TO_ENUM_MAP[pi]
                if is_d4:  # account for 4-digit address encoded after each 3 bytes
                    command = int(param[9])
                else:
                    command = int(param[5])
                cmd_enum = param_enum.by_value(command)
                if isinstance(cmd_enum, CommandDefEnum):
                    scope = cmd_enum.scope
                    if int(param[0]) == LEGACY_TRAIN_COMMAND_PREFIX:
                        scope = CommandScope.TRAIN
                    # build_req the request and return
                    if cmd_enum.is_data:
                        data = 0xFFFF & command & cmd_enum.data_mask_bits
                    else:
                        data = 0
                    address = cmd_enum.value.address_from_bytes(param[1:7] if is_d4 else param[1:3], prefix=param[0])
                    cmd_req = ParameterCommandReq.build(cmd_enum, address, data, scope)
                    cmd_req._set_decoded_bytes(param, is_d4, from_tmcc_rx)
                    return cmd_req
        raise ValueError(f"Invalid parameter command:{param.hex(':')}")

    def __init__(
        self,
        command_def_enum: TMCC2ParameterEnum,
        address: int = DEFAULT_ADDRESS,
        data: int = 0,
        scope: CommandScope = None,
    ) -> None:
        if not isinstance(command_def_enum, TMCC2ParameterEnum):
            raise ValueError(f"Invalid parameter command: {command_def_enum}")
        super().__init__(command_def_enum, address, data, scope)

    @property
    def index_byte(self) -> bytes:
        # noinspection PyTypeChecker
        return PARAMETER_ENUM_TO_INDEX_MAP[type(self._command_def_enum)].to_bytes(1, byteorder="big")

    @property
    def data_byte(self) -> bytes:
        byte_str = self.command_def.bits.to_bytes(1, byteorder="big")
        if self.command_def.is_data:
            byte_str = self.data.to_bytes(1, byteorder="big")
        return byte_str
