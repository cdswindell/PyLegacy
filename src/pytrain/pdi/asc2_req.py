#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

from ..protocol.constants import CommandScope
from ..utils.validations import Validations
from .constants import PDI_EOP, PDI_SOP, Asc2Action, PdiCommand
from .lcs_req import LcsReq


class Asc2Req(LcsReq):
    def __init__(
        self,
        data: bytes | int,
        pdi_command: PdiCommand = PdiCommand.ASC2_GET,
        action: Asc2Action = Asc2Action.CONFIG,
        ident: int | None = None,
        error: bool = False,
        mode: int | None = None,
        debug: int | None = None,
        delay: float | int | None = None,
        values: int | None = None,
        valids: int | None = None,
        time: float | int | None = None,
        sub_id: int | None = None,
        scope: CommandScope | None = None,
    ) -> None:
        if isinstance(data, bytes) and len(data) > 3:
            # Common reply fields are parsed by LcsReq before subclass decoding.
            action = Asc2Action(data[3] & 0x7F)
        super().__init__(data, pdi_command, action, ident, error)
        if isinstance(data, bytes):
            self._action = Asc2Action(self._action_byte)
            data_len = len(self._data)
            if self._action == Asc2Action.CONFIG:
                self._debug = self._data[4] if data_len > 4 else None
                self._mode = self._data[7] if data_len > 7 else None
                self._delay = self._data[8] / 100.0 if data_len > 8 else None
                self._scope = CommandScope.SWITCH if self._mode in {2, 3} else CommandScope.ACC
            else:
                self._mode = self._debug = self._delay = None
                self._scope = CommandScope.ACC

            if self._action == Asc2Action.CONTROL1:
                self._values = self._data[3] if data_len > 3 else None
                self._time = self._data[4] / 100.0 if data_len > 4 else None
                self._valids = self._sub_id = self._thru = None
                self.scope = CommandScope.ACC
            elif self._action in [Asc2Action.CONTROL2, Asc2Action.CONTROL3]:
                self._values = self._data[3] if data_len > 3 else None
                self._valids = self._data[4] if data_len > 4 else None
                self._time = self._sub_id = self._thru = None
                if self._action == Asc2Action.CONTROL3 and self.pdi_command == PdiCommand.ASC2_SET:
                    self._sub_id = self._values
                    self._time = self._data[4] / 100.0 if data_len > 4 else None
                    self._time = 1.0 if self._time == 0 else self._time
                self.scope = CommandScope.ACC
            elif self._action == Asc2Action.CONTROL4:
                self._values = self._data[3] if data_len > 3 else None
                self._time = self._data[4] / 100.0 if data_len > 4 else None
                self._valids = self._sub_id = None
                self._thru = self._values == 0 if self._values is not None else None
                self.scope = CommandScope.SWITCH
            elif self._action == Asc2Action.CONTROL5:
                self._values = self._data[3] if data_len > 3 else None
                self._valids = self._sub_id = self._time = None
                self._thru = self._values == 0 if self._values is not None else None
                self.scope = CommandScope.SWITCH
            else:
                self._values = self._valids = self._time = self._sub_id = self._thru = None
        else:
            Validations.validate_int(mode, 0, 3, "mode", True)
            Validations.validate_float(delay, 0, 1.00, "delay", True)
            Validations.validate_float(time, 0, 2.55, "time", True)
            Validations.validate_int(sub_id, 1, 8, "sub_id", True)
            self._action = action
            self._mode = mode
            self._debug = debug
            self._delay: float = delay
            self._values = values
            self._thru = self._values == 0 if self._values is not None else None
            self._valids = valids
            # Zero means the one-second default only for single-ID uncoupling pulses.
            # CONTROL1 must retain zero for latching relay operations.
            self._time = (
                1.0 if action == Asc2Action.CONTROL3 and pdi_command == PdiCommand.ASC2_SET and time == 0 else time
            )
            self._sub_id = sub_id
            inferred_scope = (
                CommandScope.SWITCH
                if (action == Asc2Action.CONFIG and mode in {2, 3})
                or action in {Asc2Action.CONTROL4, Asc2Action.CONTROL5}
                else CommandScope.ACC
            )
            self._scope = scope if scope is not None else inferred_scope

    @property
    def mode(self) -> int | None:
        return self._mode

    @property
    def debug(self) -> int | None:
        return self._debug

    @property
    def delay(self) -> float | None:
        return self._delay

    @property
    def values(self) -> int | None:
        return self._values

    @property
    def state(self) -> int | None:
        return self._values

    @property
    def valids(self) -> int | None:
        return self._valids

    @property
    def sub_id(self) -> int | None:
        return self._sub_id

    @property
    def time(self) -> float | None:
        return self._time

    @property
    def is_thru(self) -> bool | None:
        return self._thru if self._thru is not None else None

    @property
    def is_out(self) -> bool | None:
        return not self.is_thru if self.is_thru is not None else None

    @property
    def num_addressable_ports(self) -> int:
        if self.mode == 0:
            return 8
        elif self.mode == 1:
            return 1
        elif self.mode in {2, 3}:
            return 4
        else:
            raise ValueError(f"Invalid mode: {self.mode}")

    # noinspection string-format
    @property
    def payload(self) -> str | None:
        if self.is_error:
            return super().payload
        if self.pdi_command != PdiCommand.ASC2_GET:
            if self.action == Asc2Action.CONFIG:
                return f"Mode: {self.mode} Debug: {self.debug} Delay: {self.delay} ({self.packet})"
            elif self.action == Asc2Action.CONTROL1:
                time = f" for {self.time:.2f} s" if self.values == 1 and self.time else ""
                return f"Relay: {'ON' if self.values == 1 else 'OFF'}{time} ({self.packet})"
            elif self.action == Asc2Action.CONTROL2:
                return f"Relays: {self.values} Valids: {self.valids} ({self.packet})"
            elif self.action == Asc2Action.CONTROL3:
                if self.pdi_command == PdiCommand.ASC2_RX:
                    return f"Relays: {self.values} Valids: {self.valids} ({self.packet})"
                elif self.pdi_command == PdiCommand.ASC2_SET:
                    return f"Sub ID: {self.sub_id} Time: {self.time} ({self.packet})"
            elif self.action == Asc2Action.CONTROL4:
                if self.pdi_command == PdiCommand.ASC2_SET:
                    return f"{'THRU' if self.values == 0 else 'OUT'} Time: {self.time} ({self.packet})"
                elif self.pdi_command == PdiCommand.ASC2_RX:
                    return f"{'THRU' if self.values == 0 else 'OUT'} ({self.packet})"
            elif self.action == Asc2Action.CONTROL5:
                return f"{'THRU' if self.values == 0 else 'OUT'} ({self.packet})"
        return super().payload

    @property
    def as_bytes(self) -> bytes:
        if self._original:
            return self._original
        byte_str = self.pdi_command.as_bytes
        byte_str += self.tmcc_id.to_bytes(1, byteorder="big")
        byte_str += self.action.as_bytes
        if self._action == Asc2Action.CONFIG:
            if self.pdi_command != PdiCommand.ASC2_GET:
                debug = self.debug if self.debug is not None else 0
                delay = min(int(round((self.delay * 100))), 100) if self.delay is not None else 0
                byte_str += self.tmcc_id.to_bytes(1, byteorder="big")  # allows board to be renumbered
                byte_str += debug.to_bytes(1, byteorder="big")
                byte_str += (0x0000).to_bytes(2, byteorder="big")
                byte_str += self.mode.to_bytes(1, byteorder="big")
                byte_str += delay.to_bytes(1, byteorder="big")
        elif self._action == Asc2Action.CONTROL1:
            if self.pdi_command != PdiCommand.ASC2_GET:
                values = self.values if self.values is not None else 0
                time = min(int(round((self.time * 100))), 255) if self.time is not None else 0
                byte_str += values.to_bytes(1, byteorder="big")
                byte_str += time.to_bytes(1, byteorder="big")
        elif self._action == Asc2Action.CONTROL2:
            if self.pdi_command != PdiCommand.ASC2_GET:
                values = self.values if self.values is not None else 0
                valids = self.valids if self.valids is not None else 0
                byte_str += values.to_bytes(1, byteorder="big")
                byte_str += valids.to_bytes(1, byteorder="big")
        elif self._action == Asc2Action.CONTROL3:
            if self.pdi_command != PdiCommand.ASC2_GET:
                if self.pdi_command == PdiCommand.ASC2_SET:
                    values = self.sub_id if self.sub_id is not None else 1
                    time = min(int(round((self.time * 100))), 255) if self.time is not None else 0
                    if time == 100:
                        time = 0
                    valids = time
                else:
                    values = self.values if self.valids is not None else 0
                    valids = self.valids if self.valids is not None else 0
                byte_str += values.to_bytes(1, byteorder="big")
                byte_str += valids.to_bytes(1, byteorder="big")
        elif self._action == Asc2Action.CONTROL4:
            if self.pdi_command != PdiCommand.ASC2_GET:
                values = self.values if self.values is not None else 0
                time = min(int(round((self.time * 100))), 255) if self.time is not None else 0
                if time == 100:
                    time = 0
                byte_str += values.to_bytes(1, byteorder="big")
                byte_str += time.to_bytes(1, byteorder="big")
        elif self._action == Asc2Action.CONTROL5:
            if self.pdi_command != PdiCommand.ASC2_GET:
                values = self.values if self.values is not None else 0
                byte_str += values.to_bytes(1, byteorder="big")
        elif self._action == Asc2Action.IDENTIFY:
            if self.pdi_command == PdiCommand.ASC2_SET:
                byte_str += (self.ident if self.ident is not None else 0).to_bytes(1, byteorder="big")
        byte_str, checksum = self._calculate_checksum(byte_str)
        byte_str = PDI_SOP.to_bytes(1, byteorder="big") + byte_str
        byte_str += checksum
        byte_str += PDI_EOP.to_bytes(1, byteorder="big")
        return byte_str
