"""PyTrain command adapter for cab presentation code."""

from __future__ import annotations

from threading import Thread

from pytrain.pdi.base_req import BaseReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CAB1_CONTROL_TYPE, LOCO_ACCESSORY, TMCC_CONTROL_TYPE, CommandScope
from pytrain.protocol.multibyte.multibyte_constants import TMCC2EffectsControl, TMCC2RailSoundsDialogControl
from pytrain.protocol.sequence.labor_effect import LaborEffectDownReq, LaborEffectUpReq
from pytrain.protocol.sequence.ramp_speed_req import RampSpeedDialogReq, RampSpeedReq
from pytrain.protocol.sequence.sequence_constants import SequenceCommandEnum
from pytrain.protocol.sequence.sequence_req import SequenceReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum, TMCC1HaltCommandEnum, TMCC1RRSpeedsEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum, TMCC2EngineOpsEnum, TMCC2RRSpeedsEnum

from ..actions import CabAction, action_applies_to_type, cab_action
from ..panels import BELL_HORN_COMMANDS
from ..profiles import EngineControlProfile, equipment_flag, resolve_engine_control_profile

from .state import PyTrainCabStateAdapter


_TMCC1_TONE_COMMANDS = {
    SequenceCommandEnum.CYCLE_BELL_TONE: TMCC1EngineCommandEnum.RING_BELL,
    SequenceCommandEnum.CYCLE_HORN_TONE: TMCC1EngineCommandEnum.BLOW_HORN_ONE,
}


class PyTrainCabCommandAdapter:
    """Translate presentation-level cab actions into PyTrain commands."""

    def __init__(self, state_adapter: PyTrainCabStateAdapter, *, request_sender=None) -> None:
        self._state_adapter = state_adapter
        self._request_sender = request_sender

    def _send(self, request, **kwargs) -> None:
        if self._request_sender is None:
            request.send(**kwargs)
        else:
            self._request_sender(request, **kwargs)

    @property
    def state(self):
        return self._state_adapter.state

    @property
    def is_transformer(self) -> bool:
        return self.controller_type_key == "t"

    @property
    def is_accessory_engine(self) -> bool:
        return self.state.scope == CommandScope.ENGINE and getattr(self.state, "engine_type", None) == LOCO_ACCESSORY

    @property
    def is_cab1(self) -> bool:
        return self.is_accessory_engine or (
            not self.is_transformer and getattr(self.state, "control_type", None) == CAB1_CONTROL_TYPE
        )

    def accessory_engine_command(self, name: str, value: int) -> None:
        state = self.state
        if not self.is_accessory_engine or not 1 <= state.tmcc_id <= 98:
            return
        if name == "NUMERIC" and 0 <= value <= 9:
            self._send(CommandReq.build(TMCC1EngineCommandEnum.NUMERIC, state.tmcc_id, value))
            return
        command_names = {
            "SET_ADDRESS": "SET_ADDRESS",
            "START_UP_IMMEDIATE": "START_UP_IMMEDIATE",
            "SHUTDOWN_IMMEDIATE": "SHUTDOWN_IMMEDIATE",
            "AUX1_OPT_ONE": "AUX1_OPTION_ONE",
            "AUX2_OPT_ONE": "AUX2_OPTION_ONE",
            "AUX3_OPT_ONE": "AUX3_OPTION_ONE",
            "FRONT_COUPLER": "FRONT_COUPLER",
            "REAR_COUPLER": "REAR_COUPLER",
            "BOOST": "BOOST_SPEED",
            "BRAKE": "BRAKE_SPEED",
            "HORN": "BLOW_HORN_ONE",
            "BELL": "RING_BELL",
        }
        if name in command_names:
            self._send(CommandReq.build(TMCC1EngineCommandEnum[command_names[name]], state.tmcc_id))

    @property
    def _enum_type(self):
        if self.is_transformer or (self.state.is_legacy and not self.is_cab1):
            return TMCC2EngineCommandEnum
        return TMCC1EngineCommandEnum

    def _uses_tmcc2_crane_sound(self, name: str) -> bool:
        return name in BELL_HORN_COMMANDS and self.controller_type_key == "r"

    def _command_enum_for(self, name: str):
        return TMCC2EngineCommandEnum if self._uses_tmcc2_crane_sound(name) else self._enum_type

    @property
    def controller_type_key(self) -> str:
        state = self.state
        if equipment_flag(state, "is_diesel"):
            return "d"
        if equipment_flag(state, "is_steam"):
            return "s"
        if equipment_flag(state, "is_passenger"):
            return "p"
        if equipment_flag(state, "is_freight"):
            return "f"
        if equipment_flag(state, "is_acela"):
            return "a"
        if equipment_flag(state, "is_electric"):
            return "l"
        if equipment_flag(state, "is_crane"):
            return "r"
        if equipment_flag(state, "is_transformer"):
            return "t"
        return "d"

    @property
    def control_profile(self) -> EngineControlProfile:
        momentum_supported = self.supports_named("MOMENTUM") or all(
            self.supports_named(name) for name in ("MOMENTUM_LOW", "MOMENTUM_MEDIUM", "MOMENTUM_HIGH")
        )
        return resolve_engine_control_profile(
            self.state,
            type_key=self.controller_type_key,
            momentum_supported=momentum_supported,
        )

    def set_relative_speed(self, speed: int) -> None:
        speed = max(-5, min(5, int(speed)))
        state = self.state
        self._send(
            CommandReq.build(TMCC1EngineCommandEnum.RELATIVE_SPEED, state.tmcc_id, data=speed, scope=state.scope)
        )

    def set_speed(self, speed: int) -> None:
        if self.is_cab1:
            self.set_relative_speed(speed)
            return
        state = self.state
        maximum = 199 if self._enum_type is TMCC2EngineCommandEnum else 31
        speed = max(0, min(maximum, int(speed)))
        if self.is_transformer:
            if state.is_legacy:
                speed = min(speed, int(state.speed_max or maximum))
            self._send(
                CommandReq.build(TMCC2EngineCommandEnum.ABSOLUTE_SPEED, state.tmcc_id, data=speed, scope=state.scope)
            )
        else:
            self._send(RampSpeedReq(state.tmcc_id, speed, state.scope))

    def set_speed_preset(self, name: str, with_dialog: bool = False) -> None:
        state = self.state
        if self.is_cab1 or not state.has_throttle:
            return
        if name == "EMERGENCY_STOP":
            emergency_dialog = None
            if state.is_legacy and not self.is_transformer:
                # RailSounds uses the same contextual packet for the call and response.
                emergency_dialog = CommandReq.build(
                    TMCC2RailSoundsDialogControl.EMERGENCY_CONTEXT_DEPENDENT, state.tmcc_id, scope=state.scope
                )
                self._send(emergency_dialog)
            state.cancel_ramps(0, reason="Emergency stop", hard_stop=True, yield_speed=0)
            self._send(CommandReq.build(self._enum_type.ABSOLUTE_SPEED, state.tmcc_id, data=0, scope=state.scope))
            if emergency_dialog is not None:
                self._send(emergency_dialog, delay=0.2)
            return
        if state.is_remote_ramping:
            return
        speeds = TMCC2RRSpeedsEnum if self._enum_type is TMCC2EngineCommandEnum else TMCC1RRSpeedsEnum
        preset = speeds.by_name(name)
        if preset is None:
            return
        if with_dialog and not self.is_transformer:
            self._send(RampSpeedDialogReq(state.tmcc_id, preset, state.scope))
        else:
            self.set_speed(preset.speed)

    def step_speed(self, delta: int) -> bool:
        """Send a direct speed nudge only while no local or remote ramp is active."""
        if self.is_cab1:
            self.set_relative_speed(delta)
            return True
        state = self.state
        if bool(getattr(state, "is_ramp_active", False)) or state.speed is None:
            return False
        maximum = 199 if self._enum_type is TMCC2EngineCommandEnum else 31
        if not self.is_transformer or state.is_legacy:
            maximum = min(maximum, int(getattr(state, "speed_max", None) or maximum))
        speed = max(0, min(maximum, int(state.speed) + int(delta)))
        if speed == state.speed:
            return False
        self._send(CommandReq.build(self._enum_type.ABSOLUTE_SPEED, state.tmcc_id, data=speed, scope=state.scope))
        return True

    def change_speed(self, delta: int) -> None:
        self.set_speed(delta if self.is_cab1 else self._state_adapter.current().target_speed + int(delta))

    def set_momentum(self, value: int) -> None:
        value = max(0, min(7, int(value)))
        if self.supports_named("MOMENTUM"):
            command = self._enum_type.by_name("MOMENTUM", raise_exception=True)
            self._send(
                CommandReq.build(
                    command,
                    self.state.tmcc_id,
                    data=value,
                    scope=self.state.scope,
                )
            )
            return
        name = "MOMENTUM_LOW" if value == 0 else "MOMENTUM_HIGH" if value == 7 else "MOMENTUM_MEDIUM"
        self.send_named(name)

    def set_momentum_preset(self, value: int) -> None:
        """Apply the Momentum editor with one Base 3 field write and readback."""
        value = max(0, min(7, int(value)))
        state = self.state
        if state.is_legacy:
            saved = state.comp_data.momentum_setting_tmcc
            # Applying unchanged Medium copies its exact raw byte, including values
            # between the GUI's eight steps. Low/High never replace that preset.
            selected = None if 1 <= value <= 6 and value == saved else value
            self._send(state.set_momentum(selected))
            self._send(BaseReq.create_base_query_request(state))
        else:
            self.set_momentum(value)

    def set_train_brake(self, value: int) -> None:
        if not self.supports_named("TRAIN_BRAKE"):
            return
        value = max(0, min(7, int(value)))
        command = self._enum_type.by_name("TRAIN_BRAKE", raise_exception=True)
        self._send(
            CommandReq.build(
                command,
                self.state.tmcc_id,
                data=value,
                scope=self.state.scope,
            )
        )

    def supports_labor(self) -> bool:
        state = self.state
        return state.is_legacy or (
            state.scope == CommandScope.ENGINE and getattr(state, "control_type", None) == TMCC_CONTROL_TYPE
        )

    def supports_rpm(self) -> bool:
        return self.supports_labor() and (self.controller_type_key == "a" or equipment_flag(self.state, "is_rpm"))

    def set_labor(self, value: int) -> None:
        state = self.state
        if self.supports_labor() and 0 <= value <= 31:
            self._send(
                CommandReq.build(TMCC2EngineCommandEnum.ENGINE_LABOR, state.tmcc_id, data=value, scope=state.scope)
            )

    def set_rpm(self, value: int) -> None:
        state = self.state
        if self.supports_rpm() and 0 <= value <= 7:
            self._send(
                CommandReq.build(TMCC2EngineCommandEnum.DIESEL_RPM, state.tmcc_id, data=value, scope=state.scope)
            )

    def set_quilling_horn(self, value: int) -> None:
        value = max(0, min(15, int(value)))
        if value <= 0:
            return
        if self.supports_named("QUILLING_HORN"):
            command = self._command_enum_for("QUILLING_HORN").by_name("QUILLING_HORN", raise_exception=True)
            self._send(
                CommandReq.build(
                    command,
                    self.state.tmcc_id,
                    data=value,
                    scope=self.state.scope,
                )
            )
        else:
            self.horn(True)

    def set_speed_limit(self, value: int | None) -> None:
        if value is None:
            speed_limit = 255
        else:
            maximum = 199 if self._enum_type is TMCC2EngineCommandEnum else 31
            speed_limit = max(1, min(maximum, int(value)))
        # Queue the readback only after the write has been sent.
        Thread(
            target=BaseReq.do_update_field,
            args=("SPEED_LIMIT", speed_limit, self.state),
            kwargs={"do_async": False},
            name="PyCabSpeedLimit",
            daemon=True,
        ).start()

    def set_direction(self, direction: str) -> None:
        normalized = direction.strip().upper()
        if normalized not in {"FORWARD", "REVERSE"}:
            raise ValueError("direction must be FORWARD or REVERSE")
        if not (self.is_cab1 or self.is_transformer):
            self.send_named(f"{normalized}_DIRECTION")

    def toggle_direction(self) -> None:
        if self.is_cab1 or self.is_transformer:
            self.send_named("TOGGLE_DIRECTION")

    def bell(self) -> None:
        self.send_named("RING_BELL")

    def horn(self, active: bool) -> None:
        if active:
            self.send_named("BLOW_HORN_ONE")

    def boost(self, active: bool) -> None:
        if active:
            self.send_named("BOOST_SPEED")

    def brake(self, active: bool) -> None:
        if active:
            self.send_named("BRAKE_SPEED")

    def stop(self) -> None:
        if self.is_cab1:
            self.set_relative_speed(0)
        else:
            self.send_named("STOP_IMMEDIATE")

    @staticmethod
    def halt(*, request_sender=None) -> None:
        """Stop the entire layout, independently of the selected engine or train."""
        request = CommandReq.build(TMCC1HaltCommandEnum.HALT)
        if request_sender is None:
            request.send()
        else:
            request_sender(request)

    def startup(self) -> None:
        self.perform("startup")

    def shutdown(self) -> None:
        self.perform("shutdown")

    def front_coupler(self) -> None:
        self.perform("front_coupler")

    def rear_coupler(self) -> None:
        self.perform("rear_coupler")

    def smoke_up(self) -> None:
        self.perform("smoke_up")

    def smoke_down(self) -> None:
        self.perform("smoke_down")

    def volume_up(self) -> None:
        self.perform("volume_up")

    def volume_down(self) -> None:
        self.perform("volume_down")

    def rpm_up(self) -> None:
        self.perform("rpm_up")

    def rpm_down(self) -> None:
        self.perform("rpm_down")

    def engineer_chatter(self) -> None:
        self.perform("engineer_chatter")

    def tower_chatter(self) -> None:
        self.perform("tower_chatter")

    def supports_named(self, name: str) -> bool:
        try:
            self._command_enum_for(name).by_name(name, raise_exception=True)
        except (KeyError, ValueError):
            return False
        return True

    def supports_effect(self, name: str) -> bool:
        if not self.state.is_legacy:
            return False
        try:
            TMCC2EffectsControl.by_name(name, raise_exception=True)
        except (KeyError, ValueError):
            return False
        return True

    def supports_smoke(self) -> bool:
        if self.state.is_legacy and not self.is_accessory_engine:
            return self.supports_effect("SMOKE_OFF") and self.supports_effect("SMOKE_HIGH")
        return self.supports_named("SMOKE_OFF") and self.supports_named("SMOKE_ON")

    def set_smoke(self, value: int) -> None:
        if self.is_accessory_engine or not self.state.is_legacy:
            self.send_named("SMOKE_ON" if value > 0 else "SMOKE_OFF")
            return
        levels = (
            TMCC2EffectsControl.SMOKE_OFF,
            TMCC2EffectsControl.SMOKE_LOW,
            TMCC2EffectsControl.SMOKE_MEDIUM,
            TMCC2EffectsControl.SMOKE_HIGH,
        )
        self._send(CommandReq.build(levels[max(0, min(3, int(value)))], self.state.tmcc_id, scope=self.state.scope))

    def _step_smoke(self, delta: int) -> bool:
        if not self.state.is_legacy:
            return self.send_named("SMOKE_ON" if delta > 0 else "SMOKE_OFF")

        levels = (
            TMCC2EffectsControl.SMOKE_OFF,
            TMCC2EffectsControl.SMOKE_LOW,
            TMCC2EffectsControl.SMOKE_MEDIUM,
            TMCC2EffectsControl.SMOKE_HIGH,
        )
        try:
            index = levels.index(getattr(self.state, "smoke_level", None))
        except ValueError:
            index = 0
        index = max(0, min(len(levels) - 1, index + (1 if delta > 0 else -1)))
        self._send(CommandReq.build(levels[index], self.state.tmcc_id, scope=self.state.scope))
        return True

    def supports_action(self, action: CabAction | str) -> bool:
        if isinstance(action, str):
            action = cab_action(action)
        if action is None or not action_applies_to_type(action, self.controller_type_key):
            return False
        if action.legacy_only and not self.state.is_legacy:
            return False
        if action.command_kind == "sequence":
            return action.command in {"LABOR_EFFECT_DOWN", "LABOR_EFFECT_UP"} and self.supports_labor()
        if action.command_kind == "generic":
            return self.supports_panel_command(action.command)
        if action.command_kind == "effects":
            return self.supports_effect(action.command)
        if action.command_kind == "smoke":
            return self.supports_smoke()
        return self.supports_named(action.command)

    def perform(self, action: CabAction | str) -> bool:
        if isinstance(action, str):
            action = cab_action(action)
        if action is None or not self.supports_action(action):
            return False
        if action.command_kind == "sequence":
            if action.command == "LABOR_EFFECT_UP":
                self._send(LaborEffectUpReq(self.state.tmcc_id, scope=self.state.scope))
                return True
            if action.command == "LABOR_EFFECT_DOWN":
                self._send(LaborEffectDownReq(self.state.tmcc_id, scope=self.state.scope))
                return True
            return False
        if action.command_kind == "generic":
            return self.send_panel_command(action.command)
        if action.command_kind == "effects":
            command = TMCC2EffectsControl.by_name(action.command, raise_exception=True)
            self._send(CommandReq.build(command, self.state.tmcc_id, scope=self.state.scope))
            return True
        if action.command_kind == "smoke":
            return self._step_smoke(1 if action.command == "SMOKE_ON" else -1)
        if action.key == "transformer_off":
            state = self.state
            command = TMCC2EngineCommandEnum.by_name(action.command, raise_exception=True)
            request = CommandReq.build(command, state.tmcc_id, scope=state.scope)
            # Numeric zero means track power off here, so skip locomotive reset effects.
            request.as_action()(trigger_effects=False)
            return True
        return self.send_named(action.command)

    def perform_hold(self, action: CabAction | str) -> bool:
        if isinstance(action, str):
            action = cab_action(action)
        if (
            action is None
            or not action.hold
            or action.hold_kind != "command"
            or not action.hold_command
            or not self.supports_action(action)
        ):
            return False
        if action.hold_command_kind == "effects":
            if not self.supports_effect(action.hold_command):
                return False
            command = TMCC2EffectsControl.by_name(action.hold_command, raise_exception=True)
            self._send(CommandReq.build(command, self.state.tmcc_id, scope=self.state.scope))
            return True
        if action.hold_command in {"START_UP_DELAYED", "SHUTDOWN_DELAYED"} and not self.state.is_legacy:
            return self.perform(action)
        return self.send_named(action.hold_command)

    def _panel_command(self, name: str):
        state = self.state
        if state.is_legacy or self._uses_tmcc2_crane_sound(name):
            return TMCC2EngineOpsEnum.look_up(name) or SequenceCommandEnum.by_name(name)
        if getattr(state, "bt_id", None):
            sequence = SequenceCommandEnum.by_name(name)
            if sequence in _TMCC1_TONE_COMMANDS:
                return sequence
        # Match legacy PyCab's numeric fallbacks for TMCC1 steam effects.
        steam_fallbacks = {"LET_OFF_LONG": "NUMBER_6", "WATER_INJECTOR": "NUMBER_5"}
        return TMCC1EngineCommandEnum.by_name(steam_fallbacks.get(name, name))

    def supports_panel_command(self, name: str) -> bool:
        return self._panel_command(name) is not None

    def play_dialog(self, name: str) -> bool:
        """Send a RailSounds dialog packet without a speed command or sequence."""
        state = self.state
        if not state.is_legacy:
            return False
        command = TMCC2RailSoundsDialogControl.by_name(name)
        if command is None:
            return False
        self._send(CommandReq.build(command, state.tmcc_id, scope=state.scope))
        return True

    def send_panel_command(self, name: str) -> bool:
        """Send a command supported by the selected engine's panel."""
        command = self._panel_command(name)
        if command is None:
            return False

        state = self.state
        if not state.is_legacy and not self._uses_tmcc2_crane_sound(name) and command in _TMCC1_TONE_COMMANDS:
            request = SequenceReq(command, state.tmcc_id, scope=state.scope)
            request.add(TMCC1EngineCommandEnum.AUX1_OPTION_ONE, state.tmcc_id, scope=state.scope)
            request.add(_TMCC1_TONE_COMMANDS[command], state.tmcc_id, scope=state.scope, delay=0.2)
        else:
            request = CommandReq.build(command, state.tmcc_id, scope=state.scope)
        self._send(request)
        return True

    def send_named(self, name: str) -> bool:
        try:
            command = self._command_enum_for(name).by_name(name, raise_exception=True)
        except (KeyError, ValueError):
            return False
        self._send(CommandReq.build(command, self.state.tmcc_id, scope=self.state.scope))
        return True
