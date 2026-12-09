"""Qt bridge exposing a PyTrain cab through QObject properties and slots."""

from __future__ import annotations

from dataclasses import replace
import json
import logging
from pathlib import Path, PurePosixPath
from time import monotonic
from types import SimpleNamespace
from urllib.parse import urlparse
from weakref import ref

from PySide6.QtCore import Property, QObject, QSettings, Qt, QTimer, QUrl, Signal, Slot

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.db.prod_info import ENGINE_IMAGES_CACHE_DIR, ENGINE_INFO_CACHE_DIR
from pytrain.protocol.constants import DEFAULT_DURATION_INTERVAL_MSEC, CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from pytrain.utils.path_utils import find_file

from ..actions import (
    CAB1_FEEDBACK_TIMEOUT_MS,
    CAB1_STEP_HOLD_MS,
    CAB1_STEP_TAP_GAP_MS,
    CAB1_THROTTLE_REPEAT_MS,
    CRANE_BOOST_BRAKE_REPEAT_MS,
    cab_action,
    cab_actions,
)
from ..adapters import PyTrainCabCommandAdapter, PyTrainCabStateAdapter
from ..contracts import EngineViewState
from ..panels import panel_actions, panel_title
from ..profiles import equipment_flag
from .artwork import ArtworkLoader
from .asset_cache import AssetCache
from .command_sender import QueuedCommandSender
from .cab_snapshot import CabStateCache, CachedCabStateAdapter
from .cab_commands import QueuedCabCommands
from .retirement import retirements
from .presentation import format_road_number, is_pseudo_train, target_kind

log = logging.getLogger(__name__)

_VOLUME_ACTION_KEYS = frozenset(
    {"master_volume_up", "master_volume_down", "blend_up", "blend_down", "labor_up", "labor_down"}
)

_QUICK_ACTION_KEYS = frozenset(
    {"rear_coupler", "front_coupler", "engineer_chatter", "tower_chatter", "conductor", "station", "steward"}
)

_ENGINE_ARTWORK = {
    "ACELA": "acela.jpg",
    "CRANE": "generic_crane_car.jpg",
    "DIESEL": "generic_diesel.jpg",
    "DIESEL_PULLMOR": "generic_diesel.jpg",
    "DIESEL_SWITCHER": "generic_diesel_switcher.jpg",
    "ELECTRIC": "generic_electric.jpg",
    "STEAM": "generic_steam.jpg",
    "STEAM_PULLMOR": "generic_steam_santa.jpg",
    "STEAM_SWITCHER": "generic_steam_switcher.jpg",
    "TRANSFORMER": "power_master.jpg",
}


class CabController(QObject):
    stateChanged = Signal()
    configurationChanged = Signal()
    artworkChanged = Signal()
    rosterChanged = Signal()
    relativeThrottleChanged = Signal()
    controllerThrottleChanged = Signal()
    relativeSpeedReceived = Signal(int, int)
    stateUpdateReceived = Signal(int, object)

    def __init__(
        self,
        scope: CommandScope,
        tmcc_id: int,
        parent: QObject | None = None,
        *,
        remember_initial: bool = True,
        request_sender=None,
        throttle_canceler=None,
        throttle_pending=None,
        background_refresh: bool = False,
        presentation_cache=None,
    ) -> None:
        super().__init__(parent)
        self._closed = False
        self._cab_cache = presentation_cache
        self._owns_cab_cache = background_refresh and presentation_cache is None
        self._pending_target = None
        self._navigation_revision = 0
        self._owned_sender = QueuedCommandSender(coalesce_throttles=False) if request_sender is None else None
        self.request_sender = request_sender if request_sender is not None else self._owned_sender.submit
        self._throttle_canceler = throttle_canceler
        self._throttle_pending = throttle_pending
        self.stateChanged.connect(self.controllerThrottleChanged.emit)
        self._assets = AssetCache(self)
        self._assets.ready.connect(self._on_asset_ready)
        self._last_artwork_source = None
        self._asset_revision = 0
        self._artwork_loader = ArtworkLoader(self)
        self._artwork_loader.artworkReady.connect(self._on_artwork_ready)
        self._target_generation = 0
        self._controller_throttle_generation = 0
        self._controller_throttle_engaged = False
        self._transformer_full_on = False
        self._controller_throttle_preview = None
        self._controller_throttle_preview_timer = QTimer(self)
        self._controller_throttle_preview_timer.setSingleShot(True)
        self._controller_throttle_preview_timer.setInterval(1500)
        self._controller_throttle_preview_timer.timeout.connect(self._expire_controller_throttle_preview)
        self._pending_state_update = None
        self._state_update_timer = QTimer(self)
        self._state_update_timer.setSingleShot(True)
        self._state_update_timer.setInterval(0)
        self._state_update_timer.timeout.connect(self._flush_state_update)
        self.stateUpdateReceived.connect(self._queue_state_update)
        self._state_port = None
        self._command_port = None
        self._relative_throttle_owner: QObject | None = None
        self._relative_speed = 0
        self._relative_controller_active = False
        self._relative_throttle_timer = QTimer(self)
        self._relative_throttle_timer.setInterval(CAB1_THROTTLE_REPEAT_MS)
        self._relative_throttle_timer.timeout.connect(self._send_relative_speed)
        self._relative_feedback_timer = QTimer(self)
        self._relative_feedback_timer.setSingleShot(True)
        self._relative_feedback_timer.setInterval(CAB1_FEEDBACK_TIMEOUT_MS)
        self._relative_feedback_timer.timeout.connect(self._clear_relative_feedback)
        self.relativeSpeedReceived.connect(self._on_relative_speed)
        self._unsubscribe_relative_speed = None
        self._relative_step_count = 0
        self._relative_step_direction = 0
        self._relative_step_deadline = 0.0
        self._relative_step_hold = QTimer(self)
        self._relative_step_hold.setSingleShot(True)
        self._relative_step_hold.setTimerType(Qt.TimerType.PreciseTimer)
        self._relative_step_hold.setInterval(CAB1_STEP_HOLD_MS)
        self._relative_step_hold.timeout.connect(self._hold_relative_step)
        self._unsubscribe = None
        self._snapshot = EngineViewState(scope=scope.name, tmcc_id=tmcc_id)
        metadata = self.metaObject()
        self._state_property_names = tuple(
            metadata.property(index).name()
            for index in range(metadata.propertyCount())
            if bytes(metadata.property(index).notifySignal().name()) in {b"stateChanged", b"configurationChanged"}
        )
        self._configuration_property_names = frozenset(
            metadata.property(index).name()
            for index in range(metadata.propertyCount())
            if bytes(metadata.property(index).notifySignal().name()) == b"configurationChanged"
        )
        self._published_state_values = None
        self._published_configuration = None
        self._targets: list[tuple[CommandScope, int, str]] = []
        self._target_labels: list[str] = []
        self._target_index = -1
        self._last_targets: dict[CommandScope, int] = {}
        if self._owns_cab_cache:
            # Preserve existing target creation during pre-event-loop startup (G11).
            ComponentStateStore.get_state(scope, tmcc_id, create=True)
            self._cab_cache = CabStateCache(self)
        if self._cab_cache is not None:
            self._cab_cache.changed.connect(self._apply_cab_cache)
        self._reload_roster()
        self._switch_target(scope, tmcc_id, remember=remember_initial)

    @property
    def navigation_revision(self):
        return self._navigation_revision

    @property
    def presentation_cache(self):
        return self._cab_cache

    def _target_state(self, scope, address):
        if self._cab_cache is not None:
            frame = self._cab_cache.get(scope, address)
            return frame.state if frame is not None else None
        return ComponentStateStore.get_state(scope, address, create=False)

    @Slot(object)
    def applyStateChanges(self, changes: frozenset[StateChange]) -> None:
        if (
            not self._closed
            and self._cab_cache is not None
            and any(change.scope in {CommandScope.ENGINE, CommandScope.TRAIN, CommandScope.SYNC} for change in changes)
        ):
            self._cab_cache.refresh(changes)

    @Slot()
    def _apply_cab_cache(self) -> None:
        if self._closed:
            return
        self._reload_roster()
        if self._pending_target is not None:
            scope, address, remember = self._pending_target
            self._pending_target = None
            if self._cab_cache.get(scope, address) is not None:
                self._switch_target(scope, address, remember=remember)
                return
        if isinstance(self._state_port, CachedCabStateAdapter):
            frame = self._cab_cache.get(CommandScope[self.scope], self.tmccId)
            if frame is not None:
                self._state_port.frame = frame
                self._on_state(self._target_generation, frame.view)

    def close(self) -> None:
        self._closed = True
        cleanup = [
            ("cab assets", self._assets.close),
            ("cab artwork", self._artwork_loader.close),
            ("cab target", self._release_target),
        ]
        if self._owns_cab_cache:
            cleanup.append(("cab state cache", self._cab_cache.close))
        if self._owned_sender is not None:
            cleanup.append(("cab command sender", self._owned_sender.close))
        cleanup.append(("cab retirement", retirements.retry))
        for name, close in cleanup:
            try:
                close()
            except Exception:
                log.exception("Unable to close %s; continuing shutdown", name)

    @Slot(object)
    def _on_asset_ready(self, _key) -> None:
        self._asset_revision += 1
        self.artworkChanged.emit()

    @Slot(str)
    def _on_artwork_ready(self, source: str) -> None:
        if source == self._last_artwork_source:
            self.artworkChanged.emit()

    def _release_target(self) -> None:
        self._state_update_timer.stop()
        self._pending_state_update = None
        self.cancelControllerThrottle()
        self._controller_throttle_preview_timer.stop()
        self._controller_throttle_preview = None
        self._transformer_full_on = False
        self.cancelRelativeThrottle()
        self._target_generation += 1
        if self._unsubscribe_relative_speed is not None:
            unsubscribe = self._unsubscribe_relative_speed
            self._unsubscribe_relative_speed = None
            retirements.retire(unsubscribe, unsubscribe)
        if self._unsubscribe is not None:
            unsubscribe = self._unsubscribe
            self._unsubscribe = None
            retirements.retire(unsubscribe, unsubscribe)
        if self._state_port is not None:
            state_port, self._state_port = self._state_port, None
            if not isinstance(state_port, CachedCabStateAdapter):
                retirements.retire(state_port)
        self._command_port = None

    def _reload_roster(self) -> None:
        if self._cab_cache is not None:
            targets = self._cab_cache.snapshot.targets
            if targets != self._targets:
                self._targets = list(targets)
                self._target_labels = [item[2] for item in targets]
                self._target_index = next(
                    (i for i, item in enumerate(targets) if (item[0].name, item[1]) == (self.scope, self.tmccId)), -1
                )
                self.rosterChanged.emit()
            return
        store = ComponentStateStore.get()
        targets: list[tuple[CommandScope, int, str]] = []
        for scope in (CommandScope.ENGINE, CommandScope.TRAIN):
            for state in store.get_all(scope):
                if is_pseudo_train(state):
                    continue
                road_name = str(getattr(state, "road_name", "") or getattr(state, "name", "") or "").strip()
                road_number = format_road_number(getattr(state, "road_number", None))
                detail = " ".join(part for part in (road_name, road_number) if part)
                label = f"{scope.label.title()} {state.tmcc_id}"
                if detail:
                    label += f" — {detail}"
                targets.append((scope, state.tmcc_id, label))
        targets.sort(key=lambda item: (0 if item[0] == CommandScope.ENGINE else 1, item[1]))
        self._targets = targets
        self._target_labels = [item[2] for item in targets]
        self.rosterChanged.emit()

    def _switch_target(self, scope: CommandScope, tmcc_id: int, *, remember: bool = True) -> None:
        self._navigation_revision += 1
        frame = self._cab_cache.get(scope, tmcc_id) if self._cab_cache is not None else None
        if self._cab_cache is not None and frame is None:
            self._pending_target = (scope, tmcc_id, remember)
            self._cab_cache.refresh()
            return
        self._pending_target = None
        self._release_target()
        self._state_port = CachedCabStateAdapter(frame) if frame is not None else PyTrainCabStateAdapter(scope, tmcc_id)
        self._command_port = (
            QueuedCabCommands(self._state_port, self.request_sender)
            if frame is not None
            else PyTrainCabCommandAdapter(self._state_port, request_sender=self.request_sender)
        )
        self._snapshot = self._state_port.current()
        if remember and tmcc_id > 0:
            self._last_targets[scope] = tmcc_id
        generation = self._target_generation
        owner = ref(self)
        if CommandDispatcher.is_built():
            dispatcher = CommandDispatcher.get()
            topic = (scope, tmcc_id, TMCC1EngineCommandEnum.RELATIVE_SPEED)

            def receive_relative_speed(command) -> None:
                controller = owner()
                if controller is not None and not controller._closed:
                    try:
                        controller.relativeSpeedReceived.emit(generation, command.data)
                    except RuntimeError:
                        pass

            dispatcher.subscribe(receive_relative_speed, *topic)
            self._unsubscribe_relative_speed = lambda: dispatcher.unsubscribe(receive_relative_speed, *topic)
        if frame is None:

            def receive_state(snapshot):
                controller = owner()
                if controller is not None and not controller._closed:
                    try:
                        controller.stateUpdateReceived.emit(generation, snapshot)
                    except RuntimeError:
                        pass

            self._unsubscribe = self._state_port.subscribe(receive_state)
        self._target_index = next(
            (i for i, item in enumerate(self._targets) if item[0] == scope and item[1] == tmcc_id),
            -1,
        )
        self._notify_state_changed(force=True)
        self.rosterChanged.emit()

    def _state_values(self) -> dict:
        # Compare lightweight view inputs. Reading action models here would rebuild
        # them just to decide whether QML needs to rebuild them.
        artwork = self._artwork_state()
        artwork_identity = tuple(
            getattr(artwork, name, None)
            for name in ("scope", "tmcc_id", "engine_type", "control_type", "sound_type", "bt_id", "year")
        )
        values = {
            name: getattr(self, name)
            for name in self._state_property_names
            if (not name.endswith("Model") or name == "infoModel")
            and name not in {"artworkSource", "artworkKind", "hasCustomArtwork"}
        }
        values["_artwork"] = artwork_identity
        return values

    def _notify_state_changed(self, *, force: bool = False) -> None:
        values = self._state_values()
        configuration = {
            name: value
            for name, value in values.items()
            if name in self._configuration_property_names or name == "_artwork"
        }
        if force or configuration != self._published_configuration:
            self._published_configuration = configuration
            self.configurationChanged.emit()
            self.artworkChanged.emit()
        if force or values != self._published_state_values:
            self._published_state_values = values
            self.stateChanged.emit()

    @Slot(int, object)
    def _queue_state_update(self, generation: int, snapshot: EngineViewState) -> None:
        if generation != self._target_generation or self._state_port is None:
            return
        self._pending_state_update = (generation, snapshot)
        if not self._state_update_timer.isActive():
            self._state_update_timer.start()

    @Slot()
    def _flush_state_update(self) -> None:
        pending, self._pending_state_update = self._pending_state_update, None
        if pending is not None:
            self._on_state(*pending)

    @Slot(int, object)
    def _on_state(self, generation: int, snapshot: EngineViewState) -> None:
        # Unsubscription cannot recall feedback already copied by a notifier thread.
        # Apply only the active subscription's snapshots, on the Qt owner thread.
        if generation != self._target_generation or self._state_port is None:
            return
        state = self._state_port.state
        if (snapshot.scope, snapshot.tmcc_id) != (state.scope.name, state.tmcc_id):
            return
        ramp = getattr(state, "ramp", None)
        local_target = ramp.requested_speed if ramp is not None and ramp.is_active else None
        if (
            self._controller_throttle_preview_timer.isActive()
            and not self._controller_throttle_engaged
            and (
                snapshot.speed == self._controller_throttle_preview
                or local_target == self._controller_throttle_preview
                or getattr(state, "is_remote_ramping", False)
            )
        ):
            self.previewControllerThrottle(None)
        if snapshot.target_speed != self._snapshot.target_speed:
            self._transformer_full_on = False
        self._snapshot = snapshot
        self._notify_state_changed()

    def _artwork_state(self):
        state = self._state_port.state if self._state_port is not None else None
        if state is not None and state.scope == CommandScope.TRAIN:
            head_id = int(getattr(state, "head_tmcc_id", 0) or 0)
            if head_id:
                head = self._target_state(CommandScope.ENGINE, head_id)
                if head is not None:
                    state = head
        return state

    def _custom_artwork(self, state) -> str | None:
        if state is None:
            return None
        tmcc_id = int(getattr(state, "tmcc_id", 0) or 0)
        if not tmcc_id:
            return None
        return find_file(f"{tmcc_id}.jpg", places=(Path.cwd(), ENGINE_IMAGES_CACHE_DIR))

    def _product_artwork(self, state) -> str | None:
        if state is None:
            return None
        bt_id = str(getattr(state, "bt_id", "") or "").strip()
        if not bt_id:
            return None
        info_file = find_file(f"{bt_id}.json", places=(Path.cwd(), ENGINE_INFO_CACHE_DIR))
        if not info_file or not Path(info_file).is_file():
            return None
        try:
            with open(info_file, "r", encoding="utf-8") as handle:
                product = json.load(handle)
            image_url = str(product.get("imageUrl", "") or "")
            filename = PurePosixPath(urlparse(image_url).path).name if image_url else ""
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None
        if not filename:
            return None
        return find_file(filename, places=(Path.cwd(), ENGINE_IMAGES_CACHE_DIR))

    def _resolve_artwork_files(self, state) -> tuple[str | None, str]:
        path = self._custom_artwork(state)
        if path:
            return path, "custom"
        path = self._product_artwork(state)
        if path:
            return path, "product"
        engine_type = getattr(state, "engine_type_enum", None)
        name = str(getattr(engine_type, "name", "DIESEL") or "DIESEL")
        return find_file(_ENGINE_ARTWORK.get(name, "generic_diesel.jpg")), "generic"

    def _resolved_artwork(self, state) -> tuple[str | None, str]:
        identity = SimpleNamespace(
            tmcc_id=getattr(state, "tmcc_id", 0),
            bt_id=getattr(state, "bt_id", ""),
            engine_type_enum=getattr(state, "engine_type_enum", None),
        )
        key = ("engine", getattr(state, "scope", None), identity.tmcc_id, identity.bt_id, identity.engine_type_enum)
        return self._assets.request(key, lambda: self._resolve_artwork_files(identity), (None, "generic"))

    def _action_model(self, group: str, *, volume: bool = False) -> list[dict]:
        if self._command_port is None:
            return []
        profile = self._command_port.control_profile
        model: list[dict] = []
        for action in cab_actions(None if volume else group):
            if volume:
                if action.key not in _VOLUME_ACTION_KEYS:
                    continue
                # Car volume controls use the existing command support checks,
                # including the labor sequence available to TMCC1 cars.
                action = replace(action, scope_tag="*", legacy_only=False)
            supported = self._command_port.supports_action(action)
            if not supported and not volume:
                continue
            whistle = action.key == "horn" and self.isSteam
            label = "Whistle" if whistle else action.label
            if self.isCrane:
                label = {"boost": "Up", "brake": "Down"}.get(action.key, label)
            if action.command_kind == "smoke":
                if action.command == "SMOKE_ON":
                    label = "Smoke +" if profile.is_legacy else "Smoke On"
                else:
                    label = "- Smoke" if profile.is_legacy else "Smoke Off"
            icon = "whistle.jpg" if whistle else action.icon
            icon_source = ""
            hold_enabled = action.hold and not (action.hold_legacy_only and not profile.is_legacy)
            if hold_enabled and action.hold_target == "bell_horn":
                hold_enabled = (
                    self.isCrane or profile.is_legacy or bool(getattr(self._command_port.state, "bt_id", None))
                )
            if hold_enabled and action.hold_kind == "analog":
                hold_enabled = action.hold_target in profile.analog_modes
            if action.key == "lights" and not hold_enabled:
                label = "Aux 2"
            model.append(
                {
                    "key": action.key,
                    **({"disabled": not supported} if volume else {}),
                    "label": label,
                    "iconName": icon or "",
                    "iconSource": icon_source,
                    "hold": hold_enabled,
                    "holdThreshold": action.hold_threshold_ms,
                    "holdKind": action.hold_kind if hold_enabled else "",
                    "holdTarget": action.hold_target if hold_enabled else "",
                    "repeat": action.repeat,
                    "repeatInterval": CRANE_BOOST_BRAKE_REPEAT_MS
                    if self.isCrane and action.key in {"boost", "brake"}
                    else action.repeat_interval_ms,
                    "group": action.group,
                }
            )
        return model

    @Property(list, notify=rosterChanged)
    def targetLabels(self) -> list[str]:
        return self._target_labels

    @Property(int, notify=rosterChanged)
    def targetIndex(self) -> int:
        return self._target_index

    @Slot(int)
    def selectTarget(self, index: int) -> None:
        if 0 <= index < len(self._targets) and index != self._target_index:
            scope, tmcc_id, _ = self._targets[index]
            self._switch_target(scope, tmcc_id)

    @Slot(str, int, result=bool)
    def selectAddress(self, scope_name: str, tmcc_id: int) -> bool:
        if scope_name not in {CommandScope.ENGINE.name, CommandScope.TRAIN.name}:
            return False
        scope = CommandScope[scope_name]
        if self._cab_cache is not None:
            self._cab_cache.refresh(frozenset({StateChange(scope, tmcc_id)}))
        if self._target_state(scope, tmcc_id) is None:
            if self._cab_cache is None:
                return False
            self._navigation_revision += 1
            self._pending_target = (scope, tmcc_id, True)
            self._cab_cache.refresh()
            return True
        self._switch_target(scope, tmcc_id)
        return True

    @Property(list, notify=rosterChanged)
    def rememberedCabScopes(self) -> list[str]:
        return [
            scope.name
            for scope, tmcc_id in self._last_targets.items()
            if self._target_state(scope, tmcc_id) is not None
        ]

    @Slot(str, result=bool)
    def restoreScope(self, scope_name: str) -> bool:
        scope = CommandScope[scope_name]
        tmcc_id = self._last_targets.get(scope)
        if tmcc_id is None:
            return False
        if self._target_state(scope, tmcc_id) is None:
            del self._last_targets[scope]
            self.rosterChanged.emit()
            return False
        if self.scope != scope_name or self.tmccId != tmcc_id:
            self._switch_target(scope, tmcc_id)
        return True

    @Slot(str, int)
    def forgetClearedTarget(self, scope: str, tmcc_id: int) -> None:
        scope_key = CommandScope[scope]
        if self._last_targets.get(scope_key) == tmcc_id:
            del self._last_targets[scope_key]
            self.rosterChanged.emit()
        if self.scope != scope or self.tmccId != tmcc_id:
            return
        self._release_target()
        self._snapshot = EngineViewState(scope=scope, tmcc_id=0)
        self._target_index = -1
        self._notify_state_changed(force=True)

    @Slot()
    def refreshRoster(self) -> None:
        if self._cab_cache is not None:
            self._cab_cache.refresh()
            return
        current_scope = CommandScope[self.scope]
        current_id = self.tmccId
        self._reload_roster()
        self._target_index = next(
            (i for i, item in enumerate(self._targets) if item[0] == current_scope and item[1] == current_id),
            -1,
        )
        self.rosterChanged.emit()

    @Property(str, notify=configurationChanged)
    def scope(self) -> str:
        return self._snapshot.scope

    @Property(int, notify=configurationChanged)
    def tmccId(self) -> int:
        return self._snapshot.tmcc_id

    @Property(str, notify=configurationChanged)
    def roadName(self) -> str:
        return self._snapshot.road_name

    @Property(str, notify=configurationChanged)
    def roadNumber(self) -> str:
        return format_road_number(self._snapshot.road_number)

    @Property(list, notify=configurationChanged)
    def primaryActionModel(self) -> list[dict]:
        return self._action_model("primary")

    @Property(list, notify=configurationChanged)
    def actionModel(self) -> list[dict]:
        return self._action_model("operations")

    @Property(list, notify=configurationChanged)
    def quickActionModel(self) -> list[dict]:
        return [action for action in self.actionModel if action["key"] in _QUICK_ACTION_KEYS]

    @Property(list, notify=configurationChanged)
    def moreActionModel(self) -> list[dict]:
        operations = [action for action in self.actionModel if action["key"] not in _QUICK_ACTION_KEYS]
        return operations + self.tuningActionModel

    @Property(list, notify=configurationChanged)
    def secondaryActionModel(self) -> list[dict]:
        return self._action_model("secondary")

    @Property(list, notify=configurationChanged)
    def speedSoundActionModel(self) -> list[dict]:
        return self._action_model("speed")

    @Property(list, notify=configurationChanged)
    def volumeActionModel(self) -> list[dict]:
        return self._action_model("", volume=True)

    @Slot(str)
    def triggerVolumeAction(self, key: str) -> None:
        if self._command_port is not None and key in _VOLUME_ACTION_KEYS:
            action = cab_action(key)
            self._command_port.perform(replace(action, scope_tag="*", legacy_only=False))

    @Property(list, notify=configurationChanged)
    def tuningActionModel(self) -> list[dict]:
        return self._action_model("tuning")

    @Slot()
    def refreshArtwork(self) -> None:
        from pytrain.utils.path_utils import reset_path_index

        self._assets.invalidate(before_read=reset_path_index)
        self._artwork_loader.invalidate()
        self._asset_revision += 1
        self.artworkChanged.emit()

    @Property(int, notify=artworkChanged)
    def assetRevision(self) -> int:
        return self._asset_revision

    @Slot(str, result=str)
    def assetSource(self, filename: str) -> str:
        return self._assets.image(filename, resolver=find_file)

    @Property(str, notify=artworkChanged)
    def artworkSource(self) -> str:
        path, _ = self._resolved_artwork(self._artwork_state())
        self._last_artwork_source = str(path) if path else None
        path = self._artwork_loader.request(path)
        return QUrl.fromLocalFile(str(path)).toString() if path else ""

    @Property(str, notify=artworkChanged)
    def artworkKind(self) -> str:
        return self._resolved_artwork(self._artwork_state())[1]

    @Property(bool, notify=artworkChanged)
    def hasCustomArtwork(self) -> bool:
        return self.artworkKind == "custom"

    @Property(str, notify=configurationChanged)
    def targetKind(self) -> str:
        state = self._state_port.state if self._state_port is not None else None
        return target_kind(state, CommandScope[self.scope])

    @Property(str, notify=configurationChanged)
    def engineType(self) -> str:
        if self._command_port is None:
            return "UNKNOWN"
        return self._command_port.control_profile.engine_type

    @Property(bool, notify=configurationChanged)
    def isSteam(self) -> bool:
        state = self._state_port.state if self._state_port is not None else None
        return equipment_flag(state, "is_steam")

    @Property(int, notify=stateChanged)
    def fuelLevel(self) -> int:
        state = self._state_port.state if self._state_port is not None else None
        level = getattr(state, "fuel_level_pct", None)
        return level if level is not None else -1

    @Property(int, notify=stateChanged)
    def waterLevel(self) -> int:
        state = self._state_port.state if self._state_port is not None else None
        level = getattr(state, "water_level_pct", None)
        return level if level is not None else -1

    @Property(bool, notify=configurationChanged)
    def isDiesel(self) -> bool:
        state = self._state_port.state if self._state_port is not None else None
        return equipment_flag(state, "is_diesel")

    @Property(bool, notify=configurationChanged)
    def isAcela(self) -> bool:
        return self._command_port is not None and self._command_port.controller_type_key == "a"

    @Property(bool, notify=configurationChanged)
    def isElectric(self) -> bool:
        return self._command_port is not None and self._command_port.controller_type_key == "l"

    @Property(bool, notify=configurationChanged)
    def isStandalonePassenger(self) -> bool:
        return (
            self.scope == "ENGINE" and self._command_port is not None and self._command_port.controller_type_key == "p"
        )

    @Property(bool, notify=configurationChanged)
    def isStandaloneFreight(self) -> bool:
        return (
            self.scope == "ENGINE" and self._command_port is not None and self._command_port.controller_type_key == "f"
        )

    @Property(bool, notify=configurationChanged)
    def isCrane(self) -> bool:
        return (
            self.scope == "ENGINE" and self._command_port is not None and self._command_port.controller_type_key == "r"
        )

    @Property(bool, notify=configurationChanged)
    def isTransformer(self) -> bool:
        return self._command_port is not None and self._command_port.is_transformer

    @Property(bool, notify=configurationChanged)
    def isAccessoryEngine(self) -> bool:
        return self._command_port is not None and self._command_port.is_accessory_engine

    @Slot(str, int)
    def accessoryEngineCommand(self, name: str, value: int) -> None:
        if self._command_port is not None:
            self._command_port.accessory_engine_command(name, value)

    @Property(bool, notify=configurationChanged)
    def isCab1(self) -> bool:
        return self._command_port is not None and self._command_port.is_cab1

    @Property(int, constant=True)
    def hornRepeatInterval(self) -> int:
        return DEFAULT_DURATION_INTERVAL_MSEC

    @Property(str, notify=stateChanged)
    def controlType(self) -> str:
        if self._command_port is None:
            return "NA"
        return self._command_port.control_profile.control_type

    @Property(list, notify=configurationChanged)
    def analogModes(self) -> list[str]:
        if self._command_port is None or self.isAccessoryEngine:
            return []
        if self.isCab1 or self.isCrane or self.isStandalonePassenger or self.isStandaloneFreight:
            return ["Horn"]
        modes = self._command_port.control_profile.analog_modes
        if self.isTransformer:
            return ["Brake"] if "Brake" in modes else []
        return list(modes)

    @Property(list, notify=stateChanged)
    def infoModel(self) -> list[dict]:
        """Mirror ControllerView's six-field state summary without GuiZero dependencies."""
        state = self._state_port.state if self._state_port is not None else None
        if state is None:
            return []

        speeds = getattr(state, "speeds", (None, None, None, None))
        speed_limit = speeds[2] if len(speeds) > 2 else None
        momentum = str(getattr(state, "momentum_text", "") or self._snapshot.momentum)
        labor = getattr(state, "labor", None)

        if bool(getattr(state, "is_legacy", False)):
            train_brake = getattr(state, "train_brake", None)
            brake = str(train_brake) if train_brake else "Off"
            smoke = str(getattr(state, "smoke_text", "") or "")
        else:
            brake = "NA"
            smoke = str(getattr(state, "smoke_text", "") or "")

        return [
            {"label": "Mom", "value": momentum},
            {"label": "Brake", "value": brake},
            {"label": "Smoke", "value": smoke},
            {"label": "Speed Lim", "value": "" if speed_limit is None else str(speed_limit)},
            {"label": "Effort", "value": "" if labor is None else str(labor)},
            {"label": "RPM", "value": self._snapshot.rpm_text},
        ]

    @Property("QVariantMap", notify=stateChanged)
    def stateEditValues(self) -> dict:
        state = self._state_port.state if self._state_port is not None else None
        smoke = getattr(state, "smoke_level", None)
        smoke_name = getattr(smoke, "name", "")
        smoke_values = {"SMOKE_OFF": 0, "SMOKE_ON": 1, "SMOKE_LOW": 1, "SMOKE_MEDIUM": 2, "SMOKE_HIGH": 3}
        return {
            "Mom": getattr(state, "momentum", None),
            "Brake": getattr(state, "train_brake", None),
            "Smoke": smoke_values.get(smoke_name),
            "Effort": getattr(state, "labor", None),
            "RPM": self._snapshot.rpm if self.supportsRpm and self._snapshot.rpm_text != "NA" else None,
        }

    @Property(bool, notify=configurationChanged)
    def supportsLabor(self) -> bool:
        return self._command_port is not None and self._command_port.supports_labor()

    @Property(bool, notify=configurationChanged)
    def supportsRpm(self) -> bool:
        return self._command_port is not None and self._command_port.supports_rpm()

    @Property(bool, notify=configurationChanged)
    def supportsSmoke(self) -> bool:
        return self._command_port is not None and not self.isAcela and self._command_port.supports_smoke()

    @Property(bool, notify=configurationChanged)
    def supportsMomentum(self) -> bool:
        return self.isAccessoryEngine or bool(
            self._command_port is not None and self._command_port.control_profile.supports_momentum
        )

    @Property(bool, notify=configurationChanged)
    def supportsTrainBrake(self) -> bool:
        return bool(self._command_port is not None and self._command_port.control_profile.supports_train_brake)

    @Property(bool, notify=configurationChanged)
    def supportsQuillingHorn(self) -> bool:
        return bool(self._command_port is not None and self._command_port.control_profile.supports_quilling_horn)

    @Property(bool, notify=configurationChanged)
    def supportsSpeedLimit(self) -> bool:
        return bool(self._command_port is not None and self._command_port.control_profile.supports_speed_limit)

    @Property(bool, notify=configurationChanged)
    def isLegacy(self) -> bool:
        return bool(self._command_port is not None and self._command_port.control_profile.is_legacy)

    @Property(bool, notify=configurationChanged)
    def hasThrottle(self) -> bool:
        return bool(self._command_port is not None and self._command_port.control_profile.has_throttle)

    @Property(int, notify=stateChanged)
    def speed(self) -> int:
        return self._snapshot.speed

    @Property(bool, notify=stateChanged)
    def rampActive(self) -> bool:
        state = self._state_port.state if self._state_port is not None else None
        return bool(getattr(state, "is_ramp_active", False))

    @Property(int, notify=stateChanged)
    def targetSpeed(self) -> int:
        return 199 if self._transformer_full_on else self._snapshot.target_speed

    @Property(int, notify=controllerThrottleChanged)
    def controllerThrottleSpeed(self) -> int:
        if self._controller_throttle_preview is not None:
            return self._controller_throttle_preview
        state = self._state_port.state if self._state_port is not None else None
        ramp = getattr(state, "ramp", None)
        return ramp.requested_speed if ramp is not None and ramp.is_active else self.speed

    def controller_throttle_pending(self) -> bool:
        if self._throttle_pending is None or self._state_port is None:
            return False
        state = self._state_port.state
        return self._throttle_pending(state.scope, state.tmcc_id)

    def _expire_controller_throttle_preview(self) -> None:
        if self.controller_throttle_pending():
            self._controller_throttle_preview_timer.start()
        else:
            self.previewControllerThrottle(None)

    def previewControllerThrottle(self, value: float | None, *, committed: bool = False) -> None:
        self._controller_throttle_preview_timer.stop()
        preview = None if value is None else round(value)
        changed = preview != self._controller_throttle_preview
        self._controller_throttle_preview = preview
        if committed:
            self._controller_throttle_preview_timer.start()
        if changed:
            self.controllerThrottleChanged.emit()

    @Property(int, notify=configurationChanged)
    def speedMax(self) -> int:
        return 199 if self.isTransformer and not self.isLegacy else self._snapshot.speed_max

    @Property(int, notify=configurationChanged)
    def commandSpeedMax(self) -> int:
        state = self._state_port.state if self._state_port is not None else None
        return 199 if self.isTransformer or (state is not None and state.is_legacy) else 31

    @Property(int, notify=configurationChanged)
    def speedLimitMax(self) -> int:
        state = self._state_port.state if self._state_port is not None else None
        maximum = getattr(state, "max_speed", None)
        protocol_maximum = self.commandSpeedMax
        return min(maximum, protocol_maximum) if maximum and maximum != 255 else protocol_maximum

    @Property(int, notify=stateChanged)
    def speedLimit(self) -> int:
        state = self._state_port.state if self._state_port is not None else None
        value = getattr(state, "speed_limit", None) if state is not None else None
        return int(value or 0)

    @Property(str, notify=stateChanged)
    def direction(self) -> str:
        return self._snapshot.direction

    @Property(int, notify=stateChanged)
    def momentum(self) -> int:
        return self._snapshot.momentum

    @Property(int, notify=stateChanged)
    def trainBrake(self) -> int:
        return self._snapshot.train_brake

    @Property(int, notify=stateChanged)
    def smoke(self) -> int:
        return self._snapshot.smoke

    @Property(int, notify=stateChanged)
    def labor(self) -> int:
        return self._snapshot.labor

    @Property(int, notify=stateChanged)
    def rpm(self) -> int:
        return self._snapshot.rpm

    @Slot(str, result=str)
    def panelTitle(self, key: str) -> str:
        return panel_title(key)

    @Slot(str, result=list)
    def panelModel(self, key: str) -> list[dict]:
        if self._command_port is None:
            return []
        type_key = self._command_port.controller_type_key
        model: list[dict] = []
        for item in panel_actions(key):
            if item.type_keys and type_key not in item.type_keys:
                continue
            if not self._command_port.supports_panel_command(item.command):
                continue
            hold_command = item.hold_command
            if hold_command and not self._command_port.supports_panel_command(hold_command):
                hold_command = ""
            icon_name = "rail_crossing.jpg" if item.command == "GRADE_CROSSING_SEQ" else ""
            model.append(
                {
                    "section": item.section,
                    "label": item.label,
                    "command": item.command,
                    "iconName": icon_name,
                    "iconSource": "",
                    "holdCommand": hold_command,
                    "holdThreshold": item.hold_threshold_ms,
                }
            )
        return model

    @Slot(str)
    def playDialog(self, command: str) -> None:
        if self._command_port is not None:
            self._command_port.play_dialog(command)

    @Slot(str)
    def triggerPanelCommand(self, command: str) -> None:
        if self._command_port is not None:
            self._command_port.send_panel_command(command)

    @Slot(int, int)
    def _on_relative_speed(self, generation: int, speed: int) -> None:
        if (
            generation != self._target_generation
            or not self.isCab1
            or self._relative_throttle_owner is not None
            or self._relative_controller_active
        ):
            return
        self._set_relative_speed(speed)
        if speed:
            self._relative_feedback_timer.start()
        else:
            self._relative_feedback_timer.stop()

    def _clear_relative_feedback(self) -> None:
        self._relative_feedback_timer.stop()
        if self._relative_throttle_owner is None:
            self._set_relative_speed(0)

    @Property(int, notify=relativeThrottleChanged)
    def relativeThrottleSpeed(self) -> int:
        return self._relative_speed

    @Property(bool, notify=relativeThrottleChanged)
    def relativeControllerThrottleActive(self) -> bool:
        return self._relative_controller_active

    def previewRelativeControllerThrottle(self, speed: int) -> None:
        """Display held joystick intent without waiting for command feedback."""
        self._relative_feedback_timer.stop()
        active = bool(speed)
        changed = self._relative_controller_active != active
        self._relative_controller_active = active
        if changed:
            self.relativeThrottleChanged.emit()
        self._set_relative_speed(speed)

    def _claim_relative_throttle(self, owner: QObject) -> bool:
        if not self.isCab1 or self._relative_throttle_owner is not None:
            return False
        self._clear_relative_feedback()
        self._relative_throttle_owner = owner
        return True

    @Slot(QObject)
    def beginRelativeThrottle(self, owner: QObject) -> None:
        if self._claim_relative_throttle(owner):
            self._relative_step_count = 0

    @Slot(QObject, int, bool)
    def pressRelativeStep(self, owner: QObject, delta: int, pointer_pressed: bool) -> None:
        if not self._claim_relative_throttle(owner):
            return
        if delta != self._relative_step_direction or monotonic() > self._relative_step_deadline:
            self._relative_step_count = 0
        self._relative_step_direction = delta
        self._set_relative_speed(delta)
        self._send_relative_speed()
        if pointer_pressed:
            self._relative_step_hold.start()
        else:
            self.cancelRelativeThrottle()

    def _hold_relative_step(self) -> None:
        speed = self._relative_step_direction * min(5, self._relative_step_count + 1)
        self._relative_step_count = 0
        self._set_relative_speed(speed)
        self._send_relative_speed()
        self._relative_throttle_timer.start()

    @Slot(QObject)
    def releaseRelativeStep(self, owner: QObject) -> None:
        if self._relative_throttle_owner is not owner:
            return
        if self._relative_step_hold.isActive():
            self._relative_step_count = min(5, self._relative_step_count + 1)
            self._relative_step_deadline = monotonic() + CAB1_STEP_TAP_GAP_MS / 1000
        self._end_relative_throttle()

    @Slot()
    def cancelRelativeThrottle(self) -> None:
        self.previewRelativeControllerThrottle(0)
        self._relative_step_count = 0
        self._end_relative_throttle()
        self._clear_relative_feedback()

    def _set_relative_speed(self, speed: int) -> None:
        if self._relative_speed != speed:
            self._relative_speed = speed
            self.relativeThrottleChanged.emit()

    @Slot(QObject, int)
    def moveRelativeThrottle(self, owner: QObject, speed: int) -> None:
        if self._relative_throttle_owner is not owner or speed == self._relative_speed:
            return
        self._set_relative_speed(speed)
        if not speed:
            self._relative_throttle_timer.stop()
            self._send_relative_speed()
        elif not self._relative_throttle_timer.isActive():
            self._send_relative_speed()
            self._relative_throttle_timer.start()

    def _send_relative_speed(self) -> None:
        self._command_port.set_relative_speed(self._relative_speed)

    @Slot(QObject)
    def endRelativeThrottle(self, owner: QObject) -> None:
        if self._relative_throttle_owner is owner:
            self._end_relative_throttle()

    def _end_relative_throttle(self) -> None:
        if self._relative_throttle_owner is not None:
            self._relative_throttle_owner = None
            self._relative_step_hold.stop()
            self._relative_throttle_timer.stop()
            self._set_relative_speed(0)

    @Slot()
    def toggleDirection(self) -> None:
        self.cancelControllerThrottle()
        if self._command_port is not None:
            self._command_port.toggle_direction()

    def cancelControllerThrottle(self) -> None:
        """Invalidate only an active Deck joystick gesture, including its pending release."""
        if self._throttle_canceler is not None and self._state_port is not None:
            self._throttle_canceler(self._state_port.state.scope, self._state_port.state.tmcc_id)
        if self._controller_throttle_engaged or self._controller_throttle_preview is not None:
            self._controller_throttle_generation += 1
            self._controller_throttle_engaged = False
            self.previewControllerThrottle(None)

    def sendControllerCommand(self, request) -> None:
        self.request_sender(request)

    def setControllerTargetSpeed(self, speed: int) -> None:
        """Retarget the same software ramp used by the legacy Deck joystick."""
        self.setSpeed(speed)

    @Slot(int)
    def setSpeed(self, speed: int) -> None:
        if self._command_port is not None and not (self.isStandalonePassenger or self.isStandaloneFreight):
            self._clear_full_on_display()
            self._command_port.set_speed(speed)

    @Slot(str, bool)
    def setSpeedPreset(self, name: str, with_dialog: bool) -> None:
        if self._command_port is not None and not (self.isStandalonePassenger or self.isStandaloneFreight):
            self._clear_full_on_display()
            self._command_port.set_speed_preset(name, with_dialog)

    @Slot(int, result=bool)
    def stepSpeed(self, delta: int) -> bool:
        if self._command_port is None or self.isStandalonePassenger or self.isStandaloneFreight:
            return False
        if self._command_port.step_speed(delta):
            self._clear_full_on_display()
            return True
        return False

    @Slot(int)
    def changeSpeed(self, delta: int) -> None:
        if self._command_port is not None and not (self.isStandalonePassenger or self.isStandaloneFreight):
            self._command_port.change_speed(delta)

    def _medium_momentum_key(self) -> str:
        return f"cab/medium_momentum/{self.scope}/{self.tmccId}"

    @Slot(result=int)
    def mediumMomentum(self) -> int:
        if not self.isLegacy:
            return 3
        current = self.stateEditValues["Mom"]
        default = current if current is not None and 1 <= current <= 6 else 3
        value = QSettings().value(self._medium_momentum_key(), default, type=int)
        return value if 1 <= value <= 6 else default

    @Slot(int)
    def setMomentumPreset(self, value: int) -> None:
        self.setMomentum(value)
        if self.isLegacy and 1 <= value <= 6:
            QSettings().setValue(self._medium_momentum_key(), value)

    @Slot(int)
    def setMomentum(self, value: int) -> None:
        self._command_port.set_momentum(value)

    @Slot(int)
    def setTrainBrake(self, value: int) -> None:
        self._command_port.set_train_brake(value)

    @Slot(int)
    def setSmoke(self, value: int) -> None:
        self._command_port.set_smoke(value)

    @Slot(int)
    def setLabor(self, value: int) -> None:
        self._command_port.set_labor(value)

    @Slot(int)
    def setRpm(self, value: int) -> None:
        self._command_port.set_rpm(value)

    @Slot(int)
    def setQuillingHorn(self, value: int) -> None:
        self._command_port.set_quilling_horn(value)

    @Slot(int)
    def setSpeedLimit(self, value: int) -> None:
        self._command_port.set_speed_limit(value)

    @Slot()
    def clearSpeedLimit(self) -> None:
        self._command_port.set_speed_limit(None)

    @Slot(str)
    def setDirection(self, direction: str) -> None:
        self.cancelControllerThrottle()
        self._command_port.set_direction(direction)

    @Slot(str)
    def triggerAction(self, key: str) -> None:
        action = cab_action(key)
        if action is not None and action.command in {
            "FORWARD_DIRECTION",
            "REVERSE_DIRECTION",
            "TOGGLE_DIRECTION",
            "STOP_IMMEDIATE",
            "EMERGENCY_STOP",
        }:
            self.cancelControllerThrottle()
        if self._command_port is None or not self._command_port.perform(key):
            return
        if key == "transformer_on":
            self._transformer_full_on = True
            self._notify_state_changed(force=True)
        elif key == "transformer_off":
            self._clear_full_on_display()

    def _clear_full_on_display(self) -> None:
        if self._transformer_full_on:
            self._transformer_full_on = False
            self._notify_state_changed(force=True)

    @Slot(str)
    def triggerHoldAction(self, key: str) -> None:
        action = cab_action(key)
        if action is not None and action.hold_kind == "command":
            self._command_port.perform_hold(action)

    @Slot()
    def bell(self) -> None:
        if self._command_port is not None:
            self._command_port.bell()

    @Slot(bool)
    def horn(self, active: bool) -> None:
        if self._command_port is not None:
            self._command_port.horn(active)

    @Slot(bool)
    def boost(self, active: bool) -> None:
        if self._command_port is not None:
            self._command_port.boost(active)

    @Slot(bool)
    def brake(self, active: bool) -> None:
        if self._command_port is not None:
            self._command_port.brake(active)

    @Slot()
    def stop(self) -> None:
        self.cancelControllerThrottle()
        self.cancelRelativeThrottle()
        if self._command_port is not None:
            self._command_port.stop()

    @Slot()
    def halt(self) -> None:
        PyTrainCabCommandAdapter.halt(request_sender=self.request_sender)

    @Slot(str, int, bool, bool, result=str)
    def powerForAddress(self, scope_name: str, tmcc_id: int, startup: bool, held: bool) -> str:
        """Use ordinary cab power actions without changing the displayed target."""
        if scope_name not in {CommandScope.ENGINE.name, CommandScope.TRAIN.name} or not 1 <= tmcc_id <= 9999:
            return "Enter a valid engine or train TMCC ID."
        scope = CommandScope[scope_name]
        state = self._target_state(scope, tmcc_id)
        if state is None or state.is_deleted:
            return f"{scope.label.title()} {tmcc_id} is not in the roster."
        frame = self._cab_cache.get(scope, tmcc_id) if self._cab_cache is not None else None
        target = (
            CachedCabStateAdapter(frame) if frame is not None else PyTrainCabStateAdapter(scope, tmcc_id, watch=False)
        )
        try:
            commands = (
                QueuedCabCommands(target, self.request_sender)
                if frame is not None
                else PyTrainCabCommandAdapter(target, request_sender=self.request_sender)
            )
            keys = (
                ("startup", "acela_startup", "transformer_on")
                if startup
                else ("shutdown", "acela_shutdown", "transformer_off")
            )
            action = next((cab_action(key) for key in keys if commands.supports_action(key)), None)
            if action is None:
                return "This equipment does not support that power action."
            sent = commands.perform_hold(action) if held and action.hold else commands.perform(action)
            return "" if sent else "This equipment does not support that power action."
        finally:
            if frame is None:
                target.shutdown()

    @Slot()
    def startup(self) -> None:
        self._command_port.startup()

    @Slot()
    def shutdown(self) -> None:
        self._command_port.shutdown()

    @Slot()
    def frontCoupler(self) -> None:
        self._command_port.front_coupler()

    @Slot()
    def rearCoupler(self) -> None:
        self._command_port.rear_coupler()

    @Slot()
    def smokeUp(self) -> None:
        self._command_port.smoke_up()

    @Slot()
    def smokeDown(self) -> None:
        self._command_port.smoke_down()

    @Slot()
    def volumeUp(self) -> None:
        self._command_port.volume_up()

    @Slot()
    def volumeDown(self) -> None:
        self._command_port.volume_down()

    @Slot()
    def rpmUp(self) -> None:
        self._command_port.rpm_up()

    @Slot()
    def rpmDown(self) -> None:
        self._command_port.rpm_down()

    @Slot()
    def engineerChatter(self) -> None:
        self._command_port.engineer_chatter()

    @Slot()
    def towerChatter(self) -> None:
        self._command_port.tower_chatter()
