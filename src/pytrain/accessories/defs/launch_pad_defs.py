"""Launch Pad metadata shared by configuration tools and GUI toolkits."""

from ..accessory_registry import (
    AccessoryRegistry,
    AccessoryTypeSpec,
    AddressFieldSpec,
    OperationSpec,
    PortBehavior,
    VariantSpec,
)
from ..accessory_type import AccessoryType
from ...protocol.constants import CommandScope
from ...protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum as Engine


def register_launch_pad(registry: AccessoryRegistry) -> None:
    registry.register(
        AccessoryTypeSpec(
            type=AccessoryType.LAUNCH_PAD,
            display_name="Launch Pad",
            presentation="launch_pad",
            address_scope=CommandScope.ENGINE,
            default_tmcc_id=39,
            optional_addresses=(AddressFieldSpec("track_id", "Track power", CommandScope.ACC),),
            variants=(VariantSpec("launch_pad", "Launch Pad", "Launch Pad", "launch.jpg", default=True),),
            operations=(
                OperationSpec(
                    "power",
                    "Power",
                    PortBehavior.COMMAND,
                    command_on=Engine.START_UP_IMMEDIATE,
                    command_off=Engine.SHUTDOWN_IMMEDIATE,
                ),
                OperationSpec("launch", "Launch", PortBehavior.COMMAND, command=Engine.AUX1_OPTION_ONE),
                OperationSpec("abort", "Abort", PortBehavior.COMMAND, command=Engine.RESET_ONLY),
                OperationSpec(
                    "lights", "Lights", PortBehavior.COMMAND, command_on=Engine.AUX2_ON, command_off=Engine.AUX2_OFF
                ),
                OperationSpec("siren", "Siren", PortBehavior.COMMAND, command=Engine.BLOW_HORN_ONE),
                OperationSpec("klaxon", "Klaxon", PortBehavior.COMMAND, command=Engine.RING_BELL),
                OperationSpec("left", "Retract gantry", PortBehavior.COMMAND, command=Engine.NUMERIC, command_data=6),
                OperationSpec("right", "Extend gantry", PortBehavior.COMMAND, command=Engine.NUMERIC, command_data=3),
                OperationSpec("engineer", "Engineer", PortBehavior.COMMAND, command=Engine.NUMERIC, command_data=2),
                OperationSpec("tower", "Tower", PortBehavior.COMMAND, command=Engine.NUMERIC, command_data=7),
            ),
        )
    )
