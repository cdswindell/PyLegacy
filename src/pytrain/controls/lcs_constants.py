"""Shared LCS command timing, scope labels, and Sensor Track choices."""

from ..protocol.constants import CommandScope


PRESS_DELAY = 0.35

VERIFY_DELAY = 1.0

READBACK_TIMEOUT_MSEC = 5000

VERIFY_POLL_DELAY = 1.0

SCOPE_LABEL: dict[CommandScope, str] = {
    CommandScope.ACC: "ACC",
    CommandScope.SWITCH: "SW",
    CommandScope.TRAIN: "TR",
    CommandScope.ENGINE: "ENG",
}

SENSOR_TRACK_OPTS = [
    ["No Action", 0],
    ["Sound Horn R➟L/None L➟R", 1],
    ["None R➟L/Sound Horn L➟R", 2],
    ["10 sec Bell R➟L/None L➟R", 3],
    ["None R➟L/10 sec Bell L➟R", 4],
    ["Begin Run R➟L/End Run L➟R", 5],
    ["End Run R➟L/Begin Run L➟R", 6],
    ["Go Slow R➟L/Go Normal L➟R", 7],
    ["Go Normal R➟L/Go Slow L➟R", 8],
    ["Recorded Sequence", 9],
]
