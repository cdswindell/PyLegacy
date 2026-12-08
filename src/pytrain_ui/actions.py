"""Toolkit-neutral description of cab actions exposed by presentation layers."""

from __future__ import annotations

from dataclasses import dataclass, field

from .capabilities import operation_tag_applies
from .equipment_actions import EQUIPMENT_ACTIONS, EquipmentAction


CAB1_THROTTLE_REPEAT_MS = 100
CAB1_STEP_TAP_GAP_MS = 750
CAB1_STEP_HOLD_MS = 150
CAB1_FEEDBACK_TIMEOUT_MS = 350
CRANE_BOOST_BRAKE_REPEAT_MS = 200


@dataclass(frozen=True, slots=True)
class CabAction:
    key: str
    label: str
    command: str
    icon: str = ""
    scope_tag: str = "e"
    group: str = "operations"
    hold: bool = False
    repeat: bool = False
    repeat_interval_ms: int = 0
    command_kind: str = "engine"
    legacy_only: bool = False
    hold_command: str = ""
    hold_command_kind: str = "engine"
    hold_kind: str = "command"
    hold_target: str = ""
    hold_threshold_ms: int = 1000
    hold_legacy_only: bool = False
    excluded_type_keys: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if self.repeat and self.repeat_interval_ms <= 0:
            raise ValueError(f"Repeating action {self.key!r} requires a positive repeat interval")
        if not self.repeat and self.repeat_interval_ms != 0:
            raise ValueError(f"Non-repeating action {self.key!r} cannot define a repeat interval")
        if self.hold_threshold_ms <= 0:
            raise ValueError(f"Action {self.key!r} requires a positive hold threshold")
        if not self.hold:
            if self.hold_command or self.hold_target or self.hold_legacy_only:
                raise ValueError(f"Action {self.key!r} defines hold behavior but hold is disabled")
            return
        if self.hold_kind == "command":
            if not self.hold_command:
                raise ValueError(f"Hold action {self.key!r} requires a hold command")
        elif self.hold_kind in {"panel", "analog"}:
            if not self.hold_target:
                raise ValueError(f"Hold action {self.key!r} requires a hold target")
        else:
            raise ValueError(f"Action {self.key!r} has unsupported hold kind {self.hold_kind!r}")


def action_applies_to_type(action: CabAction, type_key: str) -> bool:
    return type_key not in action.excluded_type_keys and operation_tag_applies(action.scope_tag, type_key)


def _equipment_action(action: EquipmentAction) -> CabAction:
    return CabAction(
        action.key,
        action.label,
        action.command,
        action.icon,
        action.scope_tag,
        group=action.group,
        hold=bool(action.hold_command),
        repeat=action.repeat_interval_ms > 0,
        repeat_interval_ms=action.repeat_interval_ms,
        command_kind=action.command_kind,
        hold_command=action.hold_command,
    )


CAB_ACTIONS: tuple[CabAction, ...] = (
    CabAction("reset", "Reset", "RESET", scope_tag="*", group="header"),
    CabAction("reset_only", "Reset", "RESET_ONLY", scope_tag="*", group="header"),
    CabAction(
        "bell",
        "Bell",
        "RING_BELL",
        "bell.jpg",
        scope_tag="*",
        group="primary",
        hold=True,
        hold_kind="panel",
        hold_target="bell_horn",
    ),
    CabAction(
        "horn",
        "Horn",
        "BLOW_HORN_ONE",
        "horn.jpg",
        scope_tag="*",
        group="primary",
        hold=True,
        hold_kind="analog",
        hold_target="Horn",
        hold_legacy_only=True,
    ),
    CabAction(
        "brake",
        "Brake",
        "BRAKE_SPEED",
        "brake.jpg",
        scope_tag="*",
        group="primary",
        repeat=True,
        repeat_interval_ms=300,
    ),
    CabAction(
        "boost",
        "Boost",
        "BOOST_SPEED",
        "boost.jpg",
        scope_tag="*",
        group="primary",
        repeat=True,
        repeat_interval_ms=300,
    ),
    CabAction(
        "startup",
        "Start Up",
        "START_UP_IMMEDIATE",
        "on_button.jpg",
        "*",
        hold=True,
        hold_command="START_UP_DELAYED",
        excluded_type_keys=frozenset({"a", "t"}),
    ),
    CabAction(
        "shutdown",
        "Shut Down",
        "SHUTDOWN_IMMEDIATE",
        "off_button.jpg",
        "*",
        hold=True,
        hold_command="SHUTDOWN_DELAYED",
        excluded_type_keys=frozenset({"a", "t"}),
    ),
    CabAction("rear_coupler", "Rear Coupler", "REAR_COUPLER", "rear-coupler.jpg", "cp"),
    CabAction("front_coupler", "Front Coupler", "FRONT_COUPLER", "front-coupler.jpg", "cp"),
    CabAction("smoke_down", "Smoke −", "SMOKE_OFF", "smoke-down.jpg", "sm", command_kind="smoke"),
    CabAction("smoke_up", "Smoke +", "SMOKE_ON", "smoke-up.jpg", "sm", command_kind="smoke"),
    CabAction("volume_down", "Volume −", "VOLUME_DOWN", "vol-down.jpg", "vo"),
    CabAction("volume_up", "Volume +", "VOLUME_UP", "vol-up.jpg", "vo"),
    CabAction("set_address", "Set", "SET_ADDRESS", scope_tag="*", group="speed"),
    CabAction("master_volume_up", "Master Vol +", "VOLUME_UP", "master-up.jpg", "vo", group="speed"),
    CabAction("master_volume_down", "Master Vol −", "VOLUME_DOWN", "master-down.jpg", "vo", group="speed"),
    CabAction("blend_up", "Blend +", "AUX_NUMBER_1", "blend-up.jpg", "blend", group="speed"),
    CabAction("blend_down", "Blend −", "AUX_NUMBER_4", "blend-down.jpg", "blend", group="speed"),
    CabAction("electric_rpm_up", "RPM +", "RPM_UP", "rpm-up.jpg", "l", group="speed"),
    CabAction("electric_rpm_down", "RPM −", "RPM_DOWN", "rpm-down.jpg", "l", group="speed"),
    CabAction(
        "electric_effort_up",
        "Effort +",
        "LABOR_EFFECT_UP",
        "effort-up.jpg",
        "l",
        group="speed",
        command_kind="sequence",
    ),
    CabAction(
        "electric_effort_down",
        "Effort −",
        "LABOR_EFFECT_DOWN",
        "effort-down.jpg",
        "l",
        group="speed",
        command_kind="sequence",
    ),
    CabAction("rpm_down", "RPM −", "RPM_DOWN", "rpm-down.jpg", "d"),
    CabAction("rpm_up", "RPM +", "RPM_UP", "rpm-up.jpg", "d"),
    CabAction(
        "labor_down",
        "Effort −",
        "LABOR_EFFECT_DOWN",
        "effort-down.jpg",
        "e",
        command_kind="sequence",
        legacy_only=True,
    ),
    CabAction(
        "labor_up",
        "Effort +",
        "LABOR_EFFECT_UP",
        "effort-up.jpg",
        "e",
        command_kind="sequence",
        legacy_only=True,
    ),
    CabAction(
        "engineer_chatter",
        "Crew",
        "ENGINEER_CHATTER",
        "walkie_talkie.jpg",
        "e",
        hold=True,
        hold_kind="panel",
        hold_target="crew",
        hold_legacy_only=True,
    ),
    CabAction(
        "tower_chatter",
        "Tower",
        "TOWER_CHATTER",
        "tower.jpg",
        "e",
        hold=True,
        hold_kind="panel",
        hold_target="tower",
        hold_legacy_only=True,
    ),
    CabAction(
        "conductor",
        "Conductor",
        "ENGINEER_CHATTER",
        "conductor.jpg",
        "p",
        hold=True,
        hold_kind="panel",
        hold_target="conductor",
        hold_legacy_only=True,
    ),
    CabAction(
        "station",
        "Station",
        "TOWER_CHATTER",
        "station.jpg",
        "p",
        hold=True,
        hold_kind="panel",
        hold_target="station",
        hold_legacy_only=True,
    ),
    CabAction(
        "steward",
        "Steward",
        "STEWARD_CHATTER",
        "steward.jpg",
        "p",
        command_kind="generic",
        hold=True,
        hold_kind="panel",
        hold_target="steward",
        hold_legacy_only=True,
    ),
    CabAction(
        "pantograph_front_down",
        "Front Down",
        "PANTO_FRONT_DOWN_CAB2",
        "panto-down-f.jpg",
        "l",
        command_kind="effects",
        legacy_only=True,
    ),
    CabAction(
        "pantograph_front_up",
        "Front Up",
        "PANTO_FRONT_UP_CAB2",
        "panto-up-f.jpg",
        "l",
        command_kind="effects",
        legacy_only=True,
    ),
    CabAction(
        "pantograph_rear_down",
        "Rear Down",
        "PANTO_REAR_DOWN_CAB2",
        "panto-down-r.jpg",
        "l",
        command_kind="effects",
        legacy_only=True,
    ),
    CabAction(
        "pantograph_rear_up",
        "Rear Up",
        "PANTO_REAR_UP_CAB2",
        "panto-up-r.jpg",
        "l",
        command_kind="effects",
        legacy_only=True,
    ),
    CabAction("electric_smoke_down", "Smoke −", "SMOKE_OFF", "smoke-down.jpg", "l", command_kind="smoke"),
    CabAction("electric_smoke_up", "Smoke +", "SMOKE_ON", "smoke-up.jpg", "l", command_kind="smoke"),
    CabAction(
        "pantograph_both_down",
        "Panto Down",
        "PANTO_BOTH_DOWN",
        "panto-down-a.jpg",
        "a",
        command_kind="effects",
        legacy_only=True,
    ),
    CabAction(
        "pantograph_both_up",
        "Panto Up",
        "PANTO_BOTH_UP",
        "panto-up-a.jpg",
        "a",
        command_kind="effects",
        legacy_only=True,
    ),
    *(_equipment_action(action) for action in EQUIPMENT_ACTIONS),
    CabAction(
        "sequence",
        "Aux1 · Sequence",
        "AUX1_OPTION_ONE",
        scope_tag="e",
        group="secondary",
        repeat=True,
        repeat_interval_ms=100,
    ),
    CabAction(
        "lights",
        "Aux2 · Lights",
        "AUX2_OPTION_ONE",
        scope_tag="e",
        group="secondary",
        hold=True,
        hold_kind="panel",
        hold_target="lights",
        hold_legacy_only=True,
        excluded_type_keys=frozenset({"a"}),
    ),
    CabAction(
        "more",
        "Aux 3",
        "AUX3_OPTION_ONE",
        scope_tag="e",
        group="secondary",
        excluded_type_keys=frozenset({"a"}),
    ),
    CabAction("momentum_low", "Mom Low", "MOMENTUM_LOW", scope_tag="e", group="tuning"),
    CabAction("momentum_medium", "Mom Med", "MOMENTUM_MEDIUM", scope_tag="e", group="tuning"),
    CabAction("momentum_high", "Mom High", "MOMENTUM_HIGH", scope_tag="e", group="tuning"),
)

CAB_ACTIONS_BY_KEY = {action.key: action for action in CAB_ACTIONS}


def cab_actions(group: str | None = None) -> tuple[CabAction, ...]:
    if group is None:
        return CAB_ACTIONS
    return tuple(action for action in CAB_ACTIONS if action.group == group)


def cab_action(key: str) -> CabAction | None:
    return CAB_ACTIONS_BY_KEY.get(key)
