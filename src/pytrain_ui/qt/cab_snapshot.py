"""Worker-captured cab records shared by the main cab and its Train Link cars."""

from copy import deepcopy
from dataclasses import dataclass
from types import SimpleNamespace

from PySide6.QtCore import QObject, Signal, Slot

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope

from ..adapters.state import snapshot_from_state
from ..contracts import EngineViewState
from ..profiles import equipment_flag
from .presentation import format_road_number, is_pseudo_train
from .snapshot_loader import SnapshotLoader
from .state_snapshot import detached_state


@dataclass(frozen=True)
class CabFrame:
    state: SimpleNamespace
    view: EngineViewState
    live: object


class CabSnapshot:
    """Materialize computed properties, including ramps and train head metadata."""

    def __init__(self):
        self.frames = {}
        self.targets = []
        store = ComponentStateStore.get()
        copies = {}
        for scope in (CommandScope.ENGINE, CommandScope.TRAIN):
            for live in store.get_all(scope):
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
                fields["comp_data"] = SimpleNamespace(rpm_tmcc=getattr(state.comp_data, "rpm_tmcc", None))
                fields["head"] = None
                fields["pseudo_train"] = is_pseudo_train(state)
                owned = SimpleNamespace(**fields)
                self.frames[(scope, state.tmcc_id)] = CabFrame(owned, snapshot_from_state(owned), live)
        for (scope, address), frame in self.frames.items():
            state = frame.state
            if scope == CommandScope.TRAIN and state.head_tmcc_id:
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
        self._loader = SnapshotLoader(CabSnapshot, self)
        self._loader.ready.connect(self._apply)

    @Slot(object)
    def _apply(self, snapshot):
        previous = self.snapshot
        self.snapshot = snapshot
        if previous.targets != snapshot.targets or previous.frames != snapshot.frames:
            self.changed.emit()

    def get(self, scope, address):
        frame = self.snapshot.frames.get((scope, address))
        return frame if frame is not None and not frame.state.is_deleted else None

    @Slot()
    def refresh(self):
        self._loader.refresh()

    def close(self):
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
