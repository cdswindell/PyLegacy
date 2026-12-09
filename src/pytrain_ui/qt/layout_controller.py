"""Shared panel models for single-screen and multi-pane layout controllers."""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
import logging

from PySide6.QtCore import QObject, Property, Signal, Slot

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
from pytrain.utils.path_utils import find_file

from .asset_cache import AssetCache
from .command_sender import QueuedCommandSender
from .launch_controller import LaunchPadController

from .layout_config import PANELS
from .tile_view_preferences import TileViewPreferences
from .presentation import format_road_number
from .snapshot_loader import SnapshotLoader

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _PowerDelivery:
    scope: CommandScope
    address: int
    on: bool

    def send(self) -> None:
        # Validate the captured target against current state on the sender worker.
        state = ComponentStateStore.get_state(self.scope, self.address, create=False)
        with getattr(state, "synchronizer", nullcontext()):
            if state is None or state.is_deleted or not state.is_power_district:
                return
            if self.scope == CommandScope.ACC:
                command = TMCC1AuxCommandEnum.AUX1_OPT_ONE if self.on else TMCC1AuxCommandEnum.AUX2_OPT_ONE
            else:
                command = TMCC2EngineCommandEnum.AUX1_OPTION_ONE if self.on else TMCC2EngineCommandEnum.AUX2_OPTION_ONE
        CommandReq.build(command, self.address, scope=self.scope).send(repeat=2)


class LayoutController(QObject):
    """Adapt existing Qt controllers; never create a second PyTrain runtime."""

    changed = Signal()
    rowsChanged = Signal()
    detailChanged = Signal()
    targetChanged = Signal()

    def __init__(
        self,
        bundle: dict,
        panels: tuple[str, ...],
        launch_id: int = 39,
        track_id: int | None = None,
        *,
        tile_view: TileViewPreferences | None = None,
        request_sender=None,
        background_refresh: bool = False,
    ):
        super().__init__()
        if not panels or any(panel not in PANELS for panel in panels):
            raise ValueError("Invalid layout panel configuration")
        self._assets = AssetCache(self)
        self._image_revision = 0
        self._assets.ready.connect(self._on_asset_ready)
        self._tile_view = tile_view if tile_view is not None else TileViewPreferences(parent=self)
        self._owned_sender = QueuedCommandSender(coalesce_throttles=False) if request_sender is None else None
        self._request_sender = request_sender or self._owned_sender.submit
        self._bundle = bundle
        self._panels = panels
        self._panel = panels[0]
        self._rows = []
        self._detail = {}
        self._motor_views = {}
        self._revision = 0
        self._held_address = 0
        self._selected_key = ""
        self._target = {"scope": "", "tmccId": 0}
        self._error = ""
        self._closed = False
        self._live_power_rows, self._live_power_states, self._layout_name = self._read_live()
        self._live_loader = (
            SnapshotLoader(self._read_live, self, publish_intermediate=True) if background_refresh else None
        )
        if self._live_loader is not None:
            self._live_loader.ready.connect(self._apply_live)
        self._launch = LaunchPadController(
            launch_id, track_id, request_sender=self._request_sender, background_refresh=background_refresh
        )
        bundle["accessoryCatalogController"].changed.connect(self.refresh)
        bundle["accessoryCatalogController"].operatingChanged.connect(self.refresh)
        bundle["accessoryCatalogController"].operated.connect(self._accessory_operated)
        if self._panel == "launch":
            self._target = {"scope": "ENGINE", "tmccId": launch_id}
        bundle["switchOpsController"].changed.connect(self.refresh)
        bundle["routeOpsController"].changed.connect(self.refresh)
        self.refresh()

    @Property(QObject, constant=True)
    def tileView(self) -> TileViewPreferences:
        return self._tile_view

    @Property(list, constant=True)
    def choices(self) -> list:
        return [
            {"key": key, "label": PANELS[key][0]}
            for key in sorted(self._panels, key=lambda key: PANELS[key][0].casefold())
        ]

    @Property(str, notify=changed)
    def panel(self) -> str:
        return self._panel

    @Property(str, notify=changed)
    def accent(self) -> str:
        return PANELS[self._panel][1]

    @Property(str, notify=changed)
    def layoutName(self) -> str:
        return self._layout_name

    @Property(QObject, constant=True)
    def accessories(self):
        return self._bundle["accessoryCatalogController"]

    @Property(QObject, constant=True)
    def admin(self):
        return self._bundle["managePyTrainController"]

    @Property(QObject, constant=True)
    def info(self):
        return self._bundle["stateInfoController"]

    @Property(QObject, constant=True)
    def lcs(self):
        return self._bundle["lcsConfigController"]

    @Property(QObject, constant=True)
    def cab(self):
        return self._bundle["cabController"]

    @Property(QObject, constant=True)
    def launch(self):
        return self._launch

    @Property(list, notify=rowsChanged)
    def rows(self) -> list:
        return self._rows

    @Property("QVariantMap", notify=detailChanged)
    def detail(self) -> dict:
        return self._detail

    @Property(int, notify=detailChanged)
    def detailsRevision(self) -> int:
        return self._revision

    @Property("QVariantMap", notify=targetChanged)
    def target(self) -> dict:
        return self._target

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._error

    @Slot(str, result=str)
    def imageSource(self, filename: str) -> str:
        return self._assets.image(filename, resolver=find_file)

    @Property(int, notify=changed)
    def imageRevision(self) -> int:
        return self._image_revision

    @Slot(object)
    def _on_asset_ready(self, _key) -> None:
        if not self._closed:
            self._image_revision += 1
            self.changed.emit()

    @Slot(str, str, result=str)
    def objectLabel(self, name: str, road_number: str) -> str:
        number = format_road_number(road_number)
        return f"{name} #{number}" if number else name

    @staticmethod
    def _power(state) -> int:
        known = any(
            getattr(state, field, None) is not None
            for field in ("aux_state", "aux1_state", "aux2_state", "aux", "aux1", "aux2")
        )
        return 1 if state.is_aux_on else 0 if known else -1

    @staticmethod
    def _state_row(state) -> dict:
        data = getattr(state, "comp_data", None)
        name = data.road_name if data is not None else state.road_name
        number = data.road_number if data is not None else state.road_number
        return {
            "key": f"{state.scope.name}:{state.tmcc_id}",
            "tmccId": state.tmcc_id,
            "scope": state.scope.name,
            "name": str(name or state.name or state.scope.title).strip(),
            "roadNumber": str(number or ""),
            "state": LayoutController._power(state),
            "kind": "POWER",
            "inactive": not state.is_user_defined,
        }

    @staticmethod
    def _operating_power_state(view: dict) -> int:
        """Use a single explicit power control, never a shared command address."""
        candidates = [
            operation
            for operation in view.get("operations", [])
            if any(
                str(operation.get(field, "")).strip().casefold() in {"power", "main power"}
                for field in ("key", "label")
            )
        ]
        if len(candidates) != 1:
            return -1
        operation = candidates[0]
        if operation.get("control") not in {"latch", "command_toggle", "command_pair"}:
            return -1
        return {"ON": 1, "OFF": 0}.get(operation.get("state"), -1)

    @classmethod
    def _read_live(cls) -> tuple:
        rows, power = [], {}
        store = ComponentStateStore.get()
        for scope in (CommandScope.ACC, CommandScope.TRAIN):
            for state in store.get_all(scope):
                with getattr(state, "synchronizer", nullcontext()):
                    if state.is_deleted:
                        continue
                    power[scope, state.tmcc_id] = cls._power(state)
                    if state.is_power_district:
                        rows.append(cls._state_row(state))
        base = ComponentStateStore.get_state(CommandScope.BASE, 0, create=False)
        with getattr(base, "synchronizer", nullcontext()):
            name = getattr(base, "base_name", None) or "PyTrain"
        return rows, power, name

    @Slot(object)
    def _apply_live(self, snapshot: tuple) -> None:
        if not self._closed:
            self._live_power_rows, self._live_power_states, self._layout_name = snapshot
            self._project()

    def _build_rows(self) -> list:
        if self._panel == "power":
            return self._live_power_rows
        if self._panel in {"switches", "routes"}:
            scope = "SWITCH" if self._panel == "switches" else "ROUTE"
            controller = self._bundle["switchOpsController" if scope == "SWITCH" else "routeOpsController"]
            return [
                dict(
                    row,
                    key=f"{scope}:{row['tmccId']}",
                    scope=scope,
                    name=row["roadName"],
                    kind=scope,
                    state=1 if row["stateText"] in {"THRU", "Aligned"} else -1 if row["stateText"] == "UNKNOWN" else 0,
                )
                for row in controller.rows
            ]
        result = []
        for row in self.accessories.rows:
            kind = row["kind"]
            if self._panel == "operating" and kind != "OPERATING":
                continue
            if self._panel == "motors" and kind != "AMC2":
                continue
            if self._panel == "accessories" and kind in {"OPERATING", "AMC2", "BPC2"}:
                continue
            if self._panel not in {"operating", "motors", "accessories"}:
                continue
            if self._panel == "motors":
                result.append(
                    dict(
                        key=row["key"],
                        tmccId=row["primaryTmccId"],
                        scope="ACC",
                        name=row["roadName"],
                        roadNumber=row["roadNumber"],
                        kind=kind,
                    )
                )
                continue
            if kind == "SENSOR":
                power = -1
            elif kind == "OPERATING":
                power = self._operating_power_state(self.accessories.operatingView(row["key"]))
            else:
                power = self._live_power_states.get((CommandScope.ACC, row["primaryTmccId"]), -1)
            result.append(
                dict(
                    row,
                    tmccId=row["primaryTmccId"],
                    scope="ACC",
                    name=row["roadName"],
                    state=power,
                    showState=kind != "SENSOR" and (kind != "OPERATING" or power >= 0),
                    inactive=not row.get("userDefined", False),
                )
            )
        return result

    @Slot()
    def refresh(self) -> None:
        if self._closed:
            return
        if self._live_loader is not None:
            self._live_loader.refresh()
            self._project()
        else:
            self._apply_live(self._read_live())

    def _project(self) -> None:
        if self._closed:
            return
        rows = sorted(self._build_rows(), key=lambda row: (row["tmccId"], row["scope"]))
        if rows != self._rows:
            self._rows = rows
            self.rowsChanged.emit()
        detail = dict(self.accessories.operatingView(self._selected_key)) if self._selected_key else {}
        if detail:
            detail["roadNumber"] = next(
                (row.get("roadNumber", "") for row in self.accessories.rows if row["key"] == self._selected_key), ""
            )
        motors = {row["key"]: self.accessories.operatingView(row["key"]) for row in rows if row["kind"] == "AMC2"}
        if detail != self._detail or motors != self._motor_views:
            self._detail, self._motor_views = detail, motors
            self._revision += 1
            self.detailChanged.emit()
        self.changed.emit()

    @Slot(object)
    def applyStateChanges(self, changes) -> None:
        if self._closed:
            return
        scopes = {change.scope for change in changes}
        if any(change.scope == CommandScope.SYNC and change.address == 99 for change in changes):
            self.admin.refresh()
        # Refresh operation metadata before projecting it into layout tiles.
        if CommandScope.SWITCH in scopes:
            self._bundle["switchOpsController"].applyStateChanges(changes)
        if CommandScope.ROUTE in scopes:
            self._bundle["routeOpsController"].applyStateChanges(changes)
        if any(change.scope in {CommandScope.ACC, CommandScope.IRDA} for change in changes):
            self.accessories.reload()
        self._launch.applyStateChanges(changes)
        self.refresh()

    @Slot(str)
    def selectPanel(self, panel: str) -> None:
        if self._closed or panel not in self._panels or panel == self._panel:
            return
        self.back()
        self._panel = panel
        self._error = ""
        self._target = (
            {"scope": "ENGINE", "tmccId": self._launch.tmccId} if panel == "launch" else {"scope": "", "tmccId": 0}
        )
        self.targetChanged.emit()
        self.refresh()

    @Slot()
    def back(self) -> None:
        self.releaseRosterHold()
        if self._selected_key:
            self.accessories.releaseConfiguredHolds(self._selected_key)
        self._selected_key = ""
        self._detail = {}
        self.detailChanged.emit()

    @Slot(str)
    def openAccessory(self, key: str) -> None:
        if self._closed:
            return
        descriptor = self.accessories.descriptor(key)
        if not descriptor:
            return
        self._selected_key = key
        self._target = {"scope": "ACC", "tmccId": descriptor["primaryTmccId"]}
        self.targetChanged.emit()
        self.refresh()

    @Slot(str, bool)
    def _accessory_operated(self, key: str, _hold: bool) -> None:
        if self._closed:
            return
        descriptor = self.accessories.descriptor(key)
        if descriptor:
            target = {"scope": "ACC", "tmccId": descriptor["primaryTmccId"]}
            if target != self._target:
                self._target = target
                self.targetChanged.emit()

    @Slot(str, result="QVariantMap")
    def motorView(self, key: str) -> dict:
        return self._motor_views.get(key, {})

    @Slot(str)
    def activate(self, key: str) -> None:
        if self._closed:
            return
        row = next((item for item in self._rows if item["key"] == key), None)
        if row is None:
            return
        self._target = {"scope": row["scope"], "tmccId": row["tmccId"]}
        self.targetChanged.emit()
        scope = CommandScope[row["scope"]]
        if row["kind"] == "POWER":
            self._request_sender(_PowerDelivery(scope, row["tmccId"], row["state"] != 1))
        elif scope in {CommandScope.SWITCH, CommandScope.ROUTE}:
            controller = self._bundle["switchOpsController" if scope == CommandScope.SWITCH else "routeOpsController"]
            controller.select(row["tmccId"])
            controller.operate("SET" if scope == CommandScope.ROUTE else "OUT" if row["state"] == 1 else "THRU")
        elif row["kind"] in {"ASC2", "BPC2"} and not row.get("uncoupler"):
            self.accessories.toggleQuickAction(row["tmccId"], row["kind"])
        elif row["kind"] == "TMCC":
            self._request_sender(CommandReq.build(TMCC1AuxCommandEnum.AUX2_OPT_ONE, row["tmccId"]))
        else:
            self.openAccessory(key)

    @Slot(str, bool)
    def hold(self, key: str, pressed: bool) -> None:
        if not pressed:
            self.releaseRosterHold()
            return
        if self._closed:
            return
        row = next((item for item in self._rows if item["key"] == key), None)
        if row is not None and row["kind"] == "ASC2" and not row.get("uncoupler") and not self._held_address:
            self.accessories.holdQuickAction(row["tmccId"], True)
            self._held_address = row["tmccId"]

    @Slot()
    def releaseRosterHold(self) -> None:
        if self._held_address:
            self.accessories.holdQuickAction(self._held_address, False)
            self._held_address = 0

    @Slot()
    def halt(self) -> None:
        self.cab.halt()

    def close(self) -> None:
        self._closed = True
        self._assets.close()
        if self._live_loader is not None:
            self._live_loader.close()
        for cleanup in (
            self.back,
            self._launch.close,
            self._owned_sender.close if self._owned_sender else lambda: None,
        ):
            try:
                cleanup()
            except Exception as exc:
                log.warning("Unable to close layout subsystem; continuing shutdown: %s", exc)
