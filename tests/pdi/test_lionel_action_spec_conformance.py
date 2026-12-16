"""Literal command/action rows from the stored Lionel LCS specifications.

Sources are identified in each parameter ID. The expected numbers and operation
flags were transcribed from the rendered tables, independently of PyTrain enums.
These tests cover the tables, not complete packet layouts or device behavior.
"""

import pytest

from src.pytrain.pdi.constants import (
    Amc2Action,
    Asc2Action,
    Bpc2Action,
    IrdaAction,
    PdiAction,
    PdiCommand,
    Ser2Action,
    Stm2Action,
    WiFiAction,
)

# Identical common rows appear in each module's Supported Action table.
# Columns: implemented member, action byte, Get, Set, Response.
_COMMON_ROWS = (
    ("FIRMWARE", 0x01, True, False, True),
    ("STATUS", 0x02, True, False, True),
    ("CONFIG", 0x03, True, True, True),
    ("INFO", 0x04, True, False, True),
    ("CLEAR_ERRORS", 0x05, False, True, False),
    ("RESET", 0x06, False, True, False),
    ("IDENTIFY", 0x07, False, True, False),
)

# CSM2 uses the BPC2 and STM2 command families; it has no separate action enum.
# Source ACTION_MOTORCONFIG maps to MOTOR_CONFIG, and ACTION_STM2_INPUT to CONTROL1.
_ACTION_TABLES = (
    (
        "AMC2-p2",
        Amc2Action,
        _COMMON_ROWS
        + (
            ("MOTOR", 0x10, True, True, True),
            ("LAMP", 0x11, True, True, True),
            ("MOTOR_CONFIG", 0x12, True, True, True),
        ),
    ),
    (
        "ASC2-p5",
        Asc2Action,
        _COMMON_ROWS
        + (
            ("CONTROL1", 0x10, True, True, True),
            ("CONTROL2", 0x11, True, True, True),
            ("CONTROL3", 0x12, True, True, True),
            ("CONTROL4", 0x14, True, True, True),
            ("CONTROL5", 0x15, True, True, True),
        ),
    ),
    (
        "BPC2-p5",
        Bpc2Action,
        _COMMON_ROWS
        + (
            ("CONTROL1", 0x10, True, True, True),
            ("CONTROL2", 0x11, True, True, True),
            ("CONTROL3", 0x12, True, True, True),
            ("CONTROL4", 0x13, True, True, True),
        ),
    ),
    (
        "CSM2-BPC2-p2",
        Bpc2Action,
        _COMMON_ROWS
        + (
            ("CONTROL1", 0x10, True, True, True),
            ("CONTROL2", 0x11, True, True, True),
            ("CONTROL3", 0x12, True, True, True),
            ("CONTROL4", 0x13, True, True, True),
        ),
    ),
    (
        "CSM2-STM2-p3",
        Stm2Action,
        _COMMON_ROWS + (("CONTROL1", 0x10, True, False, True),),
    ),
    (
        "SensorTrack-p5",
        IrdaAction,
        _COMMON_ROWS
        + (
            ("DATA", 0x10, False, False, True),
            ("SEQUENCE", 0x11, True, True, True),
            ("RECORD", 0x12, True, True, True),
            ("DIAG_DATA", 0x13, True, True, True),
        ),
    ),
    ("SER2-p4", Ser2Action, _COMMON_ROWS),
    (
        "STM2-p6",
        Stm2Action,
        _COMMON_ROWS + (("CONTROL1", 0x10, True, False, True),),
    ),
    (
        "Wi-Fi-p4",
        WiFiAction,
        _COMMON_ROWS
        + (
            ("CONNECT", 0x10, True, False, True),
            ("IP", 0x11, True, False, True),
            ("RESPBCASTS", 0x12, True, True, True),
            ("UNLOCK", 0x13, False, True, True),
            ("PASSCODE", 0x14, True, True, True),
        ),
    ),
)

_ACTION_CASES = [
    pytest.param(action_enum[name], code, get, set_, response, id=f"{source}-{name}")
    for source, action_enum, rows in _ACTION_TABLES
    for name, code, get, set_, response in rows
]


@pytest.mark.parametrize("action, code, get, set_, response", _ACTION_CASES)
def test_module_action_matches_specification_table(
    action: PdiAction, code: int, get: bool, set_: bool, response: bool
) -> None:
    """Keep action numbers and allowed operation flags tied to the source rows."""
    assert action.bits == code
    assert action.as_bytes == bytes([code])
    assert action.is_gettable is get
    assert action.is_settable is set_
    assert action.is_responses is response


# Columns: implemented command member, literal byte, Get, Set, Response.
# Wi-Fi PING is a separate operation and has no Get/Set/Response role.
_GENERAL_COMMANDS = (
    ("ALL_GET", 0x01, True, False, False),
    ("ALL_SET", 0x02, False, True, False),
)
_COMMAND_TABLES = (
    (
        "AMC2-p2",
        _GENERAL_COMMANDS
        + (
            ("AMC2_GET", 0x44, True, False, False),
            ("AMC2_SET", 0x45, False, True, False),
            ("AMC2_RX", 0x46, False, False, True),
        ),
    ),
    (
        "ASC2-p5",
        _GENERAL_COMMANDS
        + (
            ("ASC2_GET", 0x3C, True, False, False),
            ("ASC2_SET", 0x3D, False, True, False),
            ("ASC2_RX", 0x3E, False, False, True),
        ),
    ),
    (
        "BPC2-p5",
        _GENERAL_COMMANDS
        + (
            ("BPC2_GET", 0x40, True, False, False),
            ("BPC2_SET", 0x41, False, True, False),
            ("BPC2_RX", 0x42, False, False, True),
        ),
    ),
    (
        "CSM2-p2",
        _GENERAL_COMMANDS
        + (
            ("BPC2_GET", 0x40, True, False, False),
            ("BPC2_SET", 0x41, False, True, False),
            ("BPC2_RX", 0x42, False, False, True),
            ("STM2_GET", 0x4C, True, False, False),
            ("STM2_SET", 0x4D, False, True, False),
            ("STM2_RX", 0x4E, False, False, True),
        ),
    ),
    (
        "SensorTrack-p5",
        _GENERAL_COMMANDS
        + (
            ("IRDA_GET", 0x30, True, False, False),
            ("IRDA_SET", 0x31, False, True, False),
            ("IRDA_RX", 0x32, False, False, True),
        ),
    ),
    (
        "SER2-p4",
        _GENERAL_COMMANDS
        + (
            ("SER2_GET", 0x38, True, False, False),
            ("SER2_SET", 0x39, False, True, False),
            ("SER2_RX", 0x3A, False, False, True),
        ),
    ),
    (
        "STM2-p6",
        _GENERAL_COMMANDS
        + (
            ("STM2_GET", 0x4C, True, False, False),
            ("STM2_SET", 0x4D, False, True, False),
            ("STM2_RX", 0x4E, False, False, True),
        ),
    ),
    (
        "Wi-Fi-p4",
        _GENERAL_COMMANDS
        + (
            ("WIFI_GET", 0x34, True, False, False),
            ("WIFI_SET", 0x35, False, True, False),
            ("WIFI_RX", 0x36, False, False, True),
            ("WIFI_PING", 0x37, False, False, False),
        ),
    ),
)
_COMMAND_CASES = [
    pytest.param(PdiCommand[name], code, get, set_, response, id=f"{source}-{name}")
    for source, rows in _COMMAND_TABLES
    for name, code, get, set_, response in rows
]


@pytest.mark.parametrize("command, code, get, set_, response", _COMMAND_CASES)
def test_module_command_matches_specification_table(
    command: PdiCommand, code: int, get: bool, set_: bool, response: bool
) -> None:
    """Use command-table rows rather than example packets with known typos."""
    assert command.value == code
    assert command.as_bytes == bytes([code])
    assert command.is_get is get
    assert command.is_set is set_
    assert command.is_receive is response
