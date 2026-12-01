#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import logging
from collections import defaultdict
from copy import deepcopy
import time
from threading import Condition, Event, Thread

from ..comm.comm_buffer import CommBuffer
from ..comm.command_listener import CommandDispatcher, SYNCING, SYNC_COMPLETE
from ..db.component_state_store import ComponentStateStore
from .comp_data import CompData, EngineData, TrainData
from .components import ConsistComponent
from ..pdi.amc2_req import Amc2StateSync
from ..pdi.base_req import BaseReq
from ..pdi.constants import D4Action, PdiCommand
from ..pdi.d4_req import D4Req
from ..pdi.pdi_listener import PdiListener
from ..pdi.pdi_req import AllReq, PdiReq
from ..pdi.pdi_state_store import PdiStateStore
from ..protocol.constants import CommandScope, PROGRAM_NAME
from ..protocol.multibyte.multibyte_constants import UnitAssignment

log = logging.getLogger(__name__)


class StartupState(Thread):
    def __init__(
        self,
        listener: PdiListener,
        dispatcher: CommandDispatcher,
        pdi_state_store: PdiStateStore,
        force_sync: bool = False,
        no_d4: bool = False,
        repair: bool = False,
        request_sender: PdiListener | CommBuffer | None = None,
    ) -> None:
        """Discover initial state; repair unset assignments only when explicitly enabled.

        ``repair=True`` enables repairs after a fresh, complete roster scan.
        Clients provide their normal proxy as ``request_sender``; subscriptions
        remain on their local PDI listener. The default performs discovery without repair writes
        or collecting the detached snapshots needed by repairs.
        """
        super().__init__(daemon=True, name=f"{PROGRAM_NAME} Startup State Sniffer")
        self.pdi_listener = listener
        self._request_sender = request_sender if request_sender is not None else listener
        self.pdi_dispatcher = listener.dispatcher if listener else None
        self.pdi_state_store = pdi_state_store
        self._force_sync = force_sync
        self._no_d4 = no_d4
        self._repair_enabled = repair is True
        self._d4_train_count_requested = False
        self._cv = Condition()
        self._ev = Event()
        self._waiting_for = dict()
        self._processed_configs = set()
        # Only correlated, complete replies from this startup scan authorize repairs.
        # Broadcast subscribers run before component state updates, so retain detached
        # reply data instead of assuming the shared store has processed the last reply.
        self._repair_records: dict[tuple[CommandScope, int], EngineData] = {}
        self._repair_2d_reads: set[tuple[CommandScope, int]] = set()
        self._repair_d4_counts: dict[PdiCommand, int] = {}
        self._repair_d4_ends: set[PdiCommand] = set()
        self._repair_snapshot_invalid = False
        self._repairs_started = False
        self._sync_state = ComponentStateStore.get_state(CommandScope.SYNC, 99)
        self._sync_complete = False
        self._show_elapsed = True
        self._dispatcher = dispatcher
        self._dispatcher.offer(SYNCING)
        self.start()

    def __call__(self, message: object) -> None:
        """Receive PDI replies through the generic Subscriber callback interface."""
        if not isinstance(message, PdiReq):
            return
        cmd = message
        with self._cv:
            response_key = cmd.as_key
            if isinstance(cmd, D4Req) and cmd.action == D4Action.FIRST_REC:
                # FIRST_REC requests use record 0, but replies carry the actual first
                # record number (or the unset sentinel). Match the request without losing that seed.
                response_key = (0, cmd.pdi_command, cmd.action, cmd.scope)
            if response_key in self._waiting_for:
                self._capture_repair_record(cmd)
            self._waiting_for.pop(response_key, None)
        req = None
        action = cmd.action
        if action is not None and action.is_config and self._config_key(cmd) not in self._processed_configs:
            # register the device; registration returns a list
            # of pdi commands to send to get device state
            state_requests = self.pdi_state_store.register_pdi_device(cmd)
            self._processed_configs.add(self._config_key(cmd))
            if state_requests:
                for state_request in state_requests:
                    self._request_sender.enqueue_command(state_request)
        elif isinstance(cmd, BaseReq) and cmd.pdi_command == PdiCommand.BASE_MEMORY:
            if cmd.scope == CommandScope.TRAIN and cmd.tmcc_id == 98:
                self._dispatcher.offer(SYNC_COMPLETE)
                self._sync_complete = True
            # send a request to the base to get the next engine/train/acc/switch/route record (0x26)
            if cmd.tmcc_id < 98 and cmd.data_length == PdiReq.scope_record_length(cmd.scope):
                req = BaseReq(cmd.tmcc_id + 1, PdiCommand.BASE_MEMORY, scope=cmd.scope)
        elif isinstance(cmd, D4Req):
            req = None
            if cmd.action == D4Action.COUNT:
                if cmd.count:
                    req = D4Req(0, cmd.pdi_command, D4Action.FIRST_REC)
                    log.debug(
                        f"Found {cmd.count} 4-digit {'train' if cmd.pdi_command == PdiCommand.D4_TRAIN else 'engine'}s."
                    )
                elif cmd.count == 0 and cmd.pdi_command == PdiCommand.D4_ENGINE:
                    req = self._start_d4_train_discovery()
            elif cmd.action in {D4Action.FIRST_REC, D4Action.NEXT_REC}:
                if cmd.next_record_no is not None and cmd.next_record_no != 0xFFFF:
                    # NEXT_REC returns the requested record's CompData and the following record number.
                    # The dispatcher can populate the D4 roster directly from this response.
                    req = D4Req(cmd.next_record_no, cmd.pdi_command, D4Action.NEXT_REC, data_length=0xC0)
                elif cmd.next_record_no == 0xFFFF and cmd.pdi_command == PdiCommand.D4_ENGINE:
                    req = self._start_d4_train_discovery()
        if req:
            with self._cv:
                self._waiting_for[req.as_key] = req
            self._request_sender.enqueue_command(req)
        else:
            with self._cv:
                if not self._waiting_for:
                    self._ev.set()
                    self._cv.notify_all()

    def _capture_repair_record(self, cmd: PdiReq) -> None:
        """Retain fresh roster evidence while the response bookkeeping lock is held.

        Inactive 2D records count as successful reads but never become candidates.
        Truncated/error replies cannot authorize a database modification, even if discovery otherwise
        reaches its completion event. Unsolicited packets are excluded by the caller.
        """
        if not self._repair_enabled or self.pdi_dispatcher is None:
            return
        if cmd.scope not in (CommandScope.ENGINE, CommandScope.TRAIN):
            return
        if isinstance(cmd, D4Req):
            if cmd.action == D4Action.COUNT:
                if isinstance(cmd.count, int) and cmd.count >= 0:
                    self._repair_d4_counts[cmd.pdi_command] = cmd.count
                    if cmd.count == 0:
                        self._repair_d4_ends.add(cmd.pdi_command)
                return
            if cmd.next_record_no == 0xFFFF:
                self._repair_d4_ends.add(cmd.pdi_command)
            if cmd.action == D4Action.FIRST_REC:
                return
        elif not isinstance(cmd, BaseReq) or cmd.pdi_command != PdiCommand.BASE_MEMORY:
            return
        elif cmd.status != 0:
            self._repair_snapshot_invalid = True
            return
        data = cmd.comp_data
        payload = cmd.data_bytes
        if (
            not cmd.is_comp_data_record
            or not isinstance(data, EngineData)
            or data.scope != cmd.scope
            or data.tmcc_id != cmd.tmcc_id
            or cmd.start != 0
            or not isinstance(payload, bytes)
            or len(payload) < PdiReq.scope_record_length(cmd.scope)
        ):
            self._repair_snapshot_invalid = True
            return
        key = cmd.scope, cmd.tmcc_id
        self._repair_records[key] = deepcopy(data)
        if isinstance(cmd, BaseReq):
            self._repair_2d_reads.add(key)

    def _repair_train_assignments(self) -> None:
        """Repair wholly unset 2D assignments after successful server discovery.

        Both bytes must be 255 and exactly one real engine member must identify the
        owner. Hybrid members use a unique 4D train pseudo ID. Partial assignments,
        duplicate membership, invalid records, and incomplete scans remain unchanged.
        No locomotive programming or optimistic local state mutation is performed.
        """
        if not self._repair_enabled or self.pdi_dispatcher is None:
            return
        with self._cv:
            if self._repairs_started:
                return
            expected_reads = {
                (scope, address) for scope in (CommandScope.ENGINE, CommandScope.TRAIN) for address in range(1, 99)
            }
            complete = not self._waiting_for and expected_reads.issubset(self._repair_2d_reads)
            if not self._no_d4:
                for command, scope in (
                    (PdiCommand.D4_ENGINE, CommandScope.ENGINE),
                    (PdiCommand.D4_TRAIN, CommandScope.TRAIN),
                ):
                    count = sum(s == scope and address > 99 for s, address in self._repair_records)
                    complete = (
                        complete and command in self._repair_d4_ends and self._repair_d4_counts.get(command) == count
                    )
            if not complete or self._repair_snapshot_invalid:
                log.warning("Skipping startup train assignment repairs: the fresh roster scan is incomplete or invalid")
                return
            self._repairs_started = True
            records = dict(self._repair_records)

        memberships: dict[int, list[tuple[TrainData, ConsistComponent]]] = defaultdict(list)
        pseudo_owners: dict[int, list[int]] = defaultdict(list)
        for (scope, address), train in records.items():
            if scope != CommandScope.TRAIN or not isinstance(train, TrainData) or not train.is_user_defined():
                continue
            if address > 99 and isinstance(train.pseudo_train_id, int) and 100 <= train.pseudo_train_id <= 127:
                pseudo_owners[train.pseudo_train_id].append(address)
            # Keep invalid owners in the membership list so they cannot make a
            # conflicting engine appear to belong uniquely to another train.
            for component in train.consist_comps or ():
                if not component.is_accessory and not component.is_train_link:
                    memberships[component.tmcc_id].append((train, component))
        for (scope, address), engine in sorted(records.items(), key=lambda item: (item[0][0].value, item[0][1])):
            if (
                scope != CommandScope.ENGINE
                or not 1 <= address <= 98
                or not engine.is_user_defined()
                or engine.record_type != 4
                or engine.train_tmcc_id != 255
                or engine.train_unit != 255
            ):
                continue
            owners = memberships.get(address, [])
            if not owners:
                continue
            if len(owners) != 1:
                log.warning(
                    "Engine %s: skipping startup assignment repair; duplicate or multiple consist membership", address
                )
                continue
            train, component = owners[0]
            train_id = train.tmcc_id
            reference = train_id if train_id <= 98 else train.pseudo_train_id
            valid_owner = (
                train.record_type in ((3,) if train_id <= 98 else (3, 13))
                and isinstance(reference, int)
                and (
                    (1 <= train_id <= 98)
                    or (train_id > 99 and 100 <= reference <= 127 and len(pseudo_owners[reference]) == 1)
                )
                and isinstance(component.flags, int)
                and not isinstance(component.flags, bool)
                and 0 <= component.flags <= 255
            )
            if not valid_owner:
                log.warning(
                    "Engine %s: skipping startup assignment repair; Train %s has invalid or ambiguous configuration",
                    address,
                    train_id,
                )
                continue
            current = ComponentStateStore.get().query(CommandScope.ENGINE, address)
            if current is not None and not isinstance(current, list):
                with current.synchronizer:
                    data = current.comp_data
                    assignment_changed = isinstance(data, EngineData) and (
                        data.train_tmcc_id != 255 or data.train_unit != 255
                    )
                    if current.is_deleted or current.is_lcs or assignment_changed:
                        log.warning(
                            "Engine %s: skipping startup assignment repair; assignment changed during discovery",
                            address,
                        )
                        continue
            unit = component.flags & 7
            # A bytes value uses CompData's existing raw-payload machinery to write
            # the adjacent Train TMCC ID and unit together as one update package.
            packages = CompData.field_to_updates("TRAIN_ADDRESS", address, data=bytes((reference, unit)))
            try:
                # Refuse any package that could touch linked-list bytes 0 and 1,
                # or any field outside the two assignment bytes (0x1C and 0x1D).
                # Check every package before sending even the first write.
                if len(packages) != 1 or any(
                    package.offset != 0x1C or package.length != 2 or package.data_bytes != bytes((reference, unit))
                    for package in packages
                ):
                    raise ValueError("Startup assignment repair must write only bytes 0x1C and 0x1D")
                for package in packages:
                    self._request_sender.enqueue_command(package.as_request(address, CommandScope.ENGINE))
                # Unsubscribe the startup walker before entering this method. The
                # full reread then updates normal server state and all clients without
                # starting another roster walk. FIFO dispatch places the reread after its update.
                self._request_sender.enqueue_command(
                    BaseReq(address, PdiCommand.BASE_MEMORY, scope=CommandScope.ENGINE)
                )
                assignment = UnitAssignment(unit)
                log.info(
                    "Engine %s: repairing train assignment; setting Train TMCC ID: %s, Train Unit: %s %s (%s)",
                    address,
                    reference,
                    assignment.position,
                    assignment.direction,
                    unit,
                )
            except (OSError, RuntimeError, ValueError):
                log.exception("Engine %s: startup train assignment repair failed", address)

    def _start_d4_train_discovery(self) -> D4Req | None:
        """Request the train count once the engine roster has reached its end."""
        with self._cv:
            if self._no_d4 or self._d4_train_count_requested:
                return None
            self._d4_train_count_requested = True
        return D4Req(0, PdiCommand.D4_TRAIN, D4Action.COUNT)

    @staticmethod
    def _config_key(cmd: PdiReq) -> bytes:
        """
        Generates a unique configuration key based on the provided PdiReq command.

        Summary:
        This static method combines the byte representations of various attributes
        from a PdiReq command object to generate a unique byte key. The resulting
        key is composed of the PdiReq command's bytes, tmcc_id converted to a single
        byte, and the action's bytes.

        Args:
        cmd (PdiReq): The command object containing the attributes to be used in
        constructing the configuration key.

        Returns:
        bytes: The concatenated byte string representing the configuration key.
        """
        action = cmd.action
        if action is None:
            raise ValueError("A configuration action is required")
        byte_str = cmd.pdi_command.as_bytes
        byte_str += cmd.tmcc_id.to_bytes(1, byteorder="big")
        byte_str += action.as_bytes
        return byte_str

    def run(self) -> None:
        self.pdi_listener.subscribe_any(self)
        self._request_sender.enqueue_command(AllReq())
        self._request_sender.enqueue_command(BaseReq(0, PdiCommand.BASE))
        if self._no_d4:
            log.info("Omitting 4-digit engines and trains...")
        else:
            # Train rosters reference engine record numbers, so discover engines first.
            req = D4Req(0, PdiCommand.D4_ENGINE, D4Action.COUNT)
            with self._cv:
                self._waiting_for[req.as_key] = req
            self._request_sender.enqueue_command(req)
        # Request engine/sw/acc roster at startup; do this by asking for
        # Eng/Train/Acc/Sw/Route then examining the rev links returned until
        # we find one out of range; make a request for each discovered entity
        for scope in [
            CommandScope.ENGINE,
            CommandScope.TRAIN,
            CommandScope.SWITCH,
            CommandScope.ACC,
            CommandScope.ROUTE,
        ]:
            req = BaseReq(1, PdiCommand.BASE_MEMORY, scope=scope)
            with self._cv:
                self._waiting_for[req.as_key] = req
            self._request_sender.enqueue_command(req)

        # now wait for all responses; this will not track LCS devices reporting their config
        # because of the AllReq
        total_time = 0
        started_at = time.monotonic()
        ev_set = False
        while total_time < 120:  # only listen for 2 minutes
            self._ev.wait(0.25)
            elapsed = round(time.monotonic() - started_at)
            # Awaits responses with timeout; forces sync completion if prolonged
            if self._ev.is_set() or (ev_set is True) or len(self._waiting_for) == 0:
                self._ev.clear()
                ev_set = True
                if elapsed >= 0 and self._show_elapsed:
                    log.info(f"Initial state loaded from Lionel Base: {elapsed:.2f} seconds elapsed.")
                    break
            elif elapsed >= 30 and self._force_sync and not self._sync_complete:
                log.warning("Forcing sync complete...")
                self._dispatcher.offer(SYNC_COMPLETE)
                self._show_elapsed = False
                self._sync_complete = True
            total_time += 0.25
        # register handlers for special cases where additional processing
        # is required to process state
        if self.pdi_dispatcher is not None and self.pdi_dispatcher.is_server:
            _ = Amc2StateSync(self.pdi_listener)
        # print out any stragglers; this is an error we should address
        for k, v in self._waiting_for.items():
            log.info(f"No initial state loaded for {k.as_key if hasattr(k, 'as_key') else k}: {v}")
        self.pdi_listener.unsubscribe_any(self)

        if self._repair_enabled:
            self._repair_train_assignments()
