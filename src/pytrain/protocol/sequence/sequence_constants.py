#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

from typing import Dict, TypeVar

from ..command_def import CommandDefEnum
from ..constants import CommandScope, CommandSyntax
from ..tmcc2.tmcc2_constants import TMCC2CommandDef

S = TypeVar("S", bound="SequenceDef")


class SequenceDef(TMCC2CommandDef):
    def __init__(
        self,
        command_bits: int,
        scope: CommandScope = CommandScope.ENGINE,
        is_addressable: bool = True,
        d_min: int = 0,
        d_max: int = 0,
        d_map: Dict[int, int] | None = None,
        interval: int | None = None,
        cmd_class: S | None = None,
    ) -> None:
        super().__init__(
            command_bits,
            scope=scope,
            is_addressable=is_addressable,
            d_min=d_min,
            d_max=d_max,
            d_map=d_map,
            interval=interval,
        )
        self._cmd_class = cmd_class

    # noinspection bad-return
    @property
    def cmd_class(self) -> S:
        return self._cmd_class

    def register_cmd_class(self, cmd_class: S) -> None:
        if self._cmd_class is None:
            self._cmd_class = cmd_class

    @property
    def syntax(self) -> CommandSyntax:
        return CommandSyntax.LEGACY

    @property
    def is_tmcc1(self) -> bool:
        return self.syntax == CommandSyntax.TMCC

    @property
    def is_tmcc2(self) -> bool:
        return self.syntax == CommandSyntax.LEGACY

    @property
    def first_byte(self) -> bytes:
        raise NotImplementedError

    @property
    def address_mask(self) -> int:
        raise NotImplementedError


class SequenceCommandEnum(CommandDefEnum):
    ABSOLUTE_SPEED_RPM = SequenceDef(7, d_max=199)
    ABSOLUTE_SPEED_SEQ = SequenceDef(1, d_max=199)
    GRADE_CROSSING_SEQ = SequenceDef(4)
    LABOR_EFFECT_DOWN = SequenceDef(5)
    LABOR_EFFECT_UP = SequenceDef(6)
    RAMPED_SPEED_DIALOG_SEQ = SequenceDef(3, d_max=199)
    RAMPED_SPEED_SEQ = SequenceDef(2, d_max=199)
    SET_SPEED_RPM = SequenceDef(8, d_max=199)
    STEWARD_CHATTER = SequenceDef(9)
    CYCLE_BELL_TONE = SequenceDef(10)
    CYCLE_HORN_TONE = SequenceDef(11)
    RAMP_SPEED_SEQ = SequenceDef(12, d_max=199)
    RAMP_SPEED_DIALOG_SEQ = SequenceDef(13, d_max=199)
