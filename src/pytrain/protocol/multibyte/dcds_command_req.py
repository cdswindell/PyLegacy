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

from .multibyte_command_req import MultiByteReq
from .multibyte_constants import (
    TMCC2_VARIABLE_LENGTH_PARAMETER_INDEX,
    TMCC2DcdsCommandEnum,
    TMCC2EngineCommandEnumEx,
    TMCC2LashupCommandEnum,
    TMCC2RawVariableEnum,
    TMCC2VariableEnum,
    PyTrainCommandEnum,
    UnitAssignment,
    VolumeCode,
)

if sys.version_info >= (3, 11):
    from typing import List, Self

from ..constants import DEFAULT_ADDRESS, CommandScope
from ..tmcc2.tmcc2_constants import (
    LEGACY_TRAIN_COMMAND_PREFIX,
    TMCC2_SCOPE_TO_FIRST_BYTE_MAP,
)

"""
Commands to send/receive variable data byte commands
"""


# noinspection argument-list,none-function-assignment,unreachable-code
class VariableCommandReq(MultiByteReq):
    # noinspection method-overriding
    @classmethod
    def build(
        cls,
        command: TMCC2VariableEnum | bytes,
        address: int = DEFAULT_ADDRESS,
        data_bytes: int | List[int] | bytes = None,
        scope: CommandScope = None,
        *,
        address_bytes: bytes | None = None,
    ) -> Self:
        """Build from public data or a ramp wire payload when address_bytes is supplied."""
        if isinstance(command, PyTrainCommandEnum):
            from .pytrain_command_req import PyTrainCommandReq

            if address_bytes is not None and address_bytes != bytes((3, TMCC2_VARIABLE_LENGTH_PARAMETER_INDEX)):
                raise ValueError("PyTrain commands require three-byte words at framing address 1")
            return PyTrainCommandReq(command, address, data_bytes, scope)
        if command in {TMCC2EngineCommandEnumEx.RAMP_CLAIM, TMCC2EngineCommandEnumEx.RAMP_RELEASE}:
            from .ramp_command_req import RampCommandReq

            return RampCommandReq.build(command, address, data_bytes, scope, address_bytes=address_bytes)
        if command is TMCC2EngineCommandEnumEx.TARGET_SPEED:
            if isinstance(data_bytes, bytes):
                data_bytes = list(data_bytes)
            cmd_req = VariableCommandReq(command, address, data_bytes, scope)
            if not command.value.is_valid_data(cmd_req.data):
                raise ValueError(f"Invalid data for {command.name}: {cmd_req.data}")
            return cmd_req
        else:
            return VariableCommandReq(command, address, data_bytes, scope)

    @classmethod
    def from_bytes(
        cls,
        param: bytes,
        from_tmcc_rx: bool = False,
        is_tmcc4: bool = False,
        vet_bytes: tuple[bool, bool, bool] = None,
    ) -> Self:
        if vet_bytes:
            _, is_mvb, is_d4 = vet_bytes
        else:
            _, is_mvb, is_d4 = cls.vet_bytes(param, "Variable")
        if is_mvb:
            index = 0x00FF & int.from_bytes(param[1:3], byteorder="big")
            if index != TMCC2_VARIABLE_LENGTH_PARAMETER_INDEX:
                raise ValueError(f"Invalid Variable byte command: {param.hex(':')}")
            pkt_len = 7 if is_d4 else 3
            num_data_words = int(param[pkt_len + 2])
            if (5 + num_data_words) * pkt_len != len(param):
                raise ValueError(f"Command requires {(5 + num_data_words) * pkt_len} bytes: {param.hex(':')}")
            # extract command
            pi = int(param[3 * pkt_len + 2]) << 8 | int(param[2 * pkt_len + 2])
            cmd_enum = next(
                (
                    command
                    for enum in (
                        TMCC2DcdsCommandEnum,
                        TMCC2EngineCommandEnumEx,
                        TMCC2RawVariableEnum,
                        PyTrainCommandEnum,
                    )
                    for command in enum
                    if command.value.bits == pi
                ),
                None,
            )
            if isinstance(cmd_enum, TMCC2VariableEnum):
                scope = CommandScope.ENGINE
                if int(param[0]) == LEGACY_TRAIN_COMMAND_PREFIX:
                    scope = CommandScope.TRAIN
                data_bytes = []
                # harvest all the data bytes; they are the third byte of each data word
                # data starts with word 5
                for i in range(4 * pkt_len + 2, 5 * pkt_len + (num_data_words - 1) * pkt_len, pkt_len):
                    data_bytes.append(param[i])
                lashup = cls._decode_lashup_payload(pi, bytes(data_bytes), scope)
                if lashup is not None:
                    cmd_enum = lashup
                # If a Volume Direct command, first data byte is volume code
                if cmd_enum.is_abstract:
                    # first byte of data bytes has to be a volume code
                    volume_code = VolumeCode.by_value(data_bytes[0])
                    if volume_code is None:
                        raise ValueError(f"Invalid volume code: {data_bytes[0]}")
                    cmd_enum = cmd_enum.by_volume_code(volume_code)
                    data_bytes = int(data_bytes[1])
                # validate check checksum
                chksum_byte_index = 2 - pkt_len
                if cls.checksum(param[:chksum_byte_index], is_d4) != param[chksum_byte_index].to_bytes(
                    1, byteorder="big"
                ):
                    raise ValueError(
                        f"Invalid Variable byte checksum: {param.hex(':')} != {cls.checksum(param[:-1]).hex()}"
                    )
                # build_req the request and return
                address_bytes = param[1:7] if is_d4 else param[1:3]
                address = cmd_enum.value.address_from_bytes(address_bytes, prefix=param[0])
                cmd_req = VariableCommandReq.build(cmd_enum, address, data_bytes, scope, address_bytes=address_bytes)
                cmd_req._set_decoded_bytes(param, is_d4, from_tmcc_rx)
                return cmd_req
        raise ValueError(f"Invalid variable byte command: {param.hex(':')}")

    def __init__(
        self,
        command_def_enum: TMCC2VariableEnum,
        address: int = DEFAULT_ADDRESS,
        data_bytes: int | List[int] = None,
        scope: CommandScope = None,
    ) -> None:
        if command_def_enum in {TMCC2DcdsCommandEnum.FACTORY_DEFAULT, TMCC2LashupCommandEnum.ROAD_SPEED}:
            if data_bytes is None or data_bytes == 0:
                data_bytes = list(command_def_enum.value.data_bytes)
        if isinstance(data_bytes, int):
            super().__init__(command_def_enum, address, data_bytes, scope)
        elif isinstance(data_bytes, list) and len(data_bytes) == 1 and isinstance(data_bytes[0], int):
            super().__init__(command_def_enum, address, data_bytes[0], scope)
        else:
            super().__init__(command_def_enum, address, 0, scope)

        if command_def_enum == TMCC2DcdsCommandEnum.GET_STATUS:
            data_bytes = bytes([0]) * 5
        elif command_def_enum == TMCC2DcdsCommandEnum.GET_INFO:
            data_bytes = bytes([0]) * 4

        if data_bytes is not None and isinstance(data_bytes, int):
            if command_def_enum.has_volume_code:
                self._data_bytes = [command_def_enum.volume_code.as_bytes, data_bytes]
            else:
                self._data_bytes = [data_bytes]
        else:
            self._data_bytes = data_bytes if data_bytes is not None else []

        if isinstance(command_def_enum, TMCC2LashupCommandEnum):
            if self.lashup_command is not command_def_enum:
                raise ValueError(f"Invalid payload or scope for {command_def_enum.name}: {self.data_bytes}")

    @staticmethod
    def _decode_lashup_payload(command_id: int, payload: bytes, scope: CommandScope) -> TMCC2LashupCommandEnum | None:
        command = TMCC2LashupCommandEnum.from_payload(command_id, payload)
        if command is TMCC2LashupCommandEnum.ROAD_SPEED and scope is not CommandScope.TRAIN:
            return None
        return command

    @property
    def lashup_command(self) -> TMCC2LashupCommandEnum | None:
        return self._decode_lashup_payload(self.command_id, bytes(self.data_bytes), self.scope)

    @property
    def assigned_train_id(self) -> int | None:
        if self.lashup_command is TMCC2LashupCommandEnum.ASSIGN_TRAIN:
            return int(bytes(self.data_bytes[:4]).decode("ascii"))
        return None

    @property
    def unit_assignment(self) -> UnitAssignment | None:
        if self.lashup_command is TMCC2LashupCommandEnum.ASSIGN_TRAIN:
            return UnitAssignment(self.data_bytes[4])
        return None

    def __repr__(self) -> str:
        if isinstance(self.command, (TMCC2RawVariableEnum, TMCC2LashupCommandEnum)):
            data = bytes(self.data_bytes)
            payload = data.hex(" ").upper()
            command = self._decode_lashup_payload(self.command_id, data, self.scope)
            meaning = "VARIABLE"
            if command is TMCC2LashupCommandEnum.ASSIGN_TRAIN:
                train_id = int(data[:4].decode("ascii"))
                unit = UnitAssignment(data[4])
                meaning = f"ASSIGN_TRAIN TRAIN {train_id:04d} {unit.position.upper()} {unit.direction.upper()}"
            elif command is TMCC2LashupCommandEnum.ROAD_SPEED:
                meaning = "ROAD_SPEED"
            rx = " (RX)" if self.is_tmcc_rx else ""
            return (
                f"[{self.scope.name} {self.address} {meaning} ID 0x{self.command_id:04X} "
                f"DATA {payload}{rx} (0x{self.as_bytes.hex()})]"
            )
        return super().__repr__()

    @property
    def command_id(self) -> int:
        return self.command.value.bits

    @property
    def data_bytes(self) -> List[int] | bytes:
        return self._data_bytes

    @property
    def num_bytes(self) -> int:
        """
        Returns the number of bytes in this command. Commands consist
        of three-byte words where:
            Word 1: Command index
            Word 2: Number of data words (N)
            Word 3: LSB of command ID
            Word 4: MSB of command ID
            Words 5 through N + 4: Data words
            Word N + 5: Checksum
        """
        pkt_len = 7 if self.uses_d4_address else 3
        count = (
            len(self.data_bytes)
            if isinstance(self.command, (TMCC2RawVariableEnum, TMCC2LashupCommandEnum))
            else self.command.value.num_data_bytes
        )
        return (5 + count) * pkt_len

    # noinspection PyTypeChecker,PyUnresolvedReferences
    @property
    def as_bytes(self) -> bytes:
        if self.decoded_bytes is not None:
            return self.decoded_bytes
        if isinstance(self.command, TMCC2VariableEnum):
            cd = TMCC2DcdsCommandEnum.VOLUME_DIRECT.value if self.command.has_volume_code else self.command.value
        else:
            raise ValueError(f"Invalid command type: {type(self.command)}")
        byte_str = bytes()
        # first word is encoded address and 0x6F byte denoting variable byte packets
        byte_str += TMCC2_SCOPE_TO_FIRST_BYTE_MAP[self.scope].to_bytes(1, byteorder="big") + self._word_1
        # Word 2: number of data bytes/words
        byte_str += self.word_prefix + len(self.data_bytes).to_bytes(1, byteorder="big")
        # words 3 & 4: command LSB and MSB
        byte_str += self.word_prefix + cd.lsb.to_bytes(1, byteorder="big")
        byte_str += self.word_prefix + cd.msb.to_bytes(1, byteorder="big")
        # now add data words
        for data_byte in self.data_bytes:
            if isinstance(data_byte, int):
                byte_str += self.word_prefix + data_byte.to_bytes(1, byteorder="big")
            elif isinstance(data_byte, bytes):
                byte_str += self.word_prefix + data_byte
            else:
                raise ValueError(f"Invalid data byte type: {type(data_byte)}")
        # finally, add the checksum word
        byte_str += self.word_prefix
        byte_str += self.checksum(byte_str)
        if self.uses_d4_address:
            # handle 4-digit address
            address_bytes = str(self.address).zfill(4).encode()
            tmp = bytes()
            for i in range(0, len(byte_str), 3):
                tmp += byte_str[i : i + 3] + address_bytes
            byte_str = tmp
        return byte_str

    @property
    def index_byte(self) -> bytes:
        return TMCC2_VARIABLE_LENGTH_PARAMETER_INDEX.to_bytes(1, byteorder="big")

    @property
    def data_byte(self) -> bytes:
        return (0x00).to_bytes(1, byteorder="big")
