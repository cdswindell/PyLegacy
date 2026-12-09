"""Qt controllers for operating switches and routes."""

from __future__ import annotations

from collections.abc import Callable
from copy import copy
import logging
from time import monotonic

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import RouteState, SwitchState
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.gui.controller.lcs_id_map import occupants, occupants_of
from pytrain.gui.controller.route_draft import RouteDraft
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum, TMCC1SwitchCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2RouteCommandEnum

from .background_tasks import BackgroundTasks
from .command_sender import QueuedCommandSender
from .edit_baseline import CONFLICT_MESSAGE, REPLACED_MESSAGE, EditBaseline
from .presentation import format_road_number, lcs_board_details
from .snapshot_loader import SnapshotLoader
from .state_info_controller import start_record_clear
from .state_snapshot import detached_state

log = logging.getLogger(__name__)


class _OpsReadSnapshot:
    """Own editor inputs and retain live identities only for worker-side edits."""

    def __init__(self, scope, row_builder):
        self.states, self.live_states = {}, {}
        for namespace in (CommandScope.SWITCH, CommandScope.ROUTE):
            for state in ComponentStateStore.get().get_all(namespace):
                view = detached_state(state)
                if not view.is_deleted:
                    self.states[namespace, view.tmcc_id] = view
                    self.live_states[namespace, view.tmcc_id] = state
        modules = tuple(occupants(scope=CommandScope.SWITCH))
        self.associations = {}
        self.asc2_ids = set()
        self.boards = {}
        for address in range(1, 99):
            owners = [item.at(address) for item in modules if item.claims(address)]
            self.associations[address] = OpsController._association_labels(owners)
            if any(item.device.key == "asc2" for item in owners):
                self.asc2_ids.add(address)
            self.boards[address] = lcs_board_details(
                self.states.get((scope, address)), known_device=bool(self.associations[address])
            )
        self.rows = [
            row_builder(state, self.associations.get(address, ""))
            for (namespace, address), state in self.states.items()
            if namespace == scope
        ]
        self.rows.sort(key=lambda item: item["tmccId"])
        self.clearable = {
            address
            for (namespace, address), state in self.states.items()
            if namespace == scope and OpsController._clearable_state(state)
        }
        # Include related names, board details, route structure and eligibility,
        # so editor bindings refresh even when the main roster row is unchanged.
        self.signature = (
            self.rows,
            self.boards,
            self.asc2_ids,
            self.clearable,
            [
                (
                    namespace,
                    address,
                    OpsController._identity(state),
                    bool(state.is_user_defined),
                    bool(state.is_comp_data_empty),
                    tuple((item.tmcc_id, item.flags) for item in (state.components or ()))
                    if isinstance(state, RouteState)
                    else (),
                )
                for (namespace, address), state in self.states.items()
            ],
        )


class OpsController(QObject):
    """Expose a roster and direct operating commands for one scope."""

    changed = Signal()
    pendingRoutesChanged = Signal()
    ROUTE_REQUEST_TIMEOUT = 10.0
    commandReceived = Signal(int, str)
    clearFinished = Signal(int, str)
    editFinished = Signal(str, int, str)
    _clearCompleted = Signal(object, bool, str)

    def __init__(
        self,
        scope: CommandScope,
        parent: QObject | None = None,
        *,
        submit: Callable[[Callable[[], None]], None] = start_record_clear,
        request_sender: Callable | None = None,
        background_refresh: bool = False,
        action_submit=None,
    ) -> None:
        if scope not in {CommandScope.SWITCH, CommandScope.ROUTE}:
            raise ValueError(f"Unsupported operations scope: {scope}")
        super().__init__(parent)
        self._loader = SnapshotLoader(self._read_rows, self, publish_intermediate=True) if background_refresh else None
        if self._loader is not None:
            self._loader.ready.connect(self._apply_rows)
        self._tasks = BackgroundTasks(self)
        self._submit_action = action_submit or self._tasks.submit
        self._edit_pending = {}
        self._scope = scope
        self._closed = False
        self._owned_sender = QueuedCommandSender(coalesce_throttles=False) if request_sender is None else None
        self._request_sender = request_sender or (self._owned_sender.submit if self._owned_sender is not None else None)
        self._pending_routes: dict[int, float] = {}
        self._route_timer = QTimer(self)
        self._route_timer.setInterval(100)
        self._route_timer.timeout.connect(self._expire_route_requests)
        self._submit_clear = submit
        self._clear_pending: tuple[SwitchState | RouteState, RouteDraft | None] | None = None
        self._clearCompleted.connect(self._on_clear_completed, Qt.ConnectionType.QueuedConnection)
        self._rows: list[dict] = []
        self._read_snapshot = None
        self._selected_id = 0
        self._route_draft: RouteDraft | None = None
        self._route_component_index = -1
        self._edit_baseline = None
        self._edit_address = 0
        self._edit_conflicts = {}
        self._dispatcher = CommandDispatcher.get()
        self.commandReceived.connect(self._refresh_after_command)
        self._dispatcher.subscribe(self._command_received, self._scope)
        if self._scope == CommandScope.ROUTE:
            self._dispatcher.subscribe(self._command_received, CommandScope.SWITCH)
        self._pdi_dispatcher = PdiDispatcher.get() if PdiDispatcher.is_built() else None
        if self._pdi_dispatcher is not None and self._scope in {CommandScope.SWITCH, CommandScope.ROUTE}:
            self._pdi_dispatcher.subscribe(self._pdi_received, CommandScope.SWITCH)
        # Preserve the initial pre-event-loop load; live refreshes use the worker.
        self._apply_rows(self._read_rows())

    def close(self) -> None:
        self._closed = True
        self._tasks.close()
        if self._loader is not None:
            self._loader.close()
        self._route_timer.stop()
        self._pending_routes.clear()
        if self._owned_sender is not None:
            self._owned_sender.close()
        self._dispatcher.unsubscribe(self._command_received, self._scope)
        if self._scope == CommandScope.ROUTE:
            self._dispatcher.unsubscribe(self._command_received, CommandScope.SWITCH)
        if self._pdi_dispatcher is not None:
            self._pdi_dispatcher.unsubscribe(self._pdi_received, CommandScope.SWITCH)
            self._pdi_dispatcher = None

    @Slot(object)
    def applyStateChanges(self, changes: frozenset[StateChange]) -> None:
        """Refresh completed updates, including newly created or deleted states."""
        if self._closed:
            return
        if self._loader is not None:
            if any(change.scope in {CommandScope.SWITCH, CommandScope.ROUTE} for change in changes):
                self.reload()
            return
        addresses = {change.address for change in changes if change.scope == self._scope}
        if not addresses:
            return
        if self._loader is not None:
            self.reload()
            return
        existing = {row["tmccId"] for row in self._rows}
        states = [ComponentStateStore.get_state(self._scope, address, create=False) for address in addresses]
        if any(state is None or state.is_deleted for state in states) or not addresses <= existing:
            self.reload()
        else:
            for address in addresses:
                self._refresh_row(address)

    def _state(self):
        if not self._selected_id:
            return None
        return self._view_state(self._scope, self._selected_id)

    def _view_state(self, scope, address):
        if self._loader is not None:
            return self._read_snapshot.states.get((scope, address)) if self._read_snapshot is not None else None
        return ComponentStateStore.get_state(scope, address, create=False)

    def _view_states(self, scope):
        if self._loader is not None:
            return [state for (namespace, _address), state in self._read_snapshot.states.items() if namespace == scope]
        return ComponentStateStore.get().get_all(scope)

    @staticmethod
    def _identity(state) -> tuple[str, str]:
        if isinstance(state, SwitchState) and (data := state.comp_data) is not None:
            # The write helpers update CompData before the Base refresh updates ComponentState.
            return (data.road_name or "").strip(), format_road_number(data.road_number)
        road_name = str(getattr(state, "road_name", "") or getattr(state, "name", "") or "").strip()
        road_number = format_road_number(getattr(state, "road_number", None))
        return road_name, road_number

    @staticmethod
    def _edit_values(state):
        data = state.comp_data if state is not None else None
        values = {
            "name": (data.road_name or "") if data is not None else "",
            "number": format_road_number(data.road_number) if data is not None else "",
        }
        if isinstance(state, RouteState):
            values["components"] = tuple((item.tmcc_id, item.flags) for item in (state.components or ()))
        return values

    def _verify_edit_target(self, baseline, address):
        current = ComponentStateStore.get_state(self._scope, address, create=False)
        values = self._edit_values(current)
        if self._scope == CommandScope.ROUTE:
            values.setdefault("components", ())
        baseline.require_current(current if current is not None and not current.is_deleted else None, values)

    def _capture_edit(self, address):
        state = self._view_state(self._scope, address)
        live = (
            self._read_snapshot.live_states.get((self._scope, address))
            if self._loader is not None and self._read_snapshot is not None
            else state
        )
        values = self._edit_values(state)
        if self._scope == CommandScope.ROUTE:
            values.setdefault("components", ())
        self._edit_address = address
        self._edit_baseline = EditBaseline(live, values)
        self._edit_conflicts = {}

    def _refresh_edit_conflicts(self):
        previous = self._edit_conflicts
        if self._edit_baseline is None:
            self._edit_conflicts = {}
        else:
            state = self._view_state(self._scope, self._edit_address)
            live = (
                self._read_snapshot.live_states.get((self._scope, self._edit_address))
                if self._loader is not None and self._read_snapshot is not None
                else state
            )
            values = self._edit_values(state)
            if self._scope == CommandScope.ROUTE:
                values.setdefault("components", ())
            self._edit_conflicts = self._edit_baseline.conflicts(live, values)
        return previous != self._edit_conflicts

    @Property("QVariantMap", notify=changed)
    def editConflicts(self):
        return self._edit_conflicts

    @Property(str, notify=changed)
    def editConflictMessage(self):
        return (
            (REPLACED_MESSAGE if "record" in self._edit_conflicts else CONFLICT_MESSAGE) if self._edit_conflicts else ""
        )

    @Slot(int)
    def beginSwitchEdit(self, address):
        if self._scope == CommandScope.SWITCH:
            self._capture_edit(address)
            self.changed.emit()

    @Slot()
    def endSwitchEdit(self):
        if self._scope == CommandScope.SWITCH:
            self._edit_baseline = None
            self._edit_address = 0
            self._edit_conflicts = {}
            self.changed.emit()

    @staticmethod
    def _state_text(state) -> str:
        if isinstance(state, SwitchState):
            return "THRU" if state.is_thru else "OUT" if state.is_out else "UNKNOWN"
        if isinstance(state, RouteState):
            return "Aligned" if state.is_aligned else "UNKNOWN" if state.is_unknown else "Unset"
        return "UNKNOWN"

    @staticmethod
    def _switch_lcs_associations(tmcc_id: int) -> str:
        """Describe each STM2/ASC2 module and port that owns this switch address."""
        return OpsController._association_labels(occupants_of(tmcc_id, scope=CommandScope.SWITCH))

    @staticmethod
    def _association_labels(owners):
        associations = []
        for occupant in owners:
            if occupant.device.key not in {"stm2", "asc2"}:
                continue
            port = occupant.port_index
            label = f"{occupant.device.label} {occupant.base_id}"
            if port is not None:
                label += f" Port {port}"
            associations.append(label)
        return " · ".join(associations)

    def _row(self, state, associations=None) -> dict:
        road_name, road_number = self._identity(state)
        inactive = isinstance(state, SwitchState) and not state.is_user_defined
        lcs_associations = (
            (self._switch_lcs_associations(int(state.tmcc_id)) if associations is None else associations)
            if isinstance(state, SwitchState)
            else ""
        )
        return {
            "tmccId": int(state.tmcc_id),
            "roadName": road_name,
            "roadNumber": road_number,
            "stateText": self._state_text(state),
            "inactive": inactive,
            "lcsAssociations": lcs_associations,
        }

    def _refresh_row(self, tmcc_id: int) -> None:
        if self._closed or self._clear_pending is not None:
            return
        if self._loader is not None:
            self.reload()
            return
        state = ComponentStateStore.get_state(self._scope, tmcc_id, create=False)
        if state is None or state.is_deleted:
            self.reload()
            return
        with state.synchronizer:
            row = self._row(state)
        for index, existing in enumerate(self._rows):
            if existing["tmccId"] == tmcc_id:
                self._rows[index] = row
                self._rows = list(self._rows)
                self._settle_route_requests()
                self.changed.emit()
                return
        self.reload()

    def _command_received(self, command: CommandReq) -> None:
        """Queue a roster refresh for command traffic; state-change notifications confirm completion."""
        tmcc_id = int(getattr(command, "address", 0) or 0)
        scope = getattr(command, "scope", None)
        if tmcc_id and scope in {CommandScope.SWITCH, CommandScope.ROUTE}:
            self.commandReceived.emit(tmcc_id, scope.name)

    def _pdi_received(self, command) -> None:
        """Refresh switch/route state when authoritative STM2/ASC2 feedback arrives."""
        tmcc_id = int(getattr(command, "tmcc_id", 0) or 0)
        if tmcc_id:
            self.commandReceived.emit(tmcc_id, CommandScope.SWITCH.name)

    @Slot(int, str)
    def _refresh_after_command(self, tmcc_id: int, scope_name: str) -> None:
        """Request a completed-state refresh after packet notifications."""
        if self._closed:
            return
        if self._scope == CommandScope.ROUTE and scope_name == CommandScope.SWITCH.name:
            self.reload()
        elif scope_name == self._scope.name:
            self._refresh_row(tmcc_id)

    @Slot()
    def reload(self) -> None:
        # Cleanup can hold a state lock. Keep the current roster until completion.
        if self._closed or self._clear_pending is not None:
            return
        if self._loader is not None:
            self._loader.refresh()
        else:
            self._apply_rows(self._read_rows())

    def _read_rows(self):
        if self._loader is not None:
            return _OpsReadSnapshot(self._scope, self._row)
        states = sorted(
            (state for state in ComponentStateStore.get().get_all(self._scope) if not state.is_deleted),
            key=lambda item: item.tmcc_id,
        )
        rows = []
        for state in states:
            with state.synchronizer:
                if not state.is_deleted:
                    rows.append(self._row(state))
        return rows

    @Slot(object)
    def _apply_rows(self, rows) -> None:
        if self._closed or self._clear_pending is not None:
            return
        metadata_changed = False
        if isinstance(rows, _OpsReadSnapshot):
            metadata_changed = self._read_snapshot is None or rows.signature != self._read_snapshot.signature
            self._read_snapshot = rows
            rows = rows.rows
        state_ids = {row["tmccId"] for row in rows}
        if self._selected_id and self._selected_id not in state_ids:
            self._selected_id = 0
        changed = rows != self._rows
        self._rows = rows
        self._settle_route_requests()
        conflict_changed = self._refresh_edit_conflicts()
        if changed or metadata_changed or conflict_changed:
            self.changed.emit()

    @Slot(int)
    def select(self, tmcc_id: int) -> None:
        if any(row["tmccId"] == tmcc_id for row in self._rows):
            self._selected_id = tmcc_id
            self.changed.emit()

    @Slot(str)
    def operate(self, action: str) -> None:
        if not self._selected_id:
            return
        if self._scope == CommandScope.SWITCH:
            command = TMCC1SwitchCommandEnum.THRU if action == "THRU" else TMCC1SwitchCommandEnum.OUT
        else:
            self.fireRoute(self._selected_id)
            return
        self._request_sender(CommandReq.build(command, self._selected_id))

    @Slot(int, str)
    def operateSwitch(self, tmcc_id: int, action: str) -> None:
        if self._scope != CommandScope.SWITCH or action not in {"THRU", "OUT"}:
            return
        if not any(row["tmccId"] == tmcc_id for row in self._rows):
            return
        command = TMCC1SwitchCommandEnum.THRU if action == "THRU" else TMCC1SwitchCommandEnum.OUT
        self._request_sender(CommandReq.build(command, tmcc_id))

    @Slot(int)
    def toggleSwitch(self, tmcc_id: int) -> None:
        if self._scope != CommandScope.SWITCH:
            return
        state = self._view_state(CommandScope.SWITCH, tmcc_id)
        if not isinstance(state, SwitchState):
            return
        command = TMCC1SwitchCommandEnum.OUT if state.is_thru else TMCC1SwitchCommandEnum.THRU
        self._request_sender(CommandReq.build(command, tmcc_id))

    @Slot(int, result=str)
    def switchRoadName(self, tmcc_id: int) -> str:
        state = self._view_state(CommandScope.SWITCH, tmcc_id)
        return self._identity(state)[0] if isinstance(state, SwitchState) else ""

    @Slot(int, result=str)
    def switchRoadNumber(self, tmcc_id: int) -> str:
        state = self._view_state(CommandScope.SWITCH, tmcc_id)
        return self._identity(state)[1] if isinstance(state, SwitchState) else ""

    @Slot(int, result="QVariantList")
    def lcsBoardDetails(self, tmcc_id: int) -> list[dict]:
        state = self._view_state(self._scope, tmcc_id)
        if self._loader is not None:
            return self._read_snapshot.boards.get(tmcc_id, [])
        return lcs_board_details(state, known_device=bool(self._switch_lcs_associations(tmcc_id)))

    @Slot(int, str, str, result=str)
    def saveSwitchIdentity(self, tmcc_id: int, road_name: str, road_number: str) -> str:
        if self._scope != CommandScope.SWITCH or not 1 <= tmcc_id <= 98:
            return "Enter a switch address from 1 to 98."
        road_name = road_name.strip()
        road_number = road_number.strip()
        if len(road_name) > 31:
            return "Road Name must contain no more than 31 characters."
        if road_number and (not road_number.isascii() or not road_number.isdigit() or len(road_number) > 4):
            return "Road Number must contain no more than four digits."
        road_number = road_number.zfill(4) if road_number else ""
        if self._edit_baseline is None or self._edit_address != tmcc_id:
            self._capture_edit(tmcc_id)
        original_baseline = self._edit_baseline
        baseline = original_baseline.snapshot()

        def work():
            state = ComponentStateStore.get_state(CommandScope.SWITCH, tmcc_id, create=False)
            baseline.require_current(
                state if state is not None and not state.is_deleted else None, self._edit_values(state)
            )
            if state is None and self._live_asc2_switch(tmcc_id):
                state = ComponentStateStore.get_state(CommandScope.SWITCH, tmcc_id, create=True)
            if not isinstance(state, SwitchState):
                raise ValueError("The switch record is no longer available.")
            if baseline.record is None:
                baseline.accept({}, created_record=state)
            if state.comp_data is None:
                if not self._live_asc2_switch(tmcc_id):
                    raise ValueError("The switch record is no longer available.")
                state.initialize(CommandScope.SWITCH, tmcc_id)
            current_name, current_number = self._identity(state)
            data = copy(state.comp_data)
            requests = []
            if road_name != current_name:
                requests.append(data.set_road_name_req(road_name))
            if road_number != current_number:
                requests.append(data.set_road_number_req(int(road_number) if road_number else None))
            if requests:
                self._verify_edit_target(baseline, tmcc_id)
                BaseReq.process_sync_reqs([*requests, state])
            return state

        def complete(state):
            if self._edit_baseline is original_baseline:
                original_baseline.accept({"name": road_name, "number": road_number}, created_record=state)

        return self._start_edit("identity", tmcc_id, work, complete)

    @Property(bool, notify=changed)
    def editBusy(self) -> bool:
        return bool(self._edit_pending)

    def _start_edit(self, kind, address, work, complete=None, current=None) -> str:
        key = (kind, address)
        if self._closed:
            return "The controller is closed."
        if self._edit_pending:
            return "Another record operation is in progress."
        token = object()
        self._edit_pending[key] = token
        self.changed.emit()
        immediate_error = [""]

        def finished(value, error):
            if self._closed or self._edit_pending.get(key) is not token:
                return
            del self._edit_pending[key]
            immediate_error[0] = str(error) or "Unable to save this record." if error is not None else ""
            if current is None or current():
                if error is None and complete is not None:
                    complete(value)
                self.editFinished.emit(kind, address, immediate_error[0])
            self.reload()
            self.changed.emit()

        try:
            self._submit_action(work, finished)
        except Exception as exc:
            finished(None, exc)
        return immediate_error[0]

    @Slot(int, result=bool)
    def canClearRecord(self, tmcc_id: int) -> bool:
        if self._edit_address == tmcc_id and self._edit_conflicts:
            return False
        if self._closed or self._clear_pending is not None:
            return False
        if not 1 <= tmcc_id <= 98:
            return False
        if self._loader is not None:
            return tmcc_id in self._read_snapshot.clearable
        return self._clearable_state(self._view_state(self._scope, tmcc_id))

    @staticmethod
    def _clearable_state(state):
        return bool(
            isinstance(state, (SwitchState, RouteState))
            and not state.is_deleted
            and state.is_deletable
            and state.is_comp_data_record
            and state.comp_data is not None
            and (not state.is_comp_data_empty or state.is_user_defined)
        )

    @Property(bool, notify=changed)
    def clearBusy(self) -> bool:
        return self._clear_pending is not None

    @Slot(int, result=str)
    def clearRecord(self, tmcc_id: int) -> str:
        if self._closed:
            return "The controller is closed."
        if self._clear_pending is not None:
            return "A record is already being cleared."
        if not self.canClearRecord(tmcc_id):
            return "No clearable Base 3 record at this TMCC ID."
        state = (
            self._read_snapshot.live_states.get((self._scope, tmcc_id))
            if self._loader is not None
            else ComponentStateStore.get_state(self._scope, tmcc_id, create=False)
        )
        if state is None:
            return "The record is no longer available."
        request = (state, self._route_draft)
        baseline = (
            self._edit_baseline.snapshot()
            if self._edit_baseline is not None and self._edit_address == tmcc_id
            else None
        )
        self._clear_pending = request
        self.changed.emit()

        def work() -> None:
            cleared, error = False, ""
            try:
                current = ComponentStateStore.get_state(self._scope, tmcc_id, create=False)
                if current is not state:
                    raise ValueError("The record was replaced before cleanup started.")
                if baseline is not None:
                    self._verify_edit_target(baseline, tmcc_id)
                cleared = bool(state.clear(notify=True, clear_db=True))
            except Exception as exc:
                error = str(exc) or "The record could not be cleared."
                log.exception("Unable to clear %s %s", self._scope.title, tmcc_id)
            finally:
                if not self._closed:
                    try:
                        current = ComponentStateStore.get_state(self._scope, tmcc_id, create=False)
                        if current is not None and current is not state and not current.is_deleted:
                            cleared, error = False, "The record was replaced while cleanup was running."
                    except Exception as exc:
                        cleared, error = False, str(exc) or "Unable to validate record cleanup."
                        log.exception("Unable to validate record cleanup")
                    self._clearCompleted.emit(request, cleared, error)

        try:
            self._submit_clear(work)
        except Exception as exc:
            log.exception("Unable to start record cleanup")
            self._clearCompleted.emit(request, False, str(exc) or "Unable to start record cleanup.")
        return ""

    @Slot(object, bool, str)
    def _on_clear_completed(self, request, cleared: bool, error: str) -> None:
        if self._closed or self._clear_pending is not request:
            return
        state, draft = request
        self._clear_pending = None
        if cleared:
            error = ""
            if self._scope == CommandScope.ROUTE and self._route_draft is draft:
                self._route_draft = None
                self._route_component_index = -1
        else:
            error = error or "The record could not be cleared."
        # Eligibility and roster rows may be unchanged after a failed cleanup.
        # Notify the busy transition independently so the same hold can retry.
        self.changed.emit()
        self.reload()
        self.clearFinished.emit(state.tmcc_id, error)

    @staticmethod
    def _send_switch_set_address(tmcc_id: int) -> None:
        CommandReq.build(TMCC1SwitchCommandEnum.SET_ADDRESS, tmcc_id).send()

    @Slot(int, result=bool)
    def canProgramSwitchAddress(self, tmcc_id: int) -> bool:
        return self._scope == CommandScope.SWITCH and 1 <= tmcc_id <= 98 and not self._is_asc2_switch(tmcc_id)

    @Slot(int, result=str)
    def programSwitchAddress(self, tmcc_id: int) -> str:
        if self._scope != CommandScope.SWITCH or not 1 <= tmcc_id <= 98:
            return "Enter a switch address from 1 to 98."
        if self._is_asc2_switch(tmcc_id):
            return "This switch address belongs to an ASC2 port."

        def work():
            if self._live_asc2_switch(tmcc_id):
                raise ValueError("This switch address belongs to an ASC2 port.")
            self._send_switch_set_address(tmcc_id)

        return self._start_edit("address", tmcc_id, work)

    def _provision_switch(self, tmcc_id: int, road_name: str, road_number: str, command_control: bool) -> None:
        """Program the switch, persist its Base record, then request authoritative config."""
        if command_control:
            self._send_switch_set_address(tmcc_id)

        state = ComponentStateStore.get_state(CommandScope.SWITCH, tmcc_id, create=True)
        if state is None:
            return
        if state.comp_data is None:
            state.initialize(CommandScope.SWITCH, tmcc_id)

        data = copy(state.comp_data)
        requests = [data.set_road_name_req(road_name)]
        if road_number:
            requests.append(data.set_road_number_req(road_number))
        for request in requests:
            request.send()

        # BASE_SWITCH is deliberately last. Its reply is the authoritative switch config
        # and follows the normal PDI distribution path to the server and connected clients.
        BaseReq(tmcc_id, PdiCommand.BASE_SWITCH).send()

    @staticmethod
    def _live_asc2_switch(tmcc_id: int) -> bool:
        return any(occupant.device.key == "asc2" for occupant in occupants_of(tmcc_id, scope=CommandScope.SWITCH))

    def _is_asc2_switch(self, tmcc_id: int) -> bool:
        return tmcc_id in self._read_snapshot.asc2_ids if self._loader is not None else self._live_asc2_switch(tmcc_id)

    @Slot(int, result="QVariantMap")
    def switchIdentity(self, tmcc_id: int) -> dict:
        """Return the saved identity and ownership of the requested switch address."""
        result = {"exists": False, "asc2Switch": False, "roadName": "", "roadNumber": ""}
        if not 1 <= tmcc_id <= 98:
            return result
        result["asc2Switch"] = self._is_asc2_switch(tmcc_id)
        state = self._view_state(CommandScope.SWITCH, tmcc_id)
        if isinstance(state, SwitchState):
            result["exists"] = True
            if state.comp_data is not None or not result["asc2Switch"]:
                result["roadName"], result["roadNumber"] = self._identity(state)
        return result

    @Slot(int, str, str, bool, bool, result=str)
    def addSwitch(
        self,
        tmcc_id: int,
        road_name: str,
        road_number: str,
        command_control: bool,
        overwrite: bool = False,
    ) -> str:
        """Validate and start provisioning a physical switch; return an error or empty string."""
        if self._scope != CommandScope.SWITCH:
            return "Switch provisioning is only available from the Switch screen."
        if not 1 <= tmcc_id <= 98:
            return "TMCC ID must be between 1 and 98; 99 is the broadcast address."
        if self._is_asc2_switch(tmcc_id):
            return self.saveSwitchIdentity(tmcc_id, road_name, road_number)
        exists = self._view_state(CommandScope.SWITCH, tmcc_id) is not None
        if exists and not overwrite:
            return f"Switch {tmcc_id} already exists."

        road_name = road_name.strip()
        if not road_name:
            return "Road Name is required."
        road_number = road_number.strip()
        if road_number and (not road_number.isdigit() or len(road_number) > 4):
            return "Road Number must contain no more than four digits."
        road_number = road_number.zfill(4) if road_number else ""

        def work():
            if self._live_asc2_switch(tmcc_id):
                raise ValueError("This switch address now belongs to an ASC2 port. Reopen it to edit its identity.")
            if not overwrite and ComponentStateStore.get_state(CommandScope.SWITCH, tmcc_id, create=False) is not None:
                raise ValueError(f"Switch {tmcc_id} already exists.")
            self._provision_switch(tmcc_id, road_name, road_number, command_control)

        return self._start_edit("add", tmcc_id, work)

    @staticmethod
    def _existing_route(state) -> bool:
        return (
            isinstance(state, RouteState)
            and not state.is_deleted
            and state.tmcc_id is not None
            and 1 <= state.tmcc_id <= 99
            and bool(not state.is_comp_data_empty or state.is_user_defined or state.components)
        )

    @staticmethod
    def _live_route(tmcc_id: int) -> RouteState | None:
        state = ComponentStateStore.get_state(CommandScope.ROUTE, tmcc_id, create=False)
        return state if isinstance(state, RouteState) else None

    def _lookup_route(self, tmcc_id: int) -> RouteState | None:
        state = self._view_state(CommandScope.ROUTE, tmcc_id)
        return state if isinstance(state, RouteState) else None

    @Slot()
    def openNewRouteBuilder(self) -> None:
        """Open an unnumbered route draft so components can be selected before assigning its TMCC ID."""
        if self._scope != CommandScope.ROUTE:
            return
        self._edit_baseline = None
        self._edit_address = 0
        self._edit_conflicts = {}
        self._route_draft = RouteDraft(0, ())
        self._route_component_index = -1
        self.changed.emit()

    @Slot(int, result=str)
    def openRouteBuilder(self, tmcc_id: int) -> str:
        if self._scope != CommandScope.ROUTE or not 1 <= tmcc_id <= 98:
            return "Route ID must be an integer from 1 to 98."
        state = self._lookup_route(tmcc_id)
        self._capture_edit(tmcc_id)
        self._route_draft = RouteDraft(
            tmcc_id,
            (state.components or ()) if self._existing_route(state) else (),
            road_name=state.road_name if self._existing_route(state) and state.is_road_name else "",
            road_number=state.road_number if self._existing_route(state) and state.is_road_number else "",
        )
        self._route_component_index = 0 if self._route_draft.components else -1
        self.changed.emit()
        return ""

    @Slot(int, result=str)
    def assignRouteBuilderId(self, tmcc_id: int) -> str:
        if self._route_draft is None:
            return "Open a route before assigning its TMCC ID."
        try:
            self._route_draft.assign_tmcc_id(tmcc_id)
            if self._edit_address != tmcc_id:
                self._capture_edit(tmcc_id)
        except ValueError as exc:
            return str(exc)
        self.changed.emit()
        return ""

    @Slot(int, result=bool)
    def routeExists(self, tmcc_id: int) -> bool:
        return self._existing_route(self._lookup_route(tmcc_id))

    @Slot()
    def closeRouteBuilder(self) -> None:
        self._edit_baseline = None
        self._edit_address = 0
        self._edit_conflicts = {}
        self._route_draft = None
        self._route_component_index = -1
        self.changed.emit()

    @Slot(int)
    def selectRouteComponent(self, index: int) -> None:
        if self._route_draft is not None and 0 <= index < len(self._route_draft.components):
            self._route_component_index = index
            self.changed.emit()

    @Slot(int)
    def toggleRouteComponentDirection(self, index: int) -> None:
        if self._route_draft is not None and 0 <= index < len(self._route_draft.components):
            self._route_component_index = index
            self._route_draft.toggle_switch_direction(index)
            self.changed.emit()

    @Slot(int)
    def moveRouteComponent(self, delta: int) -> None:
        if self._route_draft is None or self._route_component_index < 0:
            return
        self._route_component_index = self._route_draft.move(self._route_component_index, delta)
        self.changed.emit()

    @Slot()
    def removeRouteComponent(self) -> None:
        if self._route_draft is None or self._route_component_index < 0:
            return
        self._route_draft.remove(self._route_component_index)
        count = len(self._route_draft.components)
        self._route_component_index = min(self._route_component_index, count - 1) if count else -1
        self.changed.emit()

    @Slot()
    def clearRouteComponents(self) -> None:
        if self._route_draft is not None:
            self._route_draft.clear()
            self._route_component_index = -1
            self.changed.emit()

    @Slot(str)
    def setRouteComponentPosition(self, position: str) -> None:
        if self._route_draft is None or self._route_component_index < 0:
            return
        component = self._route_draft.components[self._route_component_index]
        if component.is_route or position not in {"THRU", "OUT"}:
            return
        self._route_draft.set_component(
            self._route_component_index,
            component.tmcc_id,
            0 if position == "THRU" else 1,
            self._lookup_route,
        )
        self.changed.emit()

    @Slot(str, int, result=str)
    def addRouteComponent(self, scope_name: str, tmcc_id: int) -> str:
        if self._route_draft is None:
            return "Open a route before adding components."
        if len(self._route_draft.components) >= 16:
            return "A route can contain at most 16 components."
        try:
            scope = CommandScope[scope_name]
        except KeyError:
            return "Choose a switch or route."
        if scope not in {CommandScope.SWITCH, CommandScope.ROUTE}:
            return "Choose a switch or route."
        try:
            self._route_draft.set_component(
                None,
                tmcc_id,
                3 if scope == CommandScope.ROUTE else 0,
                self._lookup_route,
            )
        except ValueError as exc:
            return str(exc)
        self._route_component_index = len(self._route_draft.components) - 1
        self.changed.emit()
        return ""

    @Slot(str, str, result=str)
    def saveRouteBuilder(self, road_name: str, road_number: str) -> str:
        if self._route_draft is None:
            return "Open a route before saving."
        original = self._route_draft
        try:
            original.set_metadata(road_name.strip(), road_number.strip())
            draft = RouteDraft(original.tmcc_id, original.components, original.road_name, original.road_number)
        except ValueError as exc:
            return str(exc)

        baseline = self._edit_baseline.snapshot() if self._edit_baseline is not None else None

        def current_values(state):
            values = self._edit_values(state)
            values.setdefault("components", ())
            return values

        def work():
            state = self._live_route(draft.tmcc_id)
            if baseline is not None:
                baseline.require_current(
                    state if state is not None and not state.is_deleted else None, current_values(state)
                )
            draft.validate(self._live_route)
            if state is None:
                state = ComponentStateStore.get_state(CommandScope.ROUTE, draft.tmcc_id, create=True)
                if state is None:
                    raise ValueError("Unable to create the route state.")
                state.initialize(CommandScope.ROUTE, draft.tmcc_id)
                if baseline is not None:
                    baseline.accept({}, created_record=state)
            requests = draft.build_requests(state, self._live_route)
            if baseline is not None:
                self._verify_edit_target(baseline, draft.tmcc_id)
            BaseReq.process_sync_reqs([*requests, state])

        def complete(_value):
            self._edit_baseline = None
            self._edit_address = 0
            self._edit_conflicts = {}
            self._route_draft = None
            self._route_component_index = -1

        def current():
            return self._route_draft is original and (
                original.tmcc_id,
                original.road_name,
                original.road_number,
                tuple((item.tmcc_id, item.flags) for item in original.components),
            ) == (
                draft.tmcc_id,
                draft.road_name,
                draft.road_number,
                tuple((item.tmcc_id, item.flags) for item in draft.components),
            )

        return self._start_edit("route", draft.tmcc_id, work, complete, current)

    @Property(bool, notify=changed)
    def routeBuilderOpen(self) -> bool:
        return self._route_draft is not None

    @Property(bool, notify=changed)
    def routeBuilderDirty(self) -> bool:
        return self._route_draft is not None and self._route_draft.dirty

    @Property(int, notify=changed)
    def routeBuilderId(self) -> int:
        return self._route_draft.tmcc_id if self._route_draft is not None else 0

    @Property(str, notify=changed)
    def routeBuilderName(self) -> str:
        return self._route_draft.road_name if self._route_draft is not None else ""

    @Property(str, notify=changed)
    def routeBuilderNumber(self) -> str:
        return format_road_number(self._route_draft.road_number) if self._route_draft is not None else ""

    @Property(int, notify=changed)
    def routeComponentIndex(self) -> int:
        return self._route_component_index

    @Property(list, notify=changed)
    def routeComponents(self) -> list[dict]:
        if self._route_draft is None:
            return []
        rows = []
        for index, component in enumerate(self._route_draft.components):
            scope = CommandScope.ROUTE if component.is_route else CommandScope.SWITCH
            state = self._view_state(scope, component.tmcc_id)
            name = self._identity(state)[0] if state is not None else ""
            rows.append(
                {
                    "index": index,
                    "tmccId": component.tmcc_id,
                    "scope": scope.name,
                    "name": name or f"{scope.title} {component.tmcc_id:02d}",
                    "position": ("ROUTE" if component.is_route else "THRU" if component.is_thru else "OUT"),
                    "turnoutDirection": "LEFT" if component.is_left else "RIGHT" if component.is_right else "",
                }
            )
        return rows

    @Property(list, notify=changed)
    def routeCandidates(self) -> list[dict]:
        if self._route_draft is None:
            return []
        rows = []
        for scope in (CommandScope.SWITCH, CommandScope.ROUTE):
            for state in self._view_states(scope):
                if state.is_deleted or not 1 <= state.tmcc_id <= 99:
                    continue
                if scope == CommandScope.ROUTE and state.tmcc_id == self._route_draft.tmcc_id:
                    continue
                name, road_number = self._identity(state)
                rows.append(
                    {
                        "tmccId": int(state.tmcc_id),
                        "scope": scope.name,
                        "name": name or f"{scope.title} {state.tmcc_id:02d}",
                        "roadNumber": road_number,
                        "userDefined": bool(state.is_user_defined),
                    }
                )
        return rows

    @Slot(int)
    def fireRoute(self, tmcc_id: int) -> None:
        if self._scope != CommandScope.ROUTE:
            return
        if self._closed or not any(row["tmccId"] == tmcc_id for row in self._rows):
            return
        self._pending_routes[tmcc_id] = monotonic() + self.ROUTE_REQUEST_TIMEOUT
        self._route_timer.start()
        self.pendingRoutesChanged.emit()
        try:
            request = CommandReq.build(TMCC2RouteCommandEnum.FIRE, tmcc_id)
            self._request_sender(request)
        except Exception:
            self._pending_routes.pop(tmcc_id, None)
            self._finish_pending_update()
            raise

    @Property(list, notify=pendingRoutesChanged)
    def pendingRouteIds(self) -> list[int]:
        return list(self._pending_routes)

    def _finish_pending_update(self) -> None:
        if not self._pending_routes:
            self._route_timer.stop()
        self.pendingRoutesChanged.emit()

    def _settle_route_requests(self) -> None:
        if not self._pending_routes:
            return
        waiting = {row["tmccId"] for row in self._rows if row["stateText"] != "Aligned"}
        settled = self._pending_routes.keys() - waiting
        if settled:
            for tmcc_id in settled:
                del self._pending_routes[tmcc_id]
            self._finish_pending_update()

    @Slot()
    def _expire_route_requests(self) -> None:
        now = monotonic()
        expired = [tmcc_id for tmcc_id, deadline in self._pending_routes.items() if deadline <= now]
        if expired:
            for tmcc_id in expired:
                del self._pending_routes[tmcc_id]
            self._finish_pending_update()

    @Slot()
    def halt(self) -> None:
        self._request_sender(CommandReq.build(TMCC1HaltCommandEnum.HALT))

    @Property(str, constant=True)
    def scope(self) -> str:
        return self._scope.name

    @Property(list, notify=changed)
    def rows(self) -> list[dict]:
        return self._rows

    @Property(int, notify=changed)
    def selectedId(self) -> int:
        return self._selected_id

    @Property(str, notify=changed)
    def roadName(self) -> str:
        state = self._state()
        return self._identity(state)[0] if state is not None else ""

    @Property(str, notify=changed)
    def roadNumber(self) -> str:
        state = self._state()
        return self._identity(state)[1] if state is not None else ""

    @Property(str, notify=changed)
    def stateText(self) -> str:
        state = self._state()
        return self._state_text(state) if state is not None else ""

    @Property(bool, notify=changed)
    def isThru(self) -> bool:
        state = self._state()
        return isinstance(state, SwitchState) and state.is_thru

    @Property(bool, notify=changed)
    def isOut(self) -> bool:
        state = self._state()
        return isinstance(state, SwitchState) and state.is_out
