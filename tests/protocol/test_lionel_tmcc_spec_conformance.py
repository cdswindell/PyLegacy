"""Independent field fixtures from Lionel Legacy protocol revision 1.22, pages 4-18.

Expected command fields are transcribed from the specification, not read back
from the implementation's enum definitions. No requests are transmitted.
"""

import pytest

from src.pytrain.protocol.command_req import CommandReq
from src.pytrain.protocol.constants import CommandScope
from src.pytrain.protocol.multibyte.multibyte_constants import (
    TMCC2EffectsControl,
    TMCC2LightingControl,
    TMCC2MaskingControl,
    TMCC2RailSoundsDialogControl,
    TMCC2RailSoundsEffectsControl,
)
from src.pytrain.protocol.tmcc1.tmcc1_constants import (
    TMCC1CommandIdentifier,
    TMCC1EngineCommandEnum,
    TMCC1HaltCommandEnum,
)
from src.pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum

# Revision 1.22, page 5: seven-bit command fields for engine/train operations.
TMCC1_FIELDS = [
    ("FORWARD_DIRECTION", 0, 0x00),
    ("TOGGLE_DIRECTION", 0, 0x01),
    ("REVERSE_DIRECTION", 0, 0x03),
    ("BOOST_SPEED", 0, 0x04),
    ("FRONT_COUPLER", 0, 0x05),
    ("REAR_COUPLER", 0, 0x06),
    ("BRAKE_SPEED", 0, 0x07),
    ("AUX1_OFF", 0, 0x08),
    ("AUX1_OPTION_ONE", 0, 0x09),
    ("AUX1_OPTION_TWO", 0, 0x0A),
    ("AUX1_ON", 0, 0x0B),
    ("AUX2_OFF", 0, 0x0C),
    ("AUX2_OPTION_ONE", 0, 0x0D),
    ("AUX2_OPTION_TWO", 0, 0x0E),
    ("AUX2_ON", 0, 0x0F),
    ("NUMERIC", 9, 0x19),
    ("BLOW_HORN_ONE", 0, 0x1C),
    ("RING_BELL", 0, 0x1D),
    ("LET_OFF", 0, 0x1E),
    ("BLOW_HORN_TWO", 0, 0x1F),
    ("SINGLE_FORWARD", 0, 0x20),
    ("HEAD_FORWARD", 0, 0x21),
    ("MIDDLE_FORWARD", 0, 0x22),
    ("REAR_FORWARD", 0, 0x23),
    ("SINGLE_REVERSE", 0, 0x24),
    ("HEAD_REVERSE", 0, 0x25),
    ("MIDDLE_REVERSE", 0, 0x26),
    ("REAR_REVERSE", 0, 0x27),
    ("MOMENTUM_LOW", 0, 0x28),
    ("MOMENTUM_MEDIUM", 0, 0x29),
    ("MOMENTUM_HIGH", 0, 0x2A),
    ("SET_ADDRESS", 0, 0x2B),
    ("CLEAR_CONSIST", 0, 0x2C),
    ("ASSIGN_TRAIN", 9, 0x39),
    ("ABSOLUTE_SPEED", 0, 0x60),
    ("ABSOLUTE_SPEED", 31, 0x7F),
    ("RELATIVE_SPEED", -5, 0x40),
    ("RELATIVE_SPEED", 0, 0x45),
    ("RELATIVE_SPEED", 5, 0x4A),
]

# Revision 1.22, pages 8-9: nine-bit command fields, including data endpoints.
TMCC2_FIELDS = [
    ("ABSOLUTE_SPEED", 0, 0x000),
    ("ABSOLUTE_SPEED", 199, 0x0C7),
    ("MOMENTUM", 7, 0x0CF),
    ("BRAKE_LEVEL", 7, 0x0E7),
    ("BOOST_LEVEL", 7, 0x0EF),
    ("TRAIN_BRAKE", 7, 0x0F7),
    ("STALL", 0, 0x0F8),
    ("STOP_IMMEDIATE", 0, 0x0FB),
    ("FORWARD_DIRECTION", 0, 0x100),
    ("TOGGLE_DIRECTION", 0, 0x101),
    ("REVERSE_DIRECTION", 0, 0x103),
    ("BOOST_SPEED", 0, 0x104),
    ("FRONT_COUPLER", 0, 0x105),
    ("REAR_COUPLER", 0, 0x106),
    ("BRAKE_SPEED", 0, 0x107),
    ("AUX1_OFF", 0, 0x108),
    ("AUX1_OPTION_ONE", 0, 0x109),
    ("AUX1_OPTION_TWO", 0, 0x10A),
    ("AUX1_ON", 0, 0x10B),
    ("AUX2_OFF", 0, 0x10C),
    ("AUX2_OPTION_ONE", 0, 0x10D),
    ("AUX2_OPTION_TWO", 0, 0x10E),
    ("AUX2_ON", 0, 0x10F),
    ("NUMERIC", 9, 0x119),
    ("BLOW_HORN_ONE", 0, 0x11C),
    ("RING_BELL", 0, 0x11D),
    ("BLOW_HORN_TWO", 0, 0x11F),
    ("SINGLE_FORWARD", 0, 0x120),
    ("SINGLE_REVERSE", 0, 0x121),
    ("HEAD_FORWARD", 0, 0x122),
    ("HEAD_REVERSE", 0, 0x123),
    ("MIDDLE_FORWARD", 0, 0x124),
    ("MIDDLE_REVERSE", 0, 0x125),
    ("REAR_FORWARD", 0, 0x126),
    ("REAR_REVERSE", 0, 0x127),
    ("MOMENTUM_LOW", 0, 0x128),
    ("MOMENTUM_MEDIUM", 0, 0x129),
    ("MOMENTUM_HIGH", 0, 0x12A),
    ("SET_ADDRESS", 0, 0x12B),
    ("CLEAR_CONSIST", 0, 0x12C),
    ("REFUELLING", 0, 0x12D),
    ("RELATIVE_SPEED", -5, 0x140),
    ("RELATIVE_SPEED", 0, 0x145),
    ("RELATIVE_SPEED", 5, 0x14A),
    ("DIESEL_RPM", 7, 0x1A7),
    ("WATER_INJECTOR", 0, 0x1A8),
    ("SYSTEM_HALT", 0, 0x1AB),
    ("BELL_SLIDER_POSITION", 2, 0x1B2),
    ("BELL_SLIDER_POSITION", 5, 0x1B5),
    ("ENGINE_LABOR", 31, 0x1DF),
    ("QUILLING_HORN", 15, 0x1EF),
    ("BELL_ONE_SHOT_DING", 3, 0x1F3),
    ("BELL_OFF", 0, 0x1F4),
    ("BELL_ON", 0, 0x1F5),
    ("BRAKE_SQUEAL", 0, 0x1F6),
    ("AUGER", 0, 0x1F7),
    ("BRAKE_AIR_RELEASE", 0, 0x1F8),
    ("LET_OFF", 0, 0x1F9),
    ("LET_OFF_LONG", 0, 0x1FA),
    ("START_UP_DELAYED", 0, 0x1FB),
    ("START_UP_IMMEDIATE", 0, 0x1FC),
    ("SHUTDOWN_DELAYED_NOP", 0, 0x1FD),
    ("SHUTDOWN_IMMEDIATE", 0, 0x1FE),
]


@pytest.mark.parametrize("name,data,field", TMCC1_FIELDS)
@pytest.mark.parametrize("scope,address_field", [(CommandScope.ENGINE, 0x0080), (CommandScope.TRAIN, 0xC880)])
def test_tmcc1_revision_122_fields(name, data, field, scope, address_field):
    request = CommandReq.build(TMCC1EngineCommandEnum[name], 1, data, scope)
    assert request.as_bytes == b"\xfe" + (address_field | field).to_bytes(2, "big")


@pytest.mark.parametrize("name,data,field", TMCC2_FIELDS)
@pytest.mark.parametrize("scope,prefix", [(CommandScope.ENGINE, b"\xf8"), (CommandScope.TRAIN, b"\xf9")])
def test_legacy_revision_122_fields(name, data, field, scope, prefix):
    request = CommandReq.build(TMCC2EngineCommandEnum[name], 1, data, scope)
    assert request.as_bytes == prefix + (0x0200 | field).to_bytes(2, "big")


def test_revision_122_worked_cab_light_example():
    # Page 11 prints all nine bytes, including the checksum, explicitly.
    request = CommandReq.build(TMCC2LightingControl.CAB_AUTO, 1)
    assert request.as_bytes == bytes.fromhex("f8 03 7d fb 02 f2 fb 02 89")


def test_tmcc1_revision_122_halt_bytes():
    # Page 6 defines the non-addressed system halt as sixteen one bits.
    assert CommandReq.build(TMCC1HaltCommandEnum.HALT).as_bytes == bytes.fromhex("fe ff ff")


def test_tmcc1_halt_identifier_is_system_scope():
    # Pages 4 and 6 distinguish system halt from route-address packets.
    assert TMCC1CommandIdentifier.classify(bytes.fromhex("ff ff")) == CommandScope.SYSTEM


# Pages 12-18: fixed three-word parameter commands. Literal indexes and data
# bytes below come from the published bit tables. Page 11 defines the address
# repetition, engine/train bit, and one's-complement checksum rule.
PARAMETER_FIELDS = [
    # TMCC2RailSoundsDialogControl: 71 documented implemented rows.
    (TMCC2RailSoundsDialogControl.CONVENTIONAL_SHUTDOWN, 0x72, 0x01),
    (TMCC2RailSoundsDialogControl.SCENE_TWO, 0x72, 0x02),
    (TMCC2RailSoundsDialogControl.SCENE_SEVEN, 0x72, 0x03),
    (TMCC2RailSoundsDialogControl.SCENE_FIVE, 0x72, 0x04),
    (TMCC2RailSoundsDialogControl.SHORT_HORN, 0x72, 0x05),
    (TMCC2RailSoundsDialogControl.TOWER_STARTUP, 0x72, 0x06),
    (TMCC2RailSoundsDialogControl.ENGINEER_DEPARTURE_DENIED, 0x72, 0x07),
    (TMCC2RailSoundsDialogControl.ENGINEER_DEPARTURE_GRANTED, 0x72, 0x08),
    (TMCC2RailSoundsDialogControl.ENGINEER_DEPARTED, 0x72, 0x09),
    (TMCC2RailSoundsDialogControl.ENGINEER_ALL_CLEAR, 0x72, 0x0A),
    (TMCC2RailSoundsDialogControl.TOWER_SPEED_STOP_HOLD, 0x72, 0x0B),
    (TMCC2RailSoundsDialogControl.TOWER_SPEED_RESTRICTED, 0x72, 0x0C),
    (TMCC2RailSoundsDialogControl.TOWER_SPEED_SLOW, 0x72, 0x0D),
    (TMCC2RailSoundsDialogControl.TOWER_SPEED_MEDIUM, 0x72, 0x0E),
    (TMCC2RailSoundsDialogControl.TOWER_SPEED_LIMITED, 0x72, 0x0F),
    (TMCC2RailSoundsDialogControl.TOWER_SPEED_NORMAL, 0x72, 0x10),
    (TMCC2RailSoundsDialogControl.TOWER_SPEED_HIGHBALL, 0x72, 0x11),
    (TMCC2RailSoundsDialogControl.ENGINEER_ARRIVING, 0x72, 0x12),
    (TMCC2RailSoundsDialogControl.ENGINEER_ARRIVED, 0x72, 0x13),
    (TMCC2RailSoundsDialogControl.ENGINEER_SHUTDOWN, 0x72, 0x14),
    (TMCC2RailSoundsDialogControl.ENGINEER_ID, 0x72, 0x15),
    (TMCC2RailSoundsDialogControl.ENGINEER_ACK, 0x72, 0x16),
    (TMCC2RailSoundsDialogControl.ENGINEER_SPEED_STOP_HOLD, 0x72, 0x17),
    (TMCC2RailSoundsDialogControl.ENGINEER_SPEED_RESTRICTED, 0x72, 0x18),
    (TMCC2RailSoundsDialogControl.ENGINEER_SPEED_SLOW, 0x72, 0x19),
    (TMCC2RailSoundsDialogControl.ENGINEER_SPEED_MEDIUM, 0x72, 0x1A),
    (TMCC2RailSoundsDialogControl.ENGINEER_SPEED_LIMITED, 0x72, 0x1B),
    (TMCC2RailSoundsDialogControl.ENGINEER_SPEED_NORMAL, 0x72, 0x1C),
    (TMCC2RailSoundsDialogControl.ENGINEER_SPEED_HIGHBALL, 0x72, 0x1D),
    (TMCC2RailSoundsDialogControl.ENGINEER_CONTEXT_DEPENDENT, 0x72, 0x1E),
    (TMCC2RailSoundsDialogControl.EMERGENCY_CONTEXT_DEPENDENT, 0x72, 0x1F),
    (TMCC2RailSoundsDialogControl.TOWER_CONTEXT_DEPENDENT, 0x72, 0x20),
    (TMCC2RailSoundsDialogControl.TOWER_DEPARTURE_DENIED, 0x72, 0x22),
    (TMCC2RailSoundsDialogControl.TOWER_DEPARTURE_GRANTED, 0x72, 0x23),
    (TMCC2RailSoundsDialogControl.TOWER_DEPARTED, 0x72, 0x24),
    (TMCC2RailSoundsDialogControl.TOWER_ALL_CLEAR, 0x72, 0x25),
    (TMCC2RailSoundsDialogControl.TOWER_ARRIVING, 0x72, 0x2D),
    (TMCC2RailSoundsDialogControl.TOWER_ARRIVED, 0x72, 0x2E),
    (TMCC2RailSoundsDialogControl.TOWER_SHUTDOWN, 0x72, 0x2F),
    (TMCC2RailSoundsDialogControl.ENGINEER_ACK_STAND_BY, 0x72, 0x31),
    (TMCC2RailSoundsDialogControl.ENGINEER_ACK_CLEARED, 0x72, 0x32),
    (TMCC2RailSoundsDialogControl.ENGINEER_ACK_CLEAR_AHEAD, 0x72, 0x33),
    (TMCC2RailSoundsDialogControl.ENGINEER_ACK_CLEAR_INBOUND, 0x72, 0x34),
    (TMCC2RailSoundsDialogControl.ENGINEER_ACK_WELCOME_BACK, 0x72, 0x35),
    (TMCC2RailSoundsDialogControl.ENGINEER_ACK_ID, 0x72, 0x36),
    (TMCC2RailSoundsDialogControl.ENGINEER_FUEL_LEVEL, 0x72, 0x3D),
    (TMCC2RailSoundsDialogControl.ENGINEER_FUEL_REFILLED, 0x72, 0x3E),
    (TMCC2RailSoundsDialogControl.ENGINEER_SPEED, 0x72, 0x3F),
    (TMCC2RailSoundsDialogControl.ENGINEER_WATER_LEVEL, 0x72, 0x40),
    (TMCC2RailSoundsDialogControl.ENGINEER_WATER_REFILLED, 0x72, 0x41),
    (TMCC2RailSoundsDialogControl.SEQUENCE_OFF, 0x72, 0x50),
    (TMCC2RailSoundsDialogControl.SEQUENCE_ON, 0x72, 0x51),
    (TMCC2RailSoundsDialogControl.SEQUENCE_CLEAR, 0x72, 0x52),
    (TMCC2RailSoundsDialogControl.SEQUENCE_DEPARTED, 0x72, 0x53),
    (TMCC2RailSoundsDialogControl.SEQUENCE_TRANSIT, 0x72, 0x54),
    (TMCC2RailSoundsDialogControl.SEQUENCE_MAX_SPEED, 0x72, 0x55),
    (TMCC2RailSoundsDialogControl.CONDUCTOR_NEXT_STOP, 0x72, 0x68),
    (TMCC2RailSoundsDialogControl.CONDUCTOR_WATCH_YOUR_STEP, 0x72, 0x69),
    (TMCC2RailSoundsDialogControl.CONDUCTOR_ALL_ABOARD, 0x72, 0x6A),
    (TMCC2RailSoundsDialogControl.CONDUCTOR_TICKETS_PLEASE, 0x72, 0x6B),
    (TMCC2RailSoundsDialogControl.CONDUCTOR_PREMATURE_STOP, 0x72, 0x6C),
    (TMCC2RailSoundsDialogControl.STEWARD_WELCOME_ABOARD, 0x72, 0x6D),
    (TMCC2RailSoundsDialogControl.STEWARD_FIRST_SEATING, 0x72, 0x6E),
    (TMCC2RailSoundsDialogControl.STEWARD_SECOND_SEATING, 0x72, 0x6F),
    (TMCC2RailSoundsDialogControl.STEWARD_LOUNGE_CAR_OPEN, 0x72, 0x70),
    (TMCC2RailSoundsDialogControl.STATION_ARRIVING, 0x72, 0x71),
    (TMCC2RailSoundsDialogControl.STATION_ARRIVED, 0x72, 0x72),
    (TMCC2RailSoundsDialogControl.STATION_BOARDING, 0x72, 0x73),
    (TMCC2RailSoundsDialogControl.STATION_DEPARTING, 0x72, 0x74),
    (TMCC2RailSoundsDialogControl.PASSENGER_CAR_STARTUP, 0x72, 0x75),
    (TMCC2RailSoundsDialogControl.PASSENGER_CAR_SHUTDOWN, 0x72, 0x76),
    # TMCC2RailSoundsEffectsControl: 18 documented implemented rows.
    (TMCC2RailSoundsEffectsControl.PRIME_OFF, 0x74, 0x10),
    (TMCC2RailSoundsEffectsControl.PRIME_ON, 0x74, 0x11),
    (TMCC2RailSoundsEffectsControl.VOLUME_DOWN_RS, 0x74, 0x12),
    (TMCC2RailSoundsEffectsControl.VOLUME_UP_RS, 0x74, 0x13),
    (TMCC2RailSoundsEffectsControl.BLEND_DOWN, 0x74, 0x14),
    (TMCC2RailSoundsEffectsControl.BLEND_UP, 0x74, 0x15),
    (TMCC2RailSoundsEffectsControl.CYLINDER_OFF, 0x74, 0x20),
    (TMCC2RailSoundsEffectsControl.CYLINDER_ON, 0x74, 0x21),
    (TMCC2RailSoundsEffectsControl.STANDBY_BELL, 0x74, 0x23),
    (TMCC2RailSoundsEffectsControl.STANDBY_DISABLE, 0x74, 0x24),
    (TMCC2RailSoundsEffectsControl.STANDBY_ENABLE, 0x74, 0x25),
    (TMCC2RailSoundsEffectsControl.COUPLER_COMPRESS, 0x74, 0x26),
    (TMCC2RailSoundsEffectsControl.COUPLER_STRETCH, 0x74, 0x27),
    (TMCC2RailSoundsEffectsControl.MAIN_BREAKER, 0x74, 0x28),
    (TMCC2RailSoundsEffectsControl.CAB_BREAKER, 0x74, 0x29),
    (TMCC2RailSoundsEffectsControl.WORK_BREAKER, 0x74, 0x2A),
    (TMCC2RailSoundsEffectsControl.SEQUENCE_CONTROL_OFF, 0x74, 0x2C),
    (TMCC2RailSoundsEffectsControl.SEQUENCE_CONTROL_ON, 0x74, 0x2D),
    # TMCC2MaskingControl: 18 documented implemented rows.
    (TMCC2MaskingControl.NC_NC, 0x76, 0x00),
    (TMCC2MaskingControl.ALWAYS_NC, 0x76, 0x01),
    (TMCC2MaskingControl.NEVER_NC, 0x76, 0x02),
    (TMCC2MaskingControl.DEFAULT_NC, 0x76, 0x03),
    (TMCC2MaskingControl.NC_ALWAYS, 0x76, 0x04),
    (TMCC2MaskingControl.ALWAYS_ALWAYS, 0x76, 0x05),
    (TMCC2MaskingControl.NEVER_ALWAYS, 0x76, 0x06),
    (TMCC2MaskingControl.DEFAULT_ALWAYS, 0x76, 0x07),
    (TMCC2MaskingControl.NC_NEVER, 0x76, 0x08),
    (TMCC2MaskingControl.ALWAYS_NEVER, 0x76, 0x09),
    (TMCC2MaskingControl.NEVER_NEVER, 0x76, 0x0A),
    (TMCC2MaskingControl.DEFAULT_NEVER, 0x76, 0x0B),
    (TMCC2MaskingControl.NC_DEFAULT, 0x76, 0x0C),
    (TMCC2MaskingControl.PLAY_DEFAULT, 0x76, 0x0D),
    (TMCC2MaskingControl.NEVER_DEFAULT, 0x76, 0x0E),
    (TMCC2MaskingControl.DEFAULT_DEFAULT, 0x76, 0x0F),
    (TMCC2MaskingControl.BRAKE_SQUEAL_DISABLE, 0x76, 0x20),
    (TMCC2MaskingControl.BRAKE_SQUEAL_ENABLE, 0x76, 0x21),
    # TMCC2EffectsControl: 20 documented implemented rows.
    (TMCC2EffectsControl.SMOKE_OFF, 0x7C, 0x00),
    (TMCC2EffectsControl.SMOKE_LOW, 0x7C, 0x01),
    (TMCC2EffectsControl.SMOKE_MEDIUM, 0x7C, 0x02),
    (TMCC2EffectsControl.SMOKE_HIGH, 0x7C, 0x03),
    (TMCC2EffectsControl.PANTO_FRONT_UP_CAB2, 0x7C, 0x10),
    (TMCC2EffectsControl.PANTO_FRONT_DOWN_CAB2, 0x7C, 0x11),
    (TMCC2EffectsControl.PANTO_REAR_UP_CAB2, 0x7C, 0x12),
    (TMCC2EffectsControl.PANTO_REAR_DOWN_CAB2, 0x7C, 0x13),
    (TMCC2EffectsControl.STOCK_OPTION_ONE_ON, 0x7C, 0x30),
    (TMCC2EffectsControl.STOCK_OPTION_ONE_OFF, 0x7C, 0x31),
    (TMCC2EffectsControl.STOCK_OPTION_TWO_ON, 0x7C, 0x32),
    (TMCC2EffectsControl.STOCK_OPTION_TWO_OFF, 0x7C, 0x33),
    (TMCC2EffectsControl.STOCK_LOAD, 0x7C, 0x34),
    (TMCC2EffectsControl.STOCK_UNLOAD, 0x7C, 0x35),
    (TMCC2EffectsControl.STOCK_FRED_ON, 0x7C, 0x36),
    (TMCC2EffectsControl.STOCK_FRED_OFF, 0x7C, 0x37),
    (TMCC2EffectsControl.STOCK_WHEEL_ON, 0x7C, 0x38),
    (TMCC2EffectsControl.STOCK_WHEEL_OFF, 0x7C, 0x39),
    (TMCC2EffectsControl.STOCK_GAME_ON, 0x7C, 0x3A),
    (TMCC2EffectsControl.STOCK_GAME_OFF, 0x7C, 0x3B),
    # TMCC2LightingControl: 30 documented implemented rows.
    (TMCC2LightingControl.DOGHOUSE_OFF, 0x7D, 0xA0),
    (TMCC2LightingControl.DOGHOUSE_ON, 0x7D, 0xA1),
    (TMCC2LightingControl.HAZARD_OFF, 0x7D, 0xB0),
    (TMCC2LightingControl.HAZARD_ON, 0x7D, 0xB1),
    (TMCC2LightingControl.HAZARD_AUTO, 0x7D, 0xB2),
    (TMCC2LightingControl.DITCH_OFF, 0x7D, 0xC0),
    (TMCC2LightingControl.DITCH_OFF_PULSE_ON_WITH_HORN, 0x7D, 0xC1),
    (TMCC2LightingControl.DITCH_ON_PULSE_OFF_WITH_HORN, 0x7D, 0xC2),
    (TMCC2LightingControl.DITCH_ON, 0x7D, 0xC3),
    (TMCC2LightingControl.LOCO_MARKER_OFF, 0x7D, 0xC8),
    (TMCC2LightingControl.LOCO_MARKER_ON, 0x7D, 0xC9),
    (TMCC2LightingControl.TENDER_MARKER_OFF, 0x7D, 0xCC),
    (TMCC2LightingControl.TENDER_MARKER_ON, 0x7D, 0xCD),
    (TMCC2LightingControl.GROUND_OFF, 0x7D, 0xD0),
    (TMCC2LightingControl.GROUND_ON, 0x7D, 0xD1),
    (TMCC2LightingControl.GROUND_AUTO, 0x7D, 0xD2),
    (TMCC2LightingControl.STROBE_LIGHT_OFF, 0x7D, 0xE0),
    (TMCC2LightingControl.STROBE_LIGHT_ON, 0x7D, 0xE1),
    (TMCC2LightingControl.STROBE_LIGHT_ON_DOUBLE, 0x7D, 0xE2),
    (TMCC2LightingControl.MARS_OFF, 0x7D, 0xE8),
    (TMCC2LightingControl.MARS_ON, 0x7D, 0xE9),
    (TMCC2LightingControl.CAB_OFF, 0x7D, 0xF0),
    (TMCC2LightingControl.CAB_ON, 0x7D, 0xF1),
    (TMCC2LightingControl.CAB_AUTO, 0x7D, 0xF2),
    (TMCC2LightingControl.RULE_17_OFF, 0x7D, 0xF4),
    (TMCC2LightingControl.RULE_17_AUTO, 0x7D, 0xF5),
    (TMCC2LightingControl.RULE_17_ON, 0x7D, 0xF6),
    (TMCC2LightingControl.CAR_OFF, 0x7D, 0xF8),
    (TMCC2LightingControl.CAR_ON, 0x7D, 0xF9),
    (TMCC2LightingControl.CAR_AUTO, 0x7D, 0xFA),
]


@pytest.mark.parametrize("command,index,parameter", PARAMETER_FIELDS)
@pytest.mark.parametrize(
    "scope,prefix,repeated_address",
    [(CommandScope.ENGINE, 0xF8, 0x02), (CommandScope.TRAIN, 0xF9, 0x03)],
)
def test_parameter_tables_match_published_fields(command, index, parameter, scope, prefix, repeated_address):
    """Compare all nine bytes, including scope and independently computed checksum."""
    # Address 1 in word one occupies bits 15..9; bit 8 marks parameter format.
    checksum = (~(0x03 + index + repeated_address * 2 + parameter)) & 0xFF
    expected = bytes([prefix, 0x03, index, 0xFB, repeated_address, parameter, 0xFB, repeated_address, checksum])
    assert CommandReq.build(command, address=1, scope=scope).as_bytes == expected
