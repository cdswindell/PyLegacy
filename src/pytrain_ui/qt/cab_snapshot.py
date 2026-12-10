"""Worker-captured cab records shared by the main cab and its Train Link cars."""

from copy import deepcopy
from dataclasses import dataclass
from types import SimpleNamespace
from time import monotonic
from math import ceil

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain.db.state_changes import StateChange

from ..adapters.state import snapshot_from_state
from ..contracts import EngineViewState
from ..profiles import equipment_flag
from .presentation import format_road_number, is_pseudo_train
from .snapshot_loader import SnapshotChanges, SnapshotLoader
from .state_snapshot import detached_state


class CabPresentationState(SimpleNamespace):
    """Compute claim expiration from captured time data, without a Core lookup."""

    @property
    def ramp_claim(self):
        return self.claim_data if self.claim_expires > monotonic() else None

    @property
    def is_remote_ramping(self):
        return bool(self.remote_ramping and self.ramp_claim is not None)

    @property
    def is_ramp_active(self):
        return bool(self.is_ramping or self.ramp is not None and self.ramp.is_active or self.is_remote_ramping)


@dataclass(frozen=True)
class CabFrame:
    state: SimpleNamespace
    view: EngineViewState
    live: object


class CabSnapshot:
    """Materialize computed properties, including ramps and train head metadata."""

    def __init__(self, previous=None, changes=None):
        full = previous is None or changes is None or any(change.scope == CommandScope.SYNC for change in changes)
        self.frames = {} if full else dict(previous.frames)
        self.targets = []
        store = ComponentStateStore.get()
        copies = {}
        addresses = set() if full else {(change.scope, change.address) for change in changes}
        if not full:
            changed_engines = {address for scope, address in addresses if scope == CommandScope.ENGINE}
            addresses.update(
                key
                for key, frame in previous.frames.items()
                if key[0] == CommandScope.TRAIN and frame.state.head_tmcc_id in changed_engines
            )
        for scope in (CommandScope.ENGINE, CommandScope.TRAIN):
            live_states = (
                store.get_all(scope)
                if full
                else [
                    ComponentStateStore.get_state(scope, address, create=False)
                    for changed_scope, address in addresses
                    if changed_scope == scope
                ]
            )
            if not full:
                for changed_scope, address in addresses:
                    if changed_scope == scope:
                        self.frames.pop((scope, address), None)
            for live in live_states:
                if live is None:
                    continue
                state = detached_state(live, copies)
                fields = {
                    key: getattr(state, key, None)
                    for key in (
                        "scope",
                        "tmcc_id",
                        "is_deleted",
                        "road_name",
                        "name",
                        "road_number",
                        "engine_type",
                        "engine_type_enum",
                        "control_type",
                        "control_type_label",
                        "sound_type",
                        "is_legacy",
                        "is_cab1",
                        "is_forward",
                        "is_reverse",
                        "bt_id",
                        "year",
                        "head_tmcc_id",
                        "speed",
                        "target_speed",
                        "speed_max",
                        "max_speed",
                        "speed_limit",
                        "speeds",
                        "direction",
                        "momentum",
                        "momentum_text",
                        "train_brake",
                        "smoke",
                        "smoke_text",
                        "smoke_level",
                        "labor",
                        "rpm",
                        "fuel_level_pct",
                        "water_level_pct",
                        "is_ramp_active",
                        "is_ramping",
                        "is_remote_ramping",
                    )
                }
                fields.update(
                    {
                        key: equipment_flag(state, key)
                        for key in (
                            "is_acela",
                            "is_crane",
                            "is_diesel",
                            "is_electric",
                            "is_freight",
                            "is_passenger",
                            "is_rpm",
                            "is_steam",
                            "is_transformer",
                            "has_throttle",
                        )
                    }
                )
                ramp = getattr(state, "ramp", None)
                fields["ramp"] = (
                    SimpleNamespace(
                        **{
                            key: deepcopy(getattr(ramp, key, None))
                            for key in ("is_active", "requested_speed", "target_speed", "claim", "abort_reason")
                        }
                    )
                    if ramp is not None
                    else None
                )
                fields["ramp_claim"] = deepcopy(getattr(state, "ramp_claim", None))
                fields["comp_data"] = SimpleNamespace(
                    rpm_tmcc=getattr(state.comp_data, "rpm_tmcc", None),
                    momentum_setting_tmcc=getattr(state.comp_data, "momentum_setting_tmcc", None),
                )
                fields["head"] = None
                fields["pseudo_train"] = is_pseudo_train(state)
                fields["claim_data"] = fields.pop("ramp_claim")
                fields["claim_expires"] = float(getattr(state, "_ramp_claim_expires", 0) or 0)
                fields["remote_ramping"] = fields.pop("is_remote_ramping")
                fields.pop("is_ramp_active")
                owned = CabPresentationState(**fields)
                self.frames[(scope, state.tmcc_id)] = CabFrame(owned, snapshot_from_state(owned), live)
        for (scope, address), frame in self.frames.items():
            state = frame.state
            if (
                scope == CommandScope.TRAIN
                and state.head_tmcc_id
                and (full or previous.frames.get((scope, address)) is not frame)
            ):
                head = self.frames.get((CommandScope.ENGINE, state.head_tmcc_id))
                state.head = head.state if head is not None else None
            if state.is_deleted or state.pseudo_train:
                continue
            detail = " ".join(
                part
                for part in (str(state.road_name or state.name or "").strip(), format_road_number(state.road_number))
                if part
            )
            label = f"{scope.label.title()} {address}"
            self.targets.append((scope, address, f"{label} — {detail}" if detail else label))
        self.targets.sort(key=lambda item: (item[0] != CommandScope.ENGINE, item[1]))


class CabStateCache(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # Initial construction remains the separately tracked pre-event-loop G11.
        self.snapshot = CabSnapshot()
        self._changes = SnapshotChanges()
        self._loader = SnapshotLoader(self._read, self, publish_intermediate=True)
        self._loader.ready.connect(self._apply)
        self._claim_timer = QTimer(self)
        self._claim_timer.setSingleShot(True)
        self._claim_timer.timeout.connect(self._expire_claims)
        self._schedule_expiry()

    def _schedule_expiry(self):
        self._claim_timer.stop()
        expires = [
            frame.state.claim_expires
            for frame in self.snapshot.frames.values()
            if frame.state.claim_data is not None and frame.state.claim_expires > monotonic()
        ]
        if expires:
            self._claim_timer.start(max(1, ceil((min(expires) - monotonic()) * 1000)))

    @Slot()
    def _expire_claims(self):
        changes = frozenset(
            StateChange(*key)
            for key, frame in self.snapshot.frames.items()
            if frame.state.claim_data is not None and frame.state.claim_expires <= monotonic()
        )
        if changes:
            self.refresh(changes)
        self._schedule_expiry()

    def _read(self):
        return CabSnapshot(self.snapshot, self._changes.take())

    @Slot(object)
    def _apply(self, snapshot):
        previous = self.snapshot
        self.snapshot = snapshot
        self._schedule_expiry()
        if previous.targets != snapshot.targets or previous.frames != snapshot.frames:
            self.changed.emit()

    def get(self, scope, address):
        frame = self.snapshot.frames.get((scope, address))
        return frame if frame is not None and not frame.state.is_deleted else None

    @Slot()
    def refresh(self, changes=None):
        self._changes.add(changes)
        self._loader.refresh()

    def close(self):
        self._claim_timer.stop()
        self._loader.close()


class CachedCabStateAdapter:
    """A Qt-owned port containing plain values; no watcher or component lookup."""

    def __init__(self, frame):
        self.frame = frame

    @property
    def state(self):
        return self.frame.state

    def current(self):
        return self.frame.view
