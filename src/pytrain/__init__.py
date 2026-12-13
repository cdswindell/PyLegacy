#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

import importlib
import importlib.metadata
import sys
from functools import cache
from importlib.metadata import PackageNotFoundError
from pathlib import Path


from .db.component_state import (
    ComponentState,  # noqa: F401
    RouteState,  # noqa: F401
    SwitchState,  # noqa: F401
)
from .db.accessory_state import AccessoryState  # noqa: F401

from .db.component_state_store import ComponentStateStore  # noqa: F401
from .db.engine_state import EngineState, TrainState  # noqa: F401
from .db.irda_state import IrdaState  # noqa: F401
from .db.sync_state import SyncState  # noqa: F401
from .cli.pytrain import (
    PyTrain,
    PyTrainExitException,  # noqa: F401
    PyTrainExitStatus,  # noqa: F401
)
from .protocol.command_def import CommandDefEnum  # noqa: F401
from .protocol.command_req import CommandReq  # noqa: F401
from .protocol.constants import (
    CommandScope,  # noqa: F401
    CommandSyntax,  # noqa: F401
    ControlType,  # noqa: F401
    PROGRAM_BASE,  # noqa: F401
    PROGRAM_NAME,
)
from .protocol.multibyte.multibyte_constants import (
    TMCC2DcdsCommandEnum,  # noqa: F401
    TMCC2EffectsControl,  # noqa: F401
    TMCC2LightingControl,  # noqa: F401
    TMCC2MaskingControl,  # noqa: F401
    TMCC2R4LCEnum,  # noqa: F401
    TMCC2RailSoundsDialogControl,  # noqa: F401
    TMCC2RailSoundsEffectsControl,  # noqa: F401
    TMCC2EngineCommandEnumEx,  # noqa: F401
    TMCC2VariableEnum,  # noqa: F401
    UnitAssignment,  # noqa: F401
)
from .protocol.sequence.cycle_tone_req import (
    CycleBellToneReq,  # noqa: F401
    CycleHornToneReq,  # noqa: F401
)
from .protocol.sequence.grade_crossing_req import GradeCrossingReq  # noqa: F401
from .protocol.sequence.labor_effect import (
    LaborEffectDownReq,  # noqa: F401
    LaborEffectUpReq,  # noqa: F401
)
from .protocol.sequence.ramp_speed_req import (
    RampSpeedDialogReq,  # noqa: F401
    RampSpeedReq,  # noqa: F401
)
from .protocol.sequence.ramped_speed_req import (
    RampedSpeedDialogReq,  # noqa: F401
    RampedSpeedReq,  # noqa: F401
)
from .protocol.sequence.sequence_constants import SequenceCommandEnum  # noqa: F401
from .protocol.sequence.sequence_req import SequenceReq, SequencedReq  # noqa: F401
from .protocol.sequence.set_speed_req import SetSpeedReq  # noqa: F401
from .protocol.sequence.steward_chatter_req import StewardChatterReq  # noqa: F401
from .protocol.tmcc1.tmcc1_constants import (
    TMCC1AuxCommandEnum,  # noqa: F401
    TMCC1EngineCommandEnum,  # noqa: F401
    TMCC1HaltCommandEnum,  # noqa: F401
    TMCC1RRSpeedsEnum,  # noqa: F401
    TMCC1RouteCommandEnum,  # noqa: F401
    TMCC1SwitchCommandEnum,  # noqa: F401
)
from .protocol.tmcc2.tmcc2_constants import (
    TMCC2EngineCommandEnum,  # noqa: F401
    TMCC2EngineOpsEnum,  # noqa: F401
    TMCC2HaltCommandEnum,  # noqa: F401
    TMCC2RRSpeedsEnum,  # noqa: F401
    TMCC2RouteCommandEnum,  # noqa: F401
)
from .utils.host_info import is_linux  # noqa: F401
from .utils.path_utils import find_dir, find_file  # noqa: F401

PROGRAM_PACKAGE = "pytrain-ogr"
PROGRAM_PACKAGE_NOGPIO = "pytrain-ogr-nogpio"
PROGRAM_PACKAGE_DECK = PROGRAM_PACKAGE_NOGPIO  # Compatibility constant for existing callers.
PROGRAM_PACKAGES = (PROGRAM_PACKAGE, PROGRAM_PACKAGE_DECK)

_LEGACY_GUI_EXPORTS = {
    "Block": (".atc.block", "Block"),
    "BaseWatcher": (".gpio.base_watcher", "BaseWatcher"),
    "Controller": (".gpio.controller", "Controller"),
    "CraneCar": (".gpio.crane_car", "CraneCar"),
    "CulvertLoader": (".gpio.culvert_loader", "CulvertLoader"),
    "CulvertUnloader": (".gpio.culvert_loader", "CulvertUnloader"),
    "EngineController": (".gpio.engine_controller", "EngineController"),
    "EngineStatus": (".gpio.engine_status", "EngineStatus"),
    "GantryCrane": (".gpio.gantry_crane", "GantryCrane"),
    "GpioHandler": (".gpio.gpio_handler", "GpioHandler"),
    "JoyStickHandler": (".gpio.gpio_handler", "JoyStickHandler"),
    "PotHandler": (".gpio.gpio_handler", "PotHandler"),
    "LaunchPad": (".gpio.launch_pad", "LaunchPad"),
    "LaunchStatus": (".gpio.launch_status", "LaunchStatus"),
    "PowerDistrict": (".gpio.power_district", "PowerDistrict"),
    "PowerWatcher": (".gpio.power_watcher", "PowerWatcher"),
    "Route": (".gpio.route", "Route"),
    "SmokeFluidLoader": (".gpio.smoke_fluid_loader", "SmokeFluidLoader"),
    "Switch": (".gpio.switch", "Switch"),
    "SystemAdmin": (".gpio.sys_admin", "SystemAdmin"),
} | {
    "AccessoryGui": (".gui.accessories.accessory_gui", "AccessoryGui"),
    "ConstructionGui": (".gui.accessories.construction_gui", "ConstructionGui"),
    "ControlTowerGui": (".gui.accessories.control_tower_gui", "ControlTowerGui"),
    "CulvertGui": (".gui.accessories.culvert_gui", "CulvertGui"),
    "FireStationGui": (".gui.accessories.fire_station_gui", "FireStationGui"),
    "GasStationGui": (".gui.accessories.gas_station_gui", "GasStationGui"),
    "HobbyShopGui": (".gui.accessories.hobby_shop_gui", "HobbyShopGui"),
    "MilkLoaderGui": (".gui.accessories.milk_loader_gui", "MilkLoaderGui"),
    "PlaygroundGui": (".gui.accessories.playground_gui", "PlaygroundGui"),
    "SmokeFluidLoaderGui": (".gui.accessories.smoke_fluid_loader_gui", "SmokeFluidLoaderGui"),
    "StationGui": (".gui.accessories.station_gui", "StationGui"),
    "AccessoriesGui": (".gui.accessories_gui", "AccessoriesGui"),
    "ComponentStateGui": (".gui.component_state_gui", "ComponentStateGui"),
    "EngineGui": (".gui.controller.engine_gui", "EngineGui"),
    "LaunchGui": (".gui.launch_gui", "LaunchGui"),
    "MotorsGui": (".gui.motors_gui", "MotorsGui"),
    "PowerDistrictsGui": (".gui.power_district_gui", "PowerDistrictsGui"),
    "RoutesGui": (".gui.routes_gui", "RoutesGui"),
    "SwitchesGui": (".gui.switches_gui", "SwitchesGui"),
    "SystemsGui": (".gui.systems_gui", "SystemsGui"),
    "WideComponentStateGui": (".gui.wide_component_state_gui", "WideComponentStateGui"),
}


def __getattr__(name: str):
    selection_exports = {
        "CabSelection": (".selection", "CabSelection"),
        "CabSelectionMonitor": (".selection", "CabSelectionMonitor"),
        "cab_selection": (".selection", "cab_selection"),
    }
    legacy_gui = selection_exports.get(name) or _LEGACY_GUI_EXPORTS.get(name)
    if legacy_gui is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute_name = legacy_gui
    value = getattr(importlib.import_module(module_name, __name__), attribute_name)
    globals()[name] = value
    return value


def main(args: list[str] | None = None) -> int:
    if args is None:
        args = sys.argv[1:]
    try:
        PyTrain(args)
        return 0
    except Exception as e:
        sys.exit(f"{PROGRAM_NAME}: error: {e}\n")


def source_root() -> Path | None:
    """Locate the source tree containing the imported package, regardless of cwd."""
    package_dir = Path(__file__).resolve().parent
    root = package_dir.parent.parent
    if package_dir == root / "src" / "pytrain" and (root / "pyproject.toml").is_file():
        return root
    return None


def installed_package() -> str | None:
    #
    # which of the PyTrain distributions are we running from, if any? this is what
    # tells a Steam Deck install to update itself rather than the Pi package...
    #
    if source_root() is not None:
        return None
    for package in PROGRAM_PACKAGES:
        try:
            importlib.metadata.version(package)
            return package
        except PackageNotFoundError:
            continue
    return None


def is_package() -> bool:
    return installed_package() is not None


@cache
def get_version() -> str:
    """Resolve the version of the imported code on first use."""
    root = source_root()
    if root is not None and (root / ".git").exists():
        # A checkout's live version takes priority over stale build files or metadata.
        # Git worktrees use a .git file rather than a directory.
        from setuptools_scm import get_version as get_git_version

        version = get_git_version(root=str(root), version_scheme="only-version")
    else:
        # Builds and source exports carry the version of the code actually imported.
        from ._version import version

    v_parts = version.split("+", 1)
    version = v_parts[0] + ("" if len(v_parts) == 1 else "+")
    version = version if version.startswith("v") else f"v{version}"
    version = version.replace(".post0", "")
    return version


def get_version_tuple() -> tuple[int, int, int]:
    version = get_version().replace("v", "")
    if "+" in version:
        version = version[: version.find("+")]
    version = version.split(".")
    if len(version) < 3:
        raise ValueError(f"Invalid PyTrain version: expected major.minor.patch, got {get_version()!r}")
    try:
        return int(version[0]), int(version[1]), int(version[2])
    except ValueError as exc:
        raise ValueError(f"Invalid PyTrain version components: {get_version()!r}") from exc


def get_version_bytes() -> bytes:
    version = get_version_tuple()
    ver_bytes = bytes()
    for v in version:
        ver_bytes += v.to_bytes(1, "big")
    return ver_bytes


SMOKE_LEVEL_MAP = {
    0: TMCC2EffectsControl.SMOKE_OFF,
    1: TMCC2EffectsControl.SMOKE_LOW,
    2: TMCC2EffectsControl.SMOKE_MEDIUM,
    3: TMCC2EffectsControl.SMOKE_HIGH,
}


# Generated legacy buttons files use wildcard imports; retain the historical API
# while allowing ordinary core imports to leave GUI and hardware modules unloaded.
__all__ = sorted({name for name in globals() if not name.startswith("_")} | set(_LEGACY_GUI_EXPORTS))
