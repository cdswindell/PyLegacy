#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from .tmcc2_command import TMCC2Command
from ..command_req import CommandReq
from ..constants import DEFAULT_BAUDRATE, DEFAULT_PORT, DEFAULT_ADDRESS
from .tmcc2_constants import TMCC2HaltCommandEnum


class HaltCmd(TMCC2Command):
    """
    Issue TMCC2 Halt command; stops all engines in motion
    """

    def __init__(self, baudrate: int = DEFAULT_BAUDRATE, port: str = DEFAULT_PORT, server: str = None) -> None:
        req = CommandReq(TMCC2HaltCommandEnum.HALT, DEFAULT_ADDRESS)
        super().__init__(TMCC2HaltCommandEnum.HALT, req, DEFAULT_ADDRESS, 0, None, baudrate, port, server)
        self._command = self._build_command()
