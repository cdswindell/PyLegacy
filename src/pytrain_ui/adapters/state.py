"""PyTrain state adapter for the presentation package."""

from __future__ import annotations

from threading import RLock

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.engine_state import EngineState, TrainState
from pytrain.db.state_watcher import StateWatcher
from pytrain.protocol.constants import CommandScope

from ..contracts import EngineViewState, StateListener, Unsubscribe
from ..profiles import equipment_flag

EngineOrTrainState = EngineState | TrainState


def _enum_name(value: object | None) -> str:
    return "" if value is None else str(getattr(value, "name", value))


def _int_value(value: object | None) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _speed_limit_text(state: EngineOrTrainState) -> str:
    speeds = getattr(state, "speeds", (None, None, None, None))
    speed_limit = speeds[2] if len(speeds) > 2 else None
    return "" if speed_limit is None else str(speed_limit)


def _target_speed(state: EngineOrTrainState, speed: int) -> int:
    if not getattr(state, "is_ramping", False):
        return speed
    ramp = getattr(state, "ramp", None)
    if ramp is not None and getattr(ramp, "is_active", False):
        return _int_value(getattr(ramp, "target_speed", speed))
    return _int_value(getattr(state, "target_speed", speed))


def snapshot_from_state(state: EngineOrTrainState) -> EngineViewState:
    default_speed_max = 199 if state.is_legacy else 31
    speed_max = _int_value(getattr(state, "speed_max", default_speed_max)) or default_speed_max
    speed_limit = _int_value(getattr(state, "speed_limit", 0))
    speed = _int_value(getattr(state, "speed", 0))
    target_speed = _target_speed(state, speed)
    momentum = _int_value(getattr(state, "momentum", 0))
    train_brake = _int_value(getattr(state, "train_brake", 0))
    smoke = _int_value(getattr(state, "smoke", 0))
    labor_value = getattr(state, "labor", None)
    is_acela = equipment_flag(state, "is_acela")
    is_rpm = is_acela or equipment_flag(state, "is_rpm")
    rpm_value = (
        getattr(getattr(state, "comp_data", None), "rpm_tmcc", None) if is_acela else getattr(state, "rpm", None)
    )

    if state.is_legacy:
        brake_text = str(train_brake) if train_brake else "Off"
        smoke_text = str(getattr(state, "smoke_text", "") or "")
    else:
        brake_text = "NA"
        smoke_text = "NA"

    return EngineViewState(
        scope=state.scope.name,
        tmcc_id=state.tmcc_id,
        road_name=str(getattr(state, "road_name", "") or getattr(state, "name", "") or ""),
        road_number=str(getattr(state, "road_number", "") or ""),
        speed=speed,
        target_speed=target_speed,
        speed_max=speed_max,
        speed_limit=speed_limit,
        direction=_enum_name(getattr(state, "direction", None)),
        momentum=momentum,
        momentum_setting=getattr(getattr(state, "comp_data", None), "momentum_setting_tmcc", None),
        train_brake=train_brake,
        smoke=smoke,
        labor=_int_value(labor_value),
        rpm=_int_value(rpm_value),
        momentum_text=str(getattr(state, "momentum_text", "") or momentum),
        brake_text=brake_text,
        smoke_text=smoke_text,
        speed_limit_text=_speed_limit_text(state),
        effort_text="" if labor_value is None else str(labor_value),
        rpm_text=str(rpm_value) if is_rpm and rpm_value is not None else "NA",
    )


class PyTrainCabStateAdapter:
    def __init__(self, scope: CommandScope, tmcc_id: int, *, watch: bool = True) -> None:
        if scope not in {CommandScope.ENGINE, CommandScope.TRAIN}:
            raise ValueError(f"Cab scope must be ENGINE or TRAIN, not {scope}")
        state = ComponentStateStore.get_state(scope, tmcc_id, create=True)
        if not isinstance(state, (EngineState, TrainState)):
            raise TypeError(f"Expected engine/train state, got {type(state).__name__}")
        self._state = state
        self._listeners: set[StateListener] = set()
        self._lock = RLock()
        self._snapshot = snapshot_from_state(state)
        self._watcher = StateWatcher(state, self._on_state_change) if watch else None

    @property
    def state(self) -> EngineOrTrainState:
        return self._state

    def current(self) -> EngineViewState:
        with self._lock:
            return self._snapshot

    def subscribe(self, listener: StateListener) -> Unsubscribe:
        with self._lock:
            self._listeners.add(listener)
        listener(self.current())

        def unsubscribe() -> None:
            with self._lock:
                self._listeners.discard(listener)

        return unsubscribe

    def shutdown(self) -> None:
        if self._watcher is not None:
            self._watcher.shutdown()
        with self._lock:
            self._listeners.clear()

    def _on_state_change(self) -> None:
        snapshot = snapshot_from_state(self._state)
        with self._lock:
            self._snapshot = snapshot
            listeners = tuple(self._listeners)
        for listener in listeners:
            listener(snapshot)
