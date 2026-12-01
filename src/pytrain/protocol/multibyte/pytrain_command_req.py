#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

from typing import Self

from .dcds_command_req import VariableCommandReq
from .multibyte_constants import PyTrainCommandDef, PyTrainCommandEnum, TMCC2_VARIABLE_LENGTH_PARAMETER_INDEX
from ..tmcc2.tmcc2_constants import LEGACY_ENGINE_COMMAND_PREFIX, LEGACY_TRAIN_COMMAND_PREFIX
from ..constants import CommandScope


class PyTrainCommandReq(VariableCommandReq):
    """Generic administrative envelope with fixed engine/address-1 wire framing.

    Command IDs, payload lengths, optional defaults, and simple one-byte ranges
    come from PyTrainCommandEnum definitions. Command-specific interpretation
    belongs in the server's administrative handlers. The existing variable-command
    framing, checksum, and decoder apply; update_state() delivers requests to SYNC.
    """

    def __init__(
        self,
        command: PyTrainCommandEnum,
        address: int = 1,
        data_bytes: int | list[int] | bytes | None = None,
        scope: CommandScope | None = None,
    ) -> None:
        if not isinstance(command, PyTrainCommandEnum):
            raise ValueError("Expected a PyTrain administrative command")
        if type(address) is not int or address != 1 or scope not in (None, CommandScope.ENGINE):
            raise ValueError("PyTrain commands require engine framing at address 1")
        definition = command.value
        if not isinstance(definition, PyTrainCommandDef):
            raise ValueError("Administrative commands require payload and execution-policy metadata")
        defaults = definition.data_bytes
        if type(data_bytes) is int:
            payload = [data_bytes]
        elif isinstance(data_bytes, (bytes, list)):
            payload = list(data_bytes)
        elif data_bytes is None and defaults is not None:
            payload = list(defaults)
        else:
            raise ValueError(f"{command.name} requires {definition.num_data_bytes} payload bytes")
        if len(payload) != definition.num_data_bytes:
            raise ValueError(f"{command.name} requires {definition.num_data_bytes} payload bytes; found {len(payload)}")
        if any(type(value) is not int or not 0 <= value <= 255 for value in payload):
            raise ValueError("Administrative payload values must be integers from 0 to 255")
        # Variable payload ranges are independent of the packed command's data bits.
        # A declared nonzero bound enables a simple one-byte range constraint.
        if (
            len(payload) == 1
            and (definition.data_min != 0 or definition.data_max != 0)
            and not definition.data_min <= payload[0] <= definition.data_max
        ):
            raise ValueError(f"Invalid {command.name} payload value: {payload[0]}")
        super().__init__(command, 1, payload, CommandScope.ENGINE)

    @classmethod
    def create(cls, command: PyTrainCommandEnum, data_bytes: int | list[int] | bytes | None = None) -> Self:
        """Build any declared administrative command using canonical wire framing."""
        return cls.build(command, address=1, data_bytes=data_bytes)

    @property
    def server_only(self) -> bool:
        """Execution policy declared by this command; wire engine framing is unrelated."""
        definition = self.command.value
        if not isinstance(definition, PyTrainCommandDef):
            raise ValueError("Administrative commands require execution-policy metadata")
        return bool(definition.server_only)

    def can_execute(self, *, is_server: bool) -> bool:
        """Check execution policy on receipt as well as when choosing a CLI destination."""
        return is_server or not self.server_only

    @classmethod
    def is_command_frame(cls, packet: bytes) -> bool:
        """Recognize the reserved ID range before a server queues hardware traffic."""
        if (
            len(packet) < 18
            or packet[0] not in (LEGACY_ENGINE_COMMAND_PREFIX, LEGACY_TRAIN_COMMAND_PREFIX)
            or packet[2] != TMCC2_VARIABLE_LENGTH_PARAMETER_INDEX
        ):
            return False
        _, variable, four_digit = cls.vet_bytes(packet, raise_exception=False)
        word_length = 7 if four_digit else 3
        return variable and packet[3 * word_length + 2] == 0xFE

    def _validate_send(self) -> None:
        """Require state delivery rather than the locomotive-command send API."""
        raise ValueError("PyTrain administrative commands must use the state-update transport")
