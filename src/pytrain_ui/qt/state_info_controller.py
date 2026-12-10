"""Qt presentation and record actions for the inline StateInfo panel."""

from __future__ import annotations

from collections.abc import Callable
from copy import copy
from dataclasses import dataclass
import logging
from threading import Event, Thread
from time import monotonic
from weakref import WeakSet

from PySide6.QtCore import Property, QObject, Qt, Signal, Slot

from pytrain.db.accessory_state import AccessoryState
from pytrain.db.component_state import ComponentState, ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.engine_state import EngineState
from pytrain.db.irda_state import IrdaState
from pytrain.db.state_changes import StateChange
from pytrain.gui.controller.engine_add_session import EngineAddSession
from pytrain.gui.controller.engine_gui_conf import SENSOR_TRACK_OPTS
from pytrain.gui.controller.lcs_device_registry import ASC2, BPC2
from pytrain.gui.controller.lcs_id_map import occupants, occupants_of
from pytrain.pdi.amc2_req import Amc2Req
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import PdiCommand
from pytrain.pdi.irda_req import IrdaReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CONTROL_TYPE, LOCO_TYPE, SOUND_TYPE, CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum, TMCC1EngineCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum

from .background_tasks import BackgroundTasks
from .edit_baseline import CONFLICT_MESSAGE, REPLACED_MESSAGE, EditBaseline
from .snapshot_loader import SnapshotLoader
from .state_snapshot import detached_state
from .presentation import format_road_number, lcs_board_details

_FIELDS = (
    ("name", "Road Name", "road_name", None, None),
    ("number", "Road Number", "road_number", None, None),
    ("type", "Engine Type", "engine_type", LOCO_TYPE, "ENGINE_TYPE"),
    ("control", "Control Type", "control_type", CONTROL_TYPE, "CONTROL_TYPE"),
    ("sound", "Sound Type", "sound_type", SOUND_TYPE, "SOUND_TYPE"),
)
_READBACK_TIMEOUT = 10
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _ClearRequest:
    scope: CommandScope
    address: int
    state: ComponentState
    view_generation: int


def start_record_clear(work: Callable[[], None]) -> None:
    """Use a daemon worker so record cleanup never gates application shutdown."""
    Thread(target=work, name="PyCab record clear", daemon=True).start()


class _InfoReader:
    """Presentation calculations shared by inline callers and detached workers."""

    @staticmethod
    def _related_state(scope, address, **kwargs):
        return ComponentStateStore.get_state(scope, address, **kwargs)

    def _lookup(self):
        return self._related_state(self._scope, self._id, create=False)

    @staticmethod
    def _draft_state_for(state):
        return state

    @staticmethod
    def _rows(values) -> list[dict]:
        return [{"label": label, "value": str(value) if value not in (None, "") else "—"} for label, value in values]

    def _details(self, state: EngineState) -> tuple[list[dict], list[dict]]:
        speed, target, limit, maximum = state.speeds
        live = self._rows(
            (
                ("Speed", speed),
                ("Target speed", target),
                ("Speed limit", limit),
                ("Max speed", maximum),
                ("Direction", "Fwd" if state.is_forward else "Rev" if state.is_reverse else None),
                ("Smoke level", state.smoke_text),
                ("Momentum", state.momentum_text),
                ("Train brake", state.train_brake_label),
                ("Labor", state.labor_label),
                ("RPM", state.rpm_label),
                ("Coal level" if state.is_steam else "Fuel level", f"{state.fuel_level_pct}%"),
                ("Water level", f"{state.water_level_pct}%"),
            )
        )
        if self._scope == CommandScope.TRAIN:
            membership = self._rows(
                (
                    ("Lead engine ID", state.head_tmcc_id or None),
                    ("Engines", state.num_engines),
                    ("Linked cars", state.num_train_linked),
                    ("Accessories", state.num_accessories),
                )
            )
        else:
            train = (
                self._related_state(CommandScope.TRAIN, state.train_tmcc_id, create=False)
                if state.train_tmcc_id
                else None
            )
            component = train.get_consist_component(state.tmcc_id) if train else None
            membership = self._rows(
                (
                    ("Train TMCC ID", state.train_tmcc_id or None),
                    ("Consist position", component.position if component else None),
                    ("Consist direction", component.direction if component else None),
                )
            )
        return live, membership

    @staticmethod
    def _accessory_identity(state: AccessoryState) -> tuple[str, str]:
        data = state.comp_data
        reported_name = state.road_name if state.is_road_name else ""
        reported_number = state.road_number if state.is_road_number else ""
        saved_name = (data.road_name or "") if data else ""
        # Use the layout's reported identity when it differs from the cached Base record.
        # When they agree apart from capitalization, preserve the spelling in the record.
        name = saved_name if not reported_name or saved_name.casefold() == reported_name.casefold() else reported_name
        number = reported_number or (data.road_number or "" if data else "")
        return name, format_road_number(number)

    def _edit_values(self, state, scope=None):
        """Capture only editable Base metadata, excluding operating state and UI overlays."""
        scope = scope or self._scope
        data = state.comp_data if state is not None else None
        result = {}
        for key, _label, attribute, _options, _command in _FIELDS:
            if scope == CommandScope.ACC and key not in {"name", "number"}:
                continue
            if scope == CommandScope.TRAIN and key in {"control", "sound"}:
                continue
            value = getattr(data, attribute, None) if data is not None else None
            result[key] = format_road_number(value) if key == "number" else (value or "") if key == "name" else value
        return result

    def _verify_edit_target(self, baseline, scope, address):
        # Request preparation may have waited while the record at this address changed.
        current = ComponentStateStore.get_state(scope, address, create=False)
        baseline.require_current(
            current if current is not None and not current.is_deleted else None, self._edit_values(current, scope)
        )

    def _identity(self, state, inline_identity: bool = False) -> list[dict]:
        rows = []
        accessory_identity = {}
        if inline_identity:
            name, number = self._accessory_identity(state) if state is not None else ("", "")
            # Match the badge's effective number without putting its address fallback
            # into raw edit baselines, missing-metadata reads, or identity writes.
            if not number and state is not None:
                number = format_road_number(state.road_number)
            accessory_identity = {"name": name, "number": number} | self._accessory_saved_values
        for key, label, attribute, options, _ in _FIELDS:
            if self._scope == CommandScope.ACC and key not in {"name", "number"}:
                continue
            if self._scope == CommandScope.TRAIN and key in {"control", "sound"}:
                continue
            value = (
                self._draft.values[key] if self._draft else accessory_identity.get(key, getattr(state, attribute, None))
            )
            if key == "number":
                value = format_road_number(value)
            display = (options.get(value, "—") if options else value) or "—"
            if key == "sound" and value == 0:
                display = "No Sound"
            rows.append(
                {
                    "key": key,
                    "label": label,
                    "value": value,
                    "display": str(display),
                    "options": [
                        {"value": code, "label": "No Sound" if key == "sound" and code == 0 else name}
                        for code, name in options.items()
                    ]
                    if options
                    else [],
                }
            )
        return rows

    def _amc2_configuration(self, state) -> list[dict]:
        if self._scope != CommandScope.ACC:
            return []
        device = next(
            (item for item in occupants_of(self._id, scope=CommandScope.ACC) if item.device.key == "amc2"),
            None,
        )
        is_amc2_state = isinstance(state, AccessoryState) and state.is_amc2
        if device is None and not is_amc2_state:
            return []
        config = device.config if device is not None and isinstance(device.config, Amc2Req) else None
        address_type = config.access_type if config else None
        rows = [
            ("Device", "AMC2"),
            ("TMCC ID", device.base_id if device else self._id),
            ("Address Type", address_type.name if address_type is not None else None),
        ]
        if config is not None:
            motors = (config.motor1, config.motor2)
        elif is_amc2_state:
            motors = (state.get_motor(1), state.get_motor(2))
        else:
            motors = ()
        for number, motor in enumerate(motors, 1):
            if motor is not None:
                rows.extend(
                    (
                        (f"Motor {number} Output Type", motor.output_type.label),
                        (f"Motor {number} Restore", "On" if motor.restore else "Off"),
                    )
                )
        return self._rows(rows)

    def _sensor_configuration(self, state: IrdaState) -> list[dict]:
        config = next(
            (
                item.config
                for item in occupants_of(self._id, scope=CommandScope.ACC)
                if item.device.key == "sensor_track" and isinstance(item.config, IrdaReq)
            ),
            None,
        )
        sequence = state.sequence if state.sequence is not None else config.sequence if config is not None else None
        action = next(
            (label for label, value in SENSOR_TRACK_OPTS if sequence is not None and value == sequence.value), None
        )
        right_to_left = config.loco_rl if config is not None else None
        left_to_right = config.loco_lr if config is not None else None
        return self._rows(
            (
                ("Device", "IR Sensor Track"),
                ("TMCC ID", self._id),
                ("Address Type", self._scope.name),
                ("Action", action),
                ("Engine ID Right ➟ Left", "Any" if right_to_left == 255 else right_to_left),
                ("Engine ID Left ➟ Right", "Any" if left_to_right == 255 else left_to_right),
            )
        )

    def _relay_configuration(self, state) -> tuple[str, list[dict], AccessoryState | None]:
        if self._scope != CommandScope.ACC or self._device_kind not in {"", "ASC2", "BPC2"}:
            return "", [], state
        device = None
        if self._device_kind:
            device = ASC2 if self._device_kind == "ASC2" else BPC2
        elif isinstance(state, AccessoryState):
            if state.is_asc2:
                device = ASC2
            elif state.is_bpc2:
                device = BPC2
        if device is None:
            return "", [], state

        occupant = next(
            (item for item in occupants_of(self._id, scope=CommandScope.ACC) if item.device.key == device.key),
            None,
        )
        board_state = occupant.state if occupant is not None and occupant.state is not None else state
        base_id = occupant.base_id if occupant is not None else getattr(state, "parent_id", None)
        port = occupant.port_index if occupant is not None else getattr(state, "port", None)
        mode = occupant.mode if occupant is not None else device.mode_for_pdi_mode(getattr(state, "mode", None))
        config = occupant.config if occupant is not None else None
        mode_label = None
        if mode is not None:
            address_type, _, description = mode.name.partition(" (")
            name = description.removesuffix(")").capitalize() if description else f"{mode.ports} ID"
            if not description and mode.ports != 1:
                name += "s"
            mode_label = f"{mode.pdi_mode} — {name} ({address_type})"
        rows = [
            ("Device", device.label),
            ("Base TMCC ID", base_id),
            ("Address Type", self._scope.name if mode is not None else None),
            ("Port", port),
            ("Mode", mode_label),
        ]
        if device is ASC2:
            delay = config.delay if isinstance(config, Asc2Req) else None
            rows.append(("Delay", f"{delay:g} s" if delay is not None else None))
        else:
            restore = ("On" if config.restore else "Off") if isinstance(config, Bpc2Req) else None
            rows.append(("Restore on Power-Up", restore))
        return device.label, self._rows(rows), board_state

    def _render(self, editor_open):
        state = self._lookup()
        draft = self._draft
        ready = False
        status = ""
        if draft:
            if state is not None:
                draft.refresh(self._draft_state_for(state))
            if self._pending is not None:
                if draft.baseline and all(
                    str(draft.baseline.get(key) or "0").zfill(4) == str(value).zfill(4)
                    if key == "number"
                    else draft.baseline.get(key) == value
                    for key, value in self._pending.items()
                ):
                    ready = True
                elif monotonic() >= self._waiting_until:
                    self._pending = None
                    self._error = "Base 3 has not confirmed the record. Check the connection or retry Add Engine."
            elif draft.discovery_complete and not editor_open:
                ready = True
            if ready:
                # Cab selection can synchronously refresh this controller again.
                # Retire the draft and publish its completed model before signaling.
                self._draft = draft = None
                self._pending = None
                self._waiting_until = 0
                self._error = ""
            elif self._pending is not None:
                status = "Waiting for Base 3 to confirm the engine record…"
            elif not draft.can_create:
                status = "Waiting for a Base 3 record for this four-digit address. Use Set Address to start discovery."
            else:
                status = "Edit the engine details, then select Add Engine."
        elif state is None:
            status = "This address is not in the roster."

        live, membership = (
            self._details(state) if isinstance(state, EngineState) and state.comp_data is not None else ([], [])
        )
        irda_state = (
            self._related_state(CommandScope.IRDA, self._id, create=False)
            if self._scope == CommandScope.ACC and self._device_kind in {"", "SENSOR"}
            else None
        )
        sensor_track = isinstance(irda_state, IrdaState) and not irda_state.is_deleted
        lcs_configuration = (
            self._amc2_configuration(state) if not sensor_track and self._device_kind in {"", "AMC2"} else []
        )
        lcs_device_type = "AMC2" if lcs_configuration else ""
        board_state = irda_state if sensor_track else state
        if sensor_track:
            lcs_device_type = "IR Sensor Track"
            lcs_configuration = self._sensor_configuration(irda_state)
        elif not lcs_configuration:
            lcs_device_type, lcs_configuration, board_state = self._relay_configuration(state)
        lcs_identity = bool(sensor_track or lcs_configuration)
        inline_identity = lcs_identity or (self._scope == CommandScope.ACC and self._device_kind == "TMCC")
        board = lcs_board_details(board_state, known_device=lcs_identity)
        if lcs_identity and state is None:
            status = ""
        model = {
            "scopeTitle": self._scope.title,
            "tmccId": self._id,
            "creating": draft is not None,
            "unsaved": bool(draft and draft.edited and self._pending is None),
            "canCreate": bool(draft and draft.can_create and self._pending is None),
            "canClear": bool(
                not draft
                and not lcs_identity
                and state
                and state.is_deletable
                and self._clear_request is None
                and not self._shutdown.is_set()
            ),
            "lcsConfiguration": lcs_configuration,
            "lcsDeviceType": lcs_device_type,
            "lcsBoard": board,
            "inlineIdentity": inline_identity,
            "sensorTrack": sensor_track,
            "editable": bool(self._pending is None and (draft or lcs_identity or (state and state.comp_data))),
            "busy": self._pending is not None,
            "status": self._error or status,
            "identity": self._identity(state, inline_identity) if state or draft or inline_identity else [],
            "live": live,
            "membership": membership,
            "bluetoothId": state.bt_id if isinstance(state, EngineState) and self._scope == CommandScope.ENGINE else "",
            "record": " ".join(part for part in ("4D" if state.is_d4 else "", state.record_no_label) if part)
            if isinstance(state, EngineState)
            else "",
        }
        return model, ready


class _InfoReadContext(_InfoReader):
    """Own a draft copy and immutable view identity; never read a Qt property."""

    def __init__(self, owner, editor_open):
        self.generation = owner._view_generation
        self.revision = owner._read_revision
        self.editor_open = editor_open
        for name in (
            "_scope",
            "_id",
            "_device_kind",
            "_waiting_until",
            "_error",
            "_clear_request",
            "_shutdown",
            "_creating_requested",
        ):
            setattr(self, name, getattr(owner, name))
        self._pending = dict(owner._pending) if owner._pending is not None else None
        self._accessory_saved_values = dict(owner._accessory_saved_values)
        self._draft = copy(owner._draft) if owner._draft is not None else None
        if self._draft is not None:
            self._draft.values = dict(self._draft.values)
            self._draft.baseline = dict(self._draft.baseline)
            self._draft.edited = set(self._draft.edited)
        self._states = {}
        self._live_states = {}
        self.model, self.ready, self.query_identity = {}, False, False

    def _related_state(self, scope, address, **_kwargs):
        key = (scope, address)
        if key not in self._states:
            live = self._live_states[key] = ComponentStateStore.get_state(scope, address, create=False)
            self._states[key] = detached_state(live)
        return self._states[key]

    def _draft_state_for(self, state):
        return self._live_states.get((state.scope, state.tmcc_id)) or state

    def read(self):
        state = self._lookup()
        if self._creating_requested:
            live = self._live_states.get((self._scope, self._id))
            self._draft = EngineAddSession(live or ComponentStateDict(self._scope)[self._id], awaiting_discovery=True)
            self._creating_requested = False
        self.edit_record = (
            self._live_states.get((self._scope, self._id)) if state is not None and not state.is_deleted else None
        )
        self.edit_values = self._edit_values(state)
        self.model, self.ready = self._render(self.editor_open)
        self.query_identity = (
            self.model["inlineIdentity"]
            and 1 <= self._id <= 98
            and (state is None or not all(self._accessory_identity(state)))
        )
        return self


class StateInfoController(QObject, _InfoReader):
    actionFinished = Signal(str, str)
    changed = Signal()
    refreshRequested = Signal()
    editReloaded = Signal()
    recordReady = Signal(str, int)
    recordCleared = Signal(str, int)
    _deletionReceived = Signal(object)
    _clearCompleted = Signal(object, bool, str, bool, bool)

    def __init__(
        self,
        *,
        submit: Callable[[Callable[[], None]], None] = start_record_clear,
        action_submit=None,
        background_refresh: bool = False,
    ) -> None:
        super().__init__()
        self._tasks = BackgroundTasks(self)
        self._submit_action = action_submit or self._tasks.submit
        self._action = None
        self._submit_clear = submit
        self._clear_request: _ClearRequest | None = None
        self._clear_deletion_seen = False
        self._handled_deletions = WeakSet()
        self._record_state = None
        self._edit_baseline = None
        self._reload_requested = False
        self._view_generation = 0
        self._read_revision = 0
        self._read_context = None
        self._creating_requested = False
        self._identity_query_generation = -1
        self._snapshot_loader = SnapshotLoader(self._read_info, self) if background_refresh else None
        if self._snapshot_loader is not None:
            self._snapshot_loader.ready.connect(self._apply_info)
        self._availability_loader = SnapshotLoader(self._read_availability, self) if background_refresh else None
        self._known_engine_records, self._accessory_addresses = (
            self._read_availability() if background_refresh else (set(), {})
        )
        if self._availability_loader is not None:
            self._availability_loader.ready.connect(self._apply_availability)
        self._shutdown = Event()
        self._clearCompleted.connect(self._on_clear_completed, Qt.ConnectionType.QueuedConnection)
        self._scope = CommandScope.ENGINE
        self._id = 0
        self._device_kind = ""
        self._adding_accessory = False
        self._draft: EngineAddSession | None = None
        self._waiting_until = 0.0
        self._pending: dict | None = None
        self._error = ""
        self._model: dict = {}
        self._accessory_saved_values: dict[str, str] = {}
        self._deletionReceived.connect(self._on_record_deleted, Qt.ConnectionType.QueuedConnection)

    def receive_record_deletion(self, state: ComponentState) -> None:
        self._deletionReceived.emit(state)

    @Slot(object)
    def _on_record_deleted(self, state: ComponentState) -> None:
        if self._shutdown.is_set() or state in self._handled_deletions:
            return
        if self._clear_request is not None and self._clear_request.state is state:
            self._clear_deletion_seen = True
            return

        def check():
            current = ComponentStateStore.get_state(state.scope, state.tmcc_id, create=False)
            return current is None

        if self._snapshot_loader is not None:
            self._tasks.submit(check, lambda missing, error: self._finish_deleted(state, missing and error is None))
        else:
            self._finish_deleted(state, check())

    def _finish_deleted(self, state: ComponentState, missing: bool) -> None:
        if self._shutdown.is_set() or not missing or state in self._handled_deletions:
            return
        if self._clear_request is not None and self._clear_request.state is state:
            self._clear_deletion_seen = True
            return
        self._handled_deletions.add(state)
        if self._edit_baseline is not None and self._scope == state.scope and self._id == state.tmcc_id:
            # External deletion must not discard a visible editor or its local draft.
            self.refreshRequested.emit()
            return
        self.recordCleared.emit(state.scope.name, state.tmcc_id)

    def _lookup(self):
        return ComponentStateStore.get_state(self._scope, self._id, create=False)

    @Property("QVariantMap", notify=changed)
    def model(self) -> dict:
        return self._model

    @Slot(object)
    def applyStateChanges(self, changes: frozenset[StateChange]) -> None:
        """Ask the visible editor to refresh only after its record changes."""
        if self._shutdown.is_set() or not self._id:
            return
        if any(change.scope == self._scope and change.address == self._id for change in changes):
            self.refreshRequested.emit()

    @Slot(int, result=bool)
    def needsEngineRecord(self, tmcc_id: int) -> bool:
        if self._snapshot_loader is not None:
            return tmcc_id not in self._known_engine_records
        state = ComponentStateStore.get_state(CommandScope.ENGINE, tmcc_id, create=False)
        return state is None or not state.is_user_defined

    @Slot(str, int, bool)
    @Slot(str, int, bool, str)
    def openFor(self, scope: str, tmcc_id: int, create: bool, device_kind: str = "") -> None:
        self._view_generation += 1
        generation = self._view_generation
        self._action = None
        self._scope = CommandScope[scope]
        self._id = tmcc_id
        self._device_kind = device_kind
        self._adding_accessory = create and self._scope == CommandScope.ACC and tmcc_id == 0
        self._accessory_saved_values.clear()
        self._edit_baseline = None
        self._reload_requested = False
        self._record_state = None
        self._draft = None
        self._pending = None
        self._waiting_until = 0
        self._error = ""
        if self._snapshot_loader is not None:
            self._creating_requested = (
                create and self._scope == CommandScope.ENGINE and 1 <= tmcc_id <= 9999 and tmcc_id != 99
            )
            self._model = {
                "scopeTitle": self._scope.title,
                "tmccId": tmcc_id,
                "creating": self._creating_requested,
                "status": "Loading…",
                "editable": False,
            }
            self.changed.emit()
            self.refresh(False)
            return
        state = self._lookup() if tmcc_id else None
        if create and self._scope == CommandScope.ENGINE and 1 <= tmcc_id <= 9999 and tmcc_id != 99:
            self._draft = EngineAddSession(state or ComponentStateDict(self._scope)[tmcc_id], awaiting_discovery=True)
        self.refresh(False)
        if generation != self._view_generation:
            return
        if self._model["inlineIdentity"] and 1 <= tmcc_id <= 98:
            if state is None or not all(self._accessory_identity(state)):
                self._start_action(
                    "read", lambda: BaseReq(tmcc_id, PdiCommand.BASE_MEMORY, scope=CommandScope.ACC).send()
                )

    @Slot()
    def close(self) -> None:
        self._view_generation += 1
        self._action = None
        self._read_context = None
        self._record_state = None
        self._creating_requested = False
        self._adding_accessory = False
        self._draft = None
        self._pending = None
        self._waiting_until = 0
        self._id = 0
        self._edit_baseline = None
        self._reload_requested = False
        self._accessory_saved_values.clear()
        self._model = {}
        self.changed.emit()

    def shutdown(self) -> None:
        """Ignore worker completions after exit without waiting for record cleanup."""
        self._shutdown.set()
        if self._snapshot_loader is not None:
            self._snapshot_loader.close()
        if self._availability_loader is not None:
            self._availability_loader.close()
        self._tasks.close()
        self.close()

    def _start_action(self, kind, work, complete=None) -> bool:
        if self._shutdown.is_set() or self._action is not None:
            return False
        generation = self._view_generation
        token = object()
        self._action = token
        self._read_revision += 1
        self._error = ""
        self.refresh(False)
        accepted = [True]

        def finished(value, error):
            if self._shutdown.is_set() or generation != self._view_generation or self._action is not token:
                return
            self._action = None
            self._read_revision += 1
            accepted[0] = error is None
            self._error = str(error) or "Unable to complete this operation." if error is not None else ""
            if error is None and complete is not None:
                complete(value)
            if generation == self._view_generation:
                self.refresh(True)
                self.actionFinished.emit(kind, self._error)

        try:
            self._submit_action(work, finished)
        except Exception as exc:
            finished(None, exc)
        return accepted[0]

    @Slot(bool)
    def refresh(self, editor_open: bool) -> None:
        if self._action is not None:
            model = dict(self._model, editable=False, canCreate=False, canClear=False, busy=True, status="Working…")
            if model != self._model:
                self._model = model
                self.changed.emit()
            return
        if self._adding_accessory:
            model = {
                "scopeTitle": self._scope.title,
                "tmccId": 0,
                "addingAccessory": True,
                "inlineIdentity": True,
                "editable": True,
                "status": self._error,
            }
            if model != self._model:
                self._model = model
                self.changed.emit()
            return
        if not self._id:
            return
        clearing = self._clear_request
        if clearing is not None and clearing.view_generation == self._view_generation:
            # The worker may hold the state lock. Preserve displayed fields instead
            # of reading that state from the GUI's periodic refresh timer.
            model = dict(
                self._model,
                canClear=False,
                editable=False,
                busy=True,
                status=f"Clearing {clearing.scope.title} {clearing.address}…",
            )
            if model != self._model:
                self._model = model
                self.changed.emit()
            return
        if self._snapshot_loader is not None:
            self._read_context = _InfoReadContext(self, editor_open)
            self._snapshot_loader.refresh()
            return
        model, ready = self._render(editor_open)
        state = self._lookup()
        self._record_state = state if state is not None and not state.is_deleted else None
        self._publish(model, ready, record=self._record_state, values=self._edit_values(state))

    def _with_edit_conflicts(self, model, record, values):
        if self._draft is not None or self._adding_accessory:
            return model
        if self._edit_baseline is None:
            if not model.get("editable"):
                return model
            self._edit_baseline = EditBaseline(record, values)
        conflicts = self._edit_baseline.conflicts(record, values)
        for key in tuple(self._accessory_saved_values):
            if key not in self._edit_baseline.pending or key in conflicts:
                self._accessory_saved_values.pop(key, None)
        if "record" in conflicts:
            # Preserve the existing field definitions when a record disappears.
            model = dict(
                model,
                identity=model.get("identity") or self._model.get("identity", []),
                inlineIdentity=self._model.get("inlineIdentity", False),
            )
        return dict(
            model,
            conflicts=conflicts,
            conflictMessage=(REPLACED_MESSAGE if "record" in conflicts else CONFLICT_MESSAGE) if conflicts else "",
            canClear=bool(model.get("canClear") and not conflicts),
        )

    @Slot()
    def reloadEdit(self):
        """Explicitly replace the captured baseline; the view resets drafts on editReloaded."""
        self._edit_baseline = None
        self._accessory_saved_values.clear()
        self._error = ""
        self._read_revision += 1
        self._reload_requested = True
        self.refresh(True)

    def _publish(self, model, ready=False, *, record=None, values=None) -> None:
        generation = self._view_generation
        if values is not None:
            model = self._with_edit_conflicts(model, record, values)
        if model != self._model:
            self._model = model
            self.changed.emit()
        if self._reload_requested and generation == self._view_generation:
            self._reload_requested = False
            self.editReloaded.emit()
        if ready and generation == self._view_generation:
            self.recordReady.emit(self._scope.name, self._id)

    def _read_info(self):
        context = self._read_context
        return context.read() if context is not None else None

    @Slot(object)
    def _apply_info(self, context) -> None:
        if (
            context is None
            or self._shutdown.is_set()
            or context.generation != self._view_generation
            or context.revision != self._read_revision
            or self._action is not None
            or self._clear_request is not None
            and self._clear_request.view_generation == self._view_generation
        ):
            return
        self._record_state = context.edit_record
        self._draft = context._draft
        self._pending = context._pending
        self._waiting_until = context._waiting_until
        self._error = context._error
        self._creating_requested = context._creating_requested
        self._publish(context.model, context.ready, record=context.edit_record, values=context.edit_values)
        if (
            context.generation == self._view_generation
            and context.query_identity
            and self._identity_query_generation != self._view_generation
        ):
            self._identity_query_generation = self._view_generation
            address = self._id
            self._start_action("read", lambda: BaseReq(address, PdiCommand.BASE_MEMORY, scope=CommandScope.ACC).send())

    @Slot()
    def refreshAvailability(self) -> None:
        if self._availability_loader is not None:
            self._availability_loader.refresh()

    @staticmethod
    def _read_availability() -> tuple:
        known = set()
        for state in ComponentStateStore.get().get_all(CommandScope.ENGINE):
            with state.synchronizer:
                if not state.is_deleted and state.is_user_defined:
                    known.add(state.tmcc_id)
        # One registry scan serves every keypad address. Scanning the complete
        # registry separately for all 98 keys creates quadratic CPU contention.
        modules = occupants(scope=CommandScope.ACC)
        addresses = {
            address: StateInfoController._accessory_address_status(address, known_occupants=modules)
            for address in range(1, 99)
        }
        return known, addresses

    @Slot(object)
    def _apply_availability(self, snapshot) -> None:
        if not self._shutdown.is_set():
            self._known_engine_records, self._accessory_addresses = snapshot

    @Slot(int, result=str)
    def accessoryAddressStatus(self, tmcc_id: int) -> str:
        if self._snapshot_loader is not None:
            return self._accessory_addresses.get(tmcc_id, "invalid")
        return self._accessory_address_status(tmcc_id)

    @staticmethod
    def _accessory_address_status(tmcc_id: int, *, known_occupants=None) -> str:
        if not 1 <= tmcc_id <= 98:
            return "invalid"
        scope = CommandScope.ACC
        state = ComponentStateStore.get_state(scope, tmcc_id, create=False)
        sensor = ComponentStateStore.get_state(CommandScope.IRDA, tmcc_id, create=False)
        if (
            isinstance(sensor, IrdaState)
            and not sensor.is_deleted
            or isinstance(state, AccessoryState)
            and state.is_lcs
            or (
                occupants_of(tmcc_id, scope=scope)
                if known_occupants is None
                else any(module.claims(tmcc_id) for module in known_occupants)
            )
        ):
            return "lcs"
        return "existing" if state is not None and not state.is_deleted else "available"

    @Slot(int, str, str, bool, result=bool)
    def addAccessory(self, tmcc_id: int, road_name: str, road_number: str, overwrite: bool) -> bool:
        if not self._adding_accessory or self._action is not None:
            return False
        name, number = road_name.strip(), road_number.strip()
        if not 1 <= tmcc_id <= 98:
            self._error = "Enter a TMCC ID from 1 to 98."
        elif not 1 <= len(name) <= 31:
            self._error = "Road Name must contain 1 to 31 characters."
        elif not number.isascii() or not number.isdecimal() or len(number) > 4:
            self._error = "Road Number must contain one to four digits."
        else:
            self._error = ""
        if self._error:
            self.refresh(True)
            return False

        def work():
            address_status = self._accessory_address_status(tmcc_id)
            if address_status == "lcs":
                raise ValueError("This address belongs to an LCS device. Edit its identity from the roster.")
            if address_status == "existing" and not overwrite:
                raise ValueError(f"Accessory {tmcc_id} already exists.")
            scope = CommandScope.ACC
            CommandReq.build(TMCC1AuxCommandEnum.SET_ADDRESS, address=tmcc_id, scope=scope).send()
            state = ComponentStateStore.get_state(scope, tmcc_id, create=True)
            if state.comp_data is None:
                state.initialize(scope, tmcc_id)
            data = state.comp_data
            BaseReq.process_sync_reqs([data.set_road_name_req(name), data.set_road_number_req(int(number)), state])

        def complete(_value):
            self._adding_accessory = False
            self.recordReady.emit(CommandScope.ACC.name, tmcc_id)

        return self._start_action("add", work, complete)

    @Slot("QVariantMap", result=bool)
    def saveAccessoryIdentity(self, edits: dict) -> bool:
        if self._adding_accessory or not self._model.get("editable") or not self._model.get("inlineIdentity"):
            return False
        if edits.keys() - {"name", "number"}:
            return False
        changes = {}
        try:
            if "name" in edits:
                name = edits["name"].strip()
                if len(name) > 31:
                    raise ValueError("Road Name must contain no more than 31 characters.")
                changes["name"] = name
            if "number" in edits:
                number = edits["number"].strip()
                if number and (not number.isascii() or not number.isdigit() or len(number) > 4):
                    raise ValueError("Road Number must contain no more than four digits.")
                changes["number"] = number.zfill(4) if number else ""
        except ValueError as exc:
            self._error = str(exc)
            self.refresh(True)
            return False
        address = self._id
        baseline = self._edit_baseline.snapshot() if self._edit_baseline is not None else None

        def work():
            state = ComponentStateStore.get_state(CommandScope.ACC, address, create=False)
            if baseline is not None:
                baseline.require_current(
                    state if state is not None and not state.is_deleted else None,
                    self._edit_values(state, CommandScope.ACC),
                )
            current = dict(zip(("name", "number"), self._accessory_identity(state) if state else ("", "")))
            updates = {key: value for key, value in changes.items() if value != current[key]}
            if updates:
                if state is None:
                    state = ComponentStateStore.get_state(CommandScope.ACC, address)
                if baseline is not None and baseline.record is None:
                    baseline.accept({}, created_record=state)
                if state.comp_data is None:
                    state.initialize(CommandScope.ACC, address)
                data = copy(state.comp_data)
                requests = []
                if "name" in updates:
                    requests.append(data.set_road_name_req(updates["name"]))
                if "number" in updates:
                    requests.append(data.set_road_number_req(int(updates["number"]) if updates["number"] else None))
                if baseline is not None:
                    self._verify_edit_target(baseline, CommandScope.ACC, address)
                BaseReq.process_sync_reqs([*requests, state], deduplicate_writes=True)
            return updates, state

        def complete(result):
            updates, state = result
            self._accessory_saved_values.update(updates)
            if self._edit_baseline is not None:
                self._edit_baseline.accept(updates, created_record=state)

        return self._start_action("identity", work, complete)

    @Slot(str, str, result=bool)
    def edit(self, key: str, text: str) -> bool:
        if not self._model.get("editable") or self._model.get("inlineIdentity"):
            return False
        field = next((field for field in _FIELDS if field[0] == key), None)
        if field is None or key not in {row["key"] for row in self._model["identity"]}:
            return False
        _, _, attribute, options, command = field
        try:
            value = text.strip()
            if options:
                value = int(value)
                if value not in options:
                    raise ValueError("Choose a value from the list.")
            elif key == "name" and (len(value) > 31 or (self._draft and not value)):
                raise ValueError("Road Name must contain 1 to 31 characters.")
            elif key == "number":
                if not value and not self._draft:
                    value = "0"
                if not value.isascii() or not value.isdigit() or len(value) > 4:
                    raise ValueError("Road Number must be a number from 0 to 9999.")
                value = value.zfill(4)

            if self._draft:
                current = self._draft.values[key]
                if key == "number":
                    current = str(current).zfill(4)
                if value != current:
                    self._draft.edit(key, value)
                    self._read_revision += 1
                self._error = ""
                self.refresh(True)
                return True
            scope, address = self._scope, self._id
            baseline = self._edit_baseline.snapshot() if self._edit_baseline is not None else None

            def work():
                state = ComponentStateStore.get_state(scope, address, create=False)
                if baseline is not None:
                    baseline.require_current(
                        state if state is not None and not state.is_deleted else None, self._edit_values(state, scope)
                    )
                if state is None or state.comp_data is None or state.is_deleted:
                    raise ValueError("The record is no longer available.")
                current = getattr(state, attribute)
                if key == "number":
                    current = format_road_number(current)
                if value != current:
                    if command:

                        def before_send():
                            if baseline is not None:
                                self._verify_edit_target(baseline, scope, address)

                        BaseReq.do_update_field(command, value, state, do_async=False, before_send=before_send)
                    else:
                        data = copy(state.comp_data)
                        request = (
                            data.set_road_name_req(value) if key == "name" else data.set_road_number_req(int(value))
                        )
                        if baseline is not None:
                            self._verify_edit_target(baseline, scope, address)
                        BaseReq.process_sync_reqs([request, state], deduplicate_writes=True)
                return {key: value}

            def complete(updates):
                if self._edit_baseline is not None:
                    self._edit_baseline.accept(updates)

            return self._start_action("field", work, complete)
        except (AssertionError, OSError, RuntimeError, ValueError) as exc:
            self._error = str(exc) or "Unable to save this field to Base 3."
            self.refresh(True)
            return False

    @Slot(int, result=str)
    def programEngineAddress(self, tmcc_id: int) -> str:
        if not 1 <= tmcc_id <= 9999 or tmcc_id == 99:
            return "Enter an engine address from 1 to 9999, excluding 99."
        if not self._start_action("address", lambda: self._program_engine_address(tmcc_id)):
            return self._error or "Another record operation is in progress."
        return ""

    @staticmethod
    def _program_engine_address(tmcc_id: int) -> None:
        scope = CommandScope.ENGINE
        state = ComponentStateStore.get_state(scope, tmcc_id, create=False)
        command = TMCC2EngineCommandEnum.SET_ADDRESS if tmcc_id > 99 else TMCC1EngineCommandEnum.SET_ADDRESS
        CommandReq.build(command, address=tmcc_id, scope=scope).send()
        if tmcc_id < 99 or (state is not None and state.record_no is not None and 0 <= state.record_no < 0xFFFF):
            BaseReq.create_base_query_request(state or ComponentStateDict(scope)[tmcc_id]).send()

    @Slot()
    def setAddress(self) -> None:
        if self._draft is not None and self._pending is None and self._action is None:
            self.programEngineAddress(self._id)

    @Slot()
    def create(self) -> None:
        if self._draft is None or self._pending is not None or self._action is not None:
            return
        # The worker owns a detached draft; later Cancel/edit cannot alter its writes.
        draft = copy(self._draft)
        draft.values = dict(draft.values)
        draft.edited = set(draft.edited)
        draft.baseline = dict(draft.baseline)

        def work():
            draft.create()
            return draft.values.copy()

        def complete(values):
            self._pending = values
            self._waiting_until = monotonic() + _READBACK_TIMEOUT

        self._start_action("create", work, complete)

    @Slot()
    def clear(self) -> None:
        if self._shutdown.is_set() or self._clear_request is not None or not self._model.get("canClear"):
            return
        state = self._record_state if self._snapshot_loader is not None else self._lookup()
        if state is None or self._snapshot_loader is None and not state.is_deletable:
            return
        request = _ClearRequest(self._scope, self._id, state, self._view_generation)
        baseline = self._edit_baseline.snapshot() if self._edit_baseline is not None else None
        self._clear_request = request
        self._clear_deletion_seen = False
        self._error = ""
        self.refresh(False)

        def work() -> None:
            cleared, error = False, ""
            try:
                current = ComponentStateStore.get_state(request.scope, request.address, create=False)
                if current is not request.state:
                    raise ValueError("The record was replaced before cleanup started.")
                if baseline is not None:
                    self._verify_edit_target(baseline, request.scope, request.address)
                cleared = bool(request.state.clear(notify=True, clear_db=True))
            except Exception as exc:
                error = str(exc) or "Unable to clear this record."
                log.exception("Unable to clear %s %s", request.scope.title, request.address)
            finally:
                if not self._shutdown.is_set():
                    try:
                        current = ComponentStateStore.get_state(request.scope, request.address, create=False)
                        missing = current is None or current.is_deleted
                        replaced = not missing and current is not request.state
                    except Exception as exc:
                        log.exception("Unable to validate record cleanup")
                        cleared, replaced, missing = False, False, False
                        error = str(exc) or "Unable to validate record cleanup."
                    self._clearCompleted.emit(request, cleared, error, replaced, missing)

        try:
            self._submit_clear(work)
        except Exception as exc:
            log.exception("Unable to start record cleanup")
            self._on_clear_completed(request, False, str(exc) or "Unable to start record cleanup.")

    @Slot(object, bool, str, bool, bool)
    def _on_clear_completed(
        self, request: _ClearRequest, cleared: bool, error: str, replaced: bool = False, missing: bool = False
    ) -> None:
        if self._shutdown.is_set() or self._clear_request is not request:
            return
        deletion_seen = self._clear_deletion_seen
        self._clear_request = None
        self._clear_deletion_seen = False
        if (cleared or deletion_seen and missing) and not replaced:
            self._handled_deletions.add(request.state)
            self.recordCleared.emit(request.scope.name, request.address)
        elif not replaced and request.view_generation == self._view_generation:
            self._error = error or "The record could not be cleared."
        self.refresh(False)
