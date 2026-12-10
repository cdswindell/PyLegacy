"""Capture cab intent on Qt and prepare protocol requests on delivery workers."""

from dataclasses import dataclass
from functools import partial

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.base_req import BaseReq
from pytrain.protocol.multibyte.multibyte_constants import TMCC2RailSoundsDialogControl
from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReq, RampSpeedReqBase

from ..actions import cab_action
from ..adapters.commands import PyTrainCabCommandAdapter
from ..adapters.state import PyTrainCabStateAdapter


class CommandCanceled(RuntimeError):
    """The operator canceled this request before its next delivery boundary."""


def send_if_current(request, is_current, **kwargs):
    """Check each deferred preparation/delivery boundary without holding a GUI lock."""
    if not is_current():
        raise CommandCanceled("Canceled by All Stop or input cancellation")
    if isinstance(request, (CabIntent, CabThrottleIntent)):
        return request.send_if_current(is_current, **kwargs)
    state = request.state if isinstance(request, RampSpeedReqBase) else None
    previous_ramp = state.ramp if state is not None else None
    if not is_current():
        raise CommandCanceled("Canceled during command preparation")
    try:
        request.send(**kwargs)
    finally:
        if state is not None and not is_current():
            ramp = state.ramp
            if ramp is not None and ramp is not previous_ramp and ramp.claim == state.ramp_claim:
                ramp.abort(reason="Throttle intent canceled")


def live_target(scope, address, expected):
    state = ComponentStateStore.get_state(scope, address, create=False)
    if state is None or state is not expected or state.is_deleted:
        raise ValueError("The captured cab target was removed or replaced")
    return state


@dataclass(frozen=True)
class CabIntent:
    scope: object
    address: int
    expected: object
    method: str
    args: tuple

    def send(self, **kwargs):
        return self.send_if_current(lambda: True, **kwargs)

    def send_if_current(self, is_current, **_kwargs):
        state = live_target(self.scope, self.address, self.expected)
        if not is_current():
            raise CommandCanceled("Canceled while resolving the cab target")
        if self.method == "set_speed_limit":
            value = self.args[0]
            maximum = 199 if state.is_legacy or state.is_transformer else 31
            value = 255 if value is None else max(1, min(maximum, int(value)))
            BaseReq.do_update_field("SPEED_LIMIT", value, state, do_async=False)
            return
        port = PyTrainCabStateAdapter(self.scope, self.address, watch=False)
        try:
            adapter = PyTrainCabCommandAdapter(port, request_sender=partial(send_if_current, is_current=is_current))
            if not is_current():
                raise CommandCanceled("Canceled while preparing cab commands")
            getattr(adapter, self.method)(*self.args)
        finally:
            port.shutdown()


@dataclass(frozen=True)
class CabThrottleIntent:
    """A replaceable ramp destination; construction itself can consult Core state."""

    scope: object
    address: int
    target_speed: int
    expected: object

    @property
    def state(self):
        return live_target(self.scope, self.address, self.expected)

    def send(self, **kwargs):
        return self.send_if_current(lambda: True, **kwargs)

    def send_if_current(self, is_current, **kwargs):
        live_target(self.scope, self.address, self.expected)
        request = RampSpeedReq(self.address, self.target_speed, self.scope)
        send_if_current(request, is_current, **kwargs)


_MUTATIONS = frozenset(
    {
        "accessory_engine_command",
        "set_relative_speed",
        "set_speed",
        "set_speed_preset",
        "step_speed",
        "change_speed",
        "set_momentum",
        "set_momentum_preset",
        "set_train_brake",
        "set_labor",
        "set_rpm",
        "set_quilling_horn",
        "set_speed_limit",
        "set_direction",
        "toggle_direction",
        "bell",
        "horn",
        "boost",
        "brake",
        "stop",
        "startup",
        "shutdown",
        "front_coupler",
        "rear_coupler",
        "smoke_up",
        "smoke_down",
        "volume_up",
        "volume_down",
        "rpm_up",
        "rpm_down",
        "engineer_chatter",
        "tower_chatter",
        "set_smoke",
        "perform",
        "perform_hold",
        "play_dialog",
        "send_panel_command",
        "send_named",
    }
)


class QueuedCabCommands:
    """Reuse capability calculations over captured values; defer every mutation."""

    def __init__(self, port, sender):
        self._port = port
        self._sender = sender
        self._view = PyTrainCabCommandAdapter(port)

    def __getattr__(self, name):
        return partial(self._submit, name) if name in _MUTATIONS else getattr(self._view, name)

    def _supports(self, name, args):
        if name in {"perform", "perform_hold"}:
            action = cab_action(args[0]) if isinstance(args[0], str) else args[0]
            return (
                action is not None
                and self._view.supports_action(action)
                and (name == "perform" or action.hold and action.hold_kind == "command" and bool(action.hold_command))
            )
        if name == "send_named":
            return self._view.supports_named(args[0])
        if name == "send_panel_command":
            return self._view.supports_panel_command(args[0])
        if name == "play_dialog":
            return self.state.is_legacy and TMCC2RailSoundsDialogControl.by_name(args[0]) is not None
        if name == "step_speed" and not self._view.is_cab1:
            state = self.state
            if state.is_ramp_active or state.speed is None:
                return False
            maximum = 199 if state.is_legacy or self._view.is_transformer else 31
            if not self._view.is_transformer or state.is_legacy:
                maximum = min(maximum, int(state.speed_max or maximum))
            return max(0, min(maximum, int(state.speed) + int(args[0]))) != state.speed
        return True

    @property
    def state(self):
        return self._port.state

    def _submit(self, name, *args):
        if not self._supports(name, args):
            return False
        state = self.state
        if name == "set_speed" and not (self._view.is_cab1 or self._view.is_transformer):
            maximum = 199 if state.is_legacy else 31
            intent = CabThrottleIntent(
                state.scope, state.tmcc_id, max(0, min(maximum, int(args[0]))), self._port.frame.live
            )
        else:
            intent = CabIntent(state.scope, state.tmcc_id, self._port.frame.live, name, args)
        self._sender(intent)
        return True
