#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

"""Read-only checks of state snapshots and their Base 3 configuration records."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .comp_data import CompData, SCOPE_TO_COMP_MAP
from .components import ConsistComponent
from ..pdi.pdi_req import PdiReq
from ..pdi.pdi_device import PdiDevice, PdiDeviceConfig
from ..protocol.constants import CONTROL_TYPE, LOCO_CLASS, LOCO_TYPE, SOUND_TYPE, CommandScope

if TYPE_CHECKING:
    from .component_state import ComponentState

log = logging.getLogger(__name__)
SCOPES = (
    CommandScope.ENGINE,
    CommandScope.TRAIN,
    CommandScope.SWITCH,
    CommandScope.ACC,
    CommandScope.ROUTE,
    CommandScope.IRDA,
)
DEVICES = (PdiDevice.ASC2, PdiDevice.AMC2, PdiDevice.BPC2, PdiDevice.STM2, PdiDevice.IRDA)
# These are stored Base 3 scales, before the conversions in CompData/state properties.
RANGES = {
    "speed": 199,
    "target_speed": 199,
    "speed_limit": 199,
    "max_speed": 199,
    "smoke": 3,
    "train_brake": 15,
    "momentum": 127,
    "train_unit": 7,
    "train_unit_4d": 7,
    "road_name_len": 31,
    "road_number_len": 4,
}
ENUMS = {"control_type": CONTROL_TYPE, "sound_type": SOUND_TYPE, "engine_type": LOCO_TYPE, "engine_class": LOCO_CLASS}


FIELD_NAMES = {
    "tmcc_id": "TMCC ID",
    "pseudo_train_id": "Pseudo-train ID",
    "train_tmcc_id": "Train TMCC ID",
    "record_no": "Record number",
    "train_record_no": "Train record number",
    "train_unit_4d": "4D train unit",
    "road_name_len": "Road name length",
    "road_number_len": "Road number length",
    "max_speed": "Maximum speed",
    "prev_link": "Previous link",
    "next_link": "Next link",
    "rpm_labor": "RPM/labor",
    "lc_flags": "LC flags",
    "min_os": "Minimum OS version",
    "tsdb_left": "Left TSDB setting",
    "tsdb_right": "Right TSDB setting",
    "control_id": "Control ID",
}


def field_name(field: str) -> str:
    """Convert configuration attribute names to readable diagnostic labels."""
    if field.startswith("unk_"):
        return f"Unknown field (0x{field[4:].upper()})"
    return FIELD_NAMES.get(field, field.replace("_", " ").capitalize())


@dataclass
class Record:
    """Detached state identity, lifecycle flags, and a deep copy of CompData.

    Store keys are retained separately so misplaced states can be diagnosed.
    ``configured`` distinguishes a default placeholder from received Base 3 data.
    No live state object or synchronization primitive is retained in the snapshot.
    """

    scope: CommandScope
    address: int
    data: CompData | None
    deleted: bool = False
    deletable: bool = True
    device: PdiDevice | None = None
    parent_id: int | None = None
    record_no: int | None = None
    lcs: bool = False
    configured: bool = True
    store_scope: CommandScope | None = None
    store_address: int | None = None

    @classmethod
    def capture(
        cls, state: ComponentState, store_scope: CommandScope | None = None, store_address: int | None = None
    ) -> Record:
        """Copy configuration while holding the state lock; never request missing data."""
        with state.synchronizer:
            source = getattr(state, "parent", None) or state
            device = next((d for d in DEVICES if getattr(source, "is_" + d.name.lower(), False)), None)
            if (
                state.scope == CommandScope.IRDA
                or source.scope == CommandScope.IRDA
                or getattr(state, "is_sensor_track", False)
            ):
                device = PdiDevice.IRDA
            address = state.address
            if address is None:
                address = 0
            snapshot = cls(
                state.scope,
                address,
                deepcopy(state.comp_data),
                state.is_deleted,
                state.is_deletable,
                device,
                getattr(state, "parent_id", None) or state.address,
                getattr(state, "record_no", None),
                state.is_lcs,
                not getattr(state, "is_comp_data_empty", state.comp_data is None),
                store_scope,
                store_address,
            )
        return snapshot

    @property
    def label(self) -> str:
        return f"{self.scope.title} {self.address}"

    def value(self, field: str) -> Any:
        return getattr(self.data, field, None) if self.data is not None else None


@dataclass(frozen=True)
class Finding:
    """One diagnostic; inconclusive means evidence is missing, not proven corrupt."""

    subject: str
    message: str
    inconclusive: bool = False


class StateValidator:
    """Validate detached records; never create states, resolve lazy indexes, or send commands."""

    def __init__(
        self,
        records: Iterable[Record],
        configs: Iterable[PdiDeviceConfig] = (),
        sentinels: dict[CommandScope, tuple[int, int]] | None = None,
        verbose: bool = False,
    ) -> None:
        self.records: dict[tuple[CommandScope, int], Record] = {
            (r.store_scope or r.scope, r.address if r.store_address is None else r.store_address): r for r in records
        }
        self.configs = list(configs)
        self.sentinels = sentinels or {}
        self.verbose = verbose
        self.findings: list[Finding] = []
        # Retain findings for the current target even if already logged for another
        # scope. Shared relationship checks must never produce a false success.
        self.last_findings: list[Finding] = []
        self.pseudo: dict[int, list[Record]] = defaultdict(list)
        self.memberships: dict[tuple[CommandScope, int], list[Record]] = defaultdict(list)
        self.coverage: dict[tuple[CommandScope, int], list[PdiDeviceConfig]] = defaultdict(list)
        for r in self.records.values():
            if r.scope == CommandScope.TRAIN and not r.deleted and not r.lcs:
                pid = r.value("pseudo_train_id")
                if isinstance(r.address, int) and r.address > 99 and pid not in (None, 255):
                    self.pseudo[pid].append(r)
                for c in r.value("consist_comps") or ():
                    scope = CommandScope.ACC if c.is_accessory else CommandScope.ENGINE
                    if not c.is_train_link:
                        self.memberships[scope, c.tmcc_id].append(r)
        for config in self.configs:
            span = self.device_span(config)
            if span:
                scope, count = span
                for address in range(config.tmcc_id, config.tmcc_id + count):
                    self.coverage[scope, address].append(config)
            if config.device == PdiDevice.IRDA:
                # Sensor Tracks also have an accessory proxy linked to the IRDA
                # state by ComponentStateStore._process_config_cache. The proxy
                # uses the same configuration, not a separate accessory module.
                proxy = self.records.get((CommandScope.ACC, config.tmcc_id))
                if proxy is not None and proxy.device == PdiDevice.IRDA and proxy.parent_id == config.tmcc_id:
                    self.coverage[CommandScope.ACC, proxy.address].append(config)

    def report(self, subject: str, message: str, inconclusive: bool = False) -> None:
        """Log and retain each distinct diagnostic once per validation run."""
        finding = Finding(subject, message, inconclusive)
        if finding not in self.last_findings:
            self.last_findings.append(finding)
        if finding not in self.findings:
            self.findings.append(finding)
            log.warning("%s: %s%s", subject, "inconclusive: " if inconclusive else "", message)

    def run(self, scope: CommandScope | None = None, address: int | None = None) -> list[Finding]:
        """Check selected states using the complete snapshot as relationship context."""
        self.last_findings = []
        selected = [
            r
            for r in self.records.values()
            if (scope is None or (r.store_scope or r.scope) == scope)
            and (address is None or (r.address if r.store_address is None else r.store_address) == address)
        ]
        if address is not None and not selected:
            self.report(f"{scope.title if scope is not None else 'Object'} {address}", "object does not exist")
        for r in selected:
            before = len(self.findings)
            try:
                self.check_record(r)
            except (ValueError, TypeError, AttributeError) as exc:
                self.report(r.label, f"malformed configuration prevents remaining object checks: {exc}")
            if self.verbose:
                log.info("%s: checked; %s finding(s)", r.label, len(self.findings) - before)
        for s in SCOPES:
            if s != CommandScope.IRDA and (scope is None or scope == s):
                self.check_links(s, address)
        return self.findings

    def check_record(self, r: Record) -> None:
        """Check identity and fields before dispatching scope-specific relationship checks."""
        limit = 9999 if r.scope in (CommandScope.ENGINE, CommandScope.TRAIN) else 99
        if not isinstance(r.address, int) or isinstance(r.address, bool) or not 1 <= r.address <= limit:
            self.report(r.label, f"Invalid TMCC ID; expected: 1 - {limit}; found: {r.address!r}")
            return
        if r.store_scope is not None and (r.store_scope != r.scope or r.store_address != r.address):
            self.report(r.label, f"state identity disagrees with store key {r.store_scope.title} {r.store_address}")
        if r.deleted:
            return
        if r.lcs:
            self.check_lcs_state(r)
        if r.data is None or not r.configured:
            if not r.lcs:
                self.report(r.label, "Base 3 configuration is unavailable", True)
            return
        if r.value("tmcc_id") != r.address or r.value("scope") != r.scope:
            self.report(r.label, "state identity disagrees with Base 3 configuration identity")
        self.check_fields(r)
        if r.scope == CommandScope.ENGINE:
            self.check_engine(r)
        elif r.scope == CommandScope.TRAIN and not r.lcs:
            self.check_train(r)
        elif r.scope == CommandScope.ROUTE:
            self.check_route(r)
        if r.address > 99 and r.scope in (CommandScope.ENGINE, CommandScope.TRAIN):
            if r.record_no is None:
                self.report(r.label, "4D Base 3 record number is unavailable", True)
            elif not 0 <= r.record_no < 65535:
                self.report(r.label, f"Invalid 4D record number; expected: 0 - 65534; found: {r.record_no!r}")
            else:
                duplicates = [
                    o
                    for o in self.records.values()
                    if o.scope == r.scope and o.address != r.address and not o.deleted and o.record_no == r.record_no
                ]
                if duplicates:
                    self.report(
                        r.label, f"4D record number {r.record_no} also belongs to {[o.address for o in duplicates]}"
                    )

    def check_fields(self, r: Record) -> None:
        """Check raw storage scales before conversions can round, clamp, or mask errors."""
        key = (r.scope, "D4") if r.address > 99 else r.scope
        for handler in SCOPE_TO_COMP_MAP.get(key, {}).values():
            field = handler.field[1:]
            value = r.value(field)
            if isinstance(value, int) and not 0 <= value < (1 << (8 * handler.length)):
                self.report(
                    r.label,
                    f"{field_name(field)} incorrect; expected: 0 - {(1 << (8 * handler.length)) - 1}; found: {value}",
                )
        for field, maximum in RANGES.items():
            value = r.value(field)
            if value is None or value == 255:
                if self.verbose and value == 255:
                    log.info("%s: %s is undefined (255)", r.label, field_name(field))
                continue
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= maximum:
                self.report(
                    r.label,
                    f"{field_name(field)} incorrect; expected: 0 - {maximum} or 255 (undefined); found: {value!r}",
                )
        for field, values in ENUMS.items():
            value = r.value(field)
            if value not in (None, 255) and value not in values:
                expected = ", ".join(map(str, sorted(set(values) | {255})))
                self.report(r.label, f"{field_name(field)} incorrect; expected: {expected}; found: {value!r}")
        # Fields whose entire byte range is meaningful (fuel/water 255 means full,
        # and rpm_labor packs RPM and labor) must not be treated as undefined.
        for field in (
            "fuel_level",
            "water_level",
            "rpm_labor",
            "soft_status",
            "lighting",
            "lc_flags",
            "momentum_setting",
            "labor_level",
            "min_os",
            "tsdb_left",
            "tsdb_right",
            "control_id",
        ):
            value = r.value(field)
            if value is not None and (not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 255):
                self.report(r.label, f"{field_name(field)} incorrect; expected: 0 - 255; found: {value!r}")
        expected_type = {
            CommandScope.SWITCH: 0,
            CommandScope.ACC: 1,
            CommandScope.ROUTE: 2,
            CommandScope.TRAIN: 3,
            CommandScope.ENGINE: 4,
        }.get(r.scope)
        # The D4 envelope preserves distinct Base 3 record markers. Existing
        # captures use 12/14 for engines and 13 for trains; library-created
        # defaults retain the standard 4/3 markers. Do not apply a 2D-only rule.
        expected_types = (expected_type,)
        if r.address > 99 and r.scope == CommandScope.ENGINE:
            expected_types = (4, 12, 14)
        elif r.address > 99 and r.scope == CommandScope.TRAIN:
            expected_types = (3, 13)
        if (
            expected_type is not None
            and r.value("record_type") is not None
            and r.value("record_type") not in expected_types
        ):
            expected = " or ".join(str(value) for value in expected_types)
            self.report(r.label, f"Record type incorrect; expected: {expected}; found: {r.value('record_type')!r}")
        for field, maximum in (("road_name", 31), ("road_number", 4)):
            text = r.value(field)
            length = r.value(field + "_len")
            if text is not None and (not isinstance(text, str) or len(text) > maximum):
                self.report(
                    r.label,
                    f"{field_name(field)} incorrect; expected: text of at most {maximum} characters; found: {text!r}",
                )
            # decode_text strips padding; a stored length can include that padding.
            if isinstance(text, str) and isinstance(length, int) and length != 255 and len(text) > length:
                self.report(
                    r.label, f"{field_name(field)} length incorrect; expected: at most {length}; found: {len(text)}"
                )

    def reference(self, owner: Record, scope: CommandScope, address: int) -> Record | None:
        """Resolve a snapshot reference and distinguish deleted targets from missing ones."""
        target = self.records.get((scope, address))
        if target is None or target.deleted:
            self.report(owner.label, f"references {'deleted' if target else 'missing'} {scope.title} {address}")
            return None
        return target

    def assigned_train(self, r: Record) -> Record | None:
        """Resolve 2D IDs, hybrid pseudo IDs, and 4D record numbers without lazy indexes."""
        if r.address > 99:
            number = r.value("train_record_no")
            if number in (None, 65535):
                return None
            matches = [
                t
                for t in self.records.values()
                if t.scope == CommandScope.TRAIN and not t.deleted and t.record_no == number
            ]
            if len(matches) != 1:
                self.report(
                    r.label,
                    f"Train record {number} matching train count incorrect; expected: 1; found: {len(matches)}",
                )
                return None
            return matches[0]
        raw = r.value("train_tmcc_id")
        if raw in (None, 255):
            return None
        if isinstance(raw, int) and 1 <= raw <= 98:
            return self.reference(r, CommandScope.TRAIN, raw)
        if isinstance(raw, int) and 100 <= raw <= 127:
            matches = self.pseudo[raw]
            if len(matches) != 1:
                if not matches:
                    self.report(r.label, f"assigned to pseudo-train {raw}, but no matching 4D train found")
                else:
                    owners = ", ".join(str(t.address) for t in sorted(matches, key=lambda t: t.address))
                    self.report(
                        r.label, f"assigned to pseudo-train {raw}, but multiple 4D trains use that ID: {owners}"
                    )
                return None
            return matches[0]
        self.report(r.label, f"Invalid Train TMCC ID; expected: 1 - 98 or 255; found: {raw!r}")
        return None

    def check_engine(self, r: Record) -> None:
        """Check assignment in both directions and detect membership in multiple consists."""
        train = self.assigned_train(r)
        owners = self.memberships[r.scope, r.address]
        if len(owners) > 1:
            self.report(r.label, f"belongs to multiple consists: {[t.address for t in owners]}")
        if train is not None and train not in owners:
            self.report(r.label, f"assigned to Train {train.address}, but not listed in its consist")
        for owner in owners:
            if train is not owner:
                field, actual, expected = self.assignment_reference(r, owner)
                if actual == expected:
                    # Matching bytes can still be unresolved when multiple trains
                    # claim the reference or the expected reference is itself unset.
                    message = (
                        f"assigned to Train {owner.address}, but engine's {field} is {actual!r} "
                        "and does not resolve to that train"
                    )
                else:
                    message = (
                        f"assigned to Train {owner.address}, but engine's {field} is incorrect; "
                        f"expected: {expected!r}; found: {actual!r}"
                    )
                self.report(r.label, message)
            self.check_unit(owner, r)

    @staticmethod
    def assignment_reference(engine: Record, train: Record) -> tuple[str, Any, Any]:
        """Compare raw references of the same kind from either validation direction."""
        if engine.address > 99:
            return "Train record number", engine.value("train_record_no"), train.record_no
        expected = train.value("pseudo_train_id") if train.address > 99 else train.address
        return "Train TMCC ID", engine.value("train_tmcc_id"), expected

    def check_unit(self, train: Record, engine: Record) -> None:
        """Compare the stored position/direction bits with the consist member flags."""
        component: ConsistComponent | None = next(
            (
                c
                for c in train.value("consist_comps") or ()
                if not c.is_accessory and not c.is_train_link and c.tmcc_id == engine.address
            ),
            None,
        )
        unit = engine.value("train_unit_4d" if engine.address > 99 else "train_unit")
        if component is not None and unit not in (None, 255) and unit != (component.flags & 7):
            self.report(
                engine.label,
                f"Train unit/orientation incorrect for Train {train.address}; expected:"
                f" {component.flags & 7}; found: {unit}",
            )

    def check_train(self, r: Record) -> None:
        """Validate consist structure, scoped member references, and reciprocal assignments."""
        components = r.value("consist_comps")
        if components is None:
            self.report(r.label, "consist configuration is unavailable", True)
            return
        if not components:
            self.report(r.label, "consist contains no engines")
            return
        if len(components) > 16:
            self.report(r.label, f"Consist member count incorrect; expected: at most 16; found: {len(components)}")
        engines = [c for c in components if not c.is_accessory and not c.is_train_link]
        if sum(c.is_head for c in engines) != 1:
            self.report(r.label, f"Head engine count incorrect; expected: 1; found: {sum(c.is_head for c in engines)}")
        if len(engines) > 1 and any(c.is_single for c in engines):
            self.report(r.label, "multi-engine consist contains a SINGLE unit assignment")
        if len(engines) > 1 and sum(c.is_tail for c in engines) != 1:
            self.report(r.label, f"Tail engine count incorrect; expected: 1; found: {sum(c.is_tail for c in engines)}")
        pid = r.value("pseudo_train_id")
        if r.address > 99:
            if pid not in (None, 255) and (not isinstance(pid, int) or not 100 <= pid <= 127):
                self.report(r.label, f"Invalid Pseudo-train ID; expected: 100 - 127 or 255; found: {pid!r}")
            if pid not in (None, 255) and len(self.pseudo[pid]) > 1:
                self.report(r.label, f"pseudo-train ID {pid} is shared by multiple 4D trains")
            if any(c.tmcc_id <= 99 for c in engines) and pid in (None, 255):
                self.report(r.label, "hybrid consist has no pseudo-train ID for its 2D engines")
        seen = set()
        for c in components:
            scope = CommandScope.ACC if c.is_accessory else CommandScope.ENGINE
            key = scope, c.tmcc_id, c.is_train_link
            if key in seen:
                self.report(r.label, f"duplicate consist member {scope.title} {c.tmcc_id}")
            seen.add(key)
            target = self.reference(r, scope, c.tmcc_id)
            if not isinstance(c.flags, int) or not 0 <= c.flags <= 255:
                self.report(r.label, f"Member {c.tmcc_id} flags incorrect; expected: 0 - 255; found: {c.flags!r}")
            if target is not None and c.rec_no is not None and c.rec_no != target.record_no:
                self.report(
                    r.label,
                    f"Member {c.tmcc_id} record number incorrect; expected: {target.record_no!r}; found: {c.rec_no!r}",
                )
            if target is not None and not c.is_accessory and not c.is_train_link:
                control_type = target.value("control_type")
                # The 2D consist protocol bit is not a reliable discriminator
                # in D4 records, including hybrid members. Check it only in 2D.
                if r.address <= 99 and control_type in (0, 1, 2) and c.is_tmcc2 != (control_type == 2):
                    expected = "Legacy" if control_type == 2 else "TMCC"
                    actual = "Legacy" if c.is_tmcc2 else "TMCC"
                    self.report(
                        r.label,
                        f"Engine {target.address} protocol flag incorrect; expected: {expected}; found: {actual}",
                    )
                if target.data is None:
                    self.report(
                        r.label, f"Engine {target.address} assignment cannot be checked without configuration", True
                    )
                elif self.assigned_train(target) is not r:
                    field, actual, expected = self.assignment_reference(target, r)
                    if actual == expected:
                        message = f"Engine {target.address}'s {field} is {actual!r} and does not resolve to this train"
                    else:
                        message = (
                            f"Engine {target.address}'s {field} is incorrect; expected: {expected!r}; found: {actual!r}"
                        )
                    self.report(r.label, message)
                self.check_unit(r, target)

    def check_route(self, root: Record) -> None:
        """Expand subroutes with a path-local cycle guard and accumulate switch positions."""
        positions = {}

        def visit(route, path):
            if route.address in path:
                self.report(root.label, f"subroute cycle: {' -> '.join(map(str, (*path, route.address)))}")
                return
            components = route.value("components")
            if components is None:
                self.report(root.label, f"Route {route.address} component configuration is unavailable", True)
                return
            if len(components) > 16:
                self.report(
                    root.label,
                    f"Route {route.address} component count incorrect; expected: at most 16; found: {len(components)}",
                )
            for c in components:
                try:
                    c.validate()
                except ValueError:
                    if not isinstance(c.tmcc_id, int) or isinstance(c.tmcc_id, bool) or not 1 <= c.tmcc_id <= 99:
                        self.report(
                            root.label,
                            f"Route {route.address} component TMCC ID incorrect; expected:"
                            f" 1 - 99; found: {c.tmcc_id!r}",
                        )
                    else:
                        self.report(
                            root.label,
                            f"Route {route.address} component flags incorrect; expected: 0 - 254; found: {c.flags!r}",
                        )
                    continue
                scope = CommandScope.ROUTE if c.is_route else CommandScope.SWITCH
                target = self.reference(root, scope, c.tmcc_id)
                if c.is_route and target is not None:
                    visit(target, (*path, route.address))
                elif c.is_switch:
                    if c.tmcc_id in positions and positions[c.tmcc_id] != c.is_thru:
                        self.report(
                            root.label, f"Switch {c.tmcc_id} has conflicting THRU/OUT settings after subroute expansion"
                        )
                    positions[c.tmcc_id] = c.is_thru

        visit(root, ())

    def check_links(self, scope: CommandScope, address: int | None) -> None:
        """Check membership in the actual scoped list without requiring alphabetical order.

        Record 100 supplies the real head. Never infer a head by sorting names:
        that could falsely report a valid object as missing. A visited set bounds
        traversal even when the Base contains a cycle. Single-object validation
        walks the same list but reports only the selected object's membership.
        """
        entries = {
            r.address: r
            for r in self.records.values()
            if r.scope == scope
            and not r.deleted
            and isinstance(r.address, int)
            and 1 <= r.address < 99
            and r.data is not None
            and r.configured
        }
        # Match reindex's inclusion rule: an unnamed record does not belong to
        # the named database index. Keep all loaded nodes available for walking
        # because an unnamed node can still occur between named members.
        targets = {key for key, r in entries.items() if isinstance(r.value("road_name"), str) and r.value("road_name")}
        for key in sorted(set(entries) - targets):
            if address is None or key == address:
                self.report(entries[key].label, "Road Name and/or Road Number not set")
        if address is not None:
            targets.intersection_update({address})
        if not targets:
            return
        if scope not in self.sentinels:
            self.report(scope.title, "no usable reply to read of linked-list header (100)", True)
            return
        _, current = self.sentinels[scope]
        visited = set()
        while isinstance(current, int) and current in entries and current not in visited:
            visited.add(current)
            current = entries[current].value("next_link")
        for missing in sorted(targets - visited):
            self.report(
                entries[missing].label, f"not found in the {scope.title.lower()} linked list starting at record 100"
            )

    @staticmethod
    def device_modes(device: PdiDevice) -> str:
        """Describe valid mode numbers for devices with mode-dependent coverage."""
        return {PdiDevice.ASC2: "0, 1, 2, or 3", PdiDevice.BPC2: "0, 1, 2, or 3", PdiDevice.STM2: "0 or 1"}.get(
            device, "a supported device mode"
        )

    @staticmethod
    def device_span(config: PdiDeviceConfig) -> tuple[CommandScope, int] | None:
        """Return the scope and address count defined by the device protocol mode."""
        device, mode = config.device, getattr(config, "mode", None)
        if device not in (PdiDevice.ASC2, PdiDevice.BPC2, PdiDevice.STM2):
            return CommandScope.IRDA if device == PdiDevice.IRDA else CommandScope.ACC, 1
        if not isinstance(mode, int) or isinstance(mode, bool):
            return None
        if device == PdiDevice.ASC2:
            return {
                0: (CommandScope.ACC, 8),
                1: (CommandScope.ACC, 1),
                2: (CommandScope.SWITCH, 4),
                3: (CommandScope.SWITCH, 4),
            }.get(mode)
        if device == PdiDevice.BPC2:
            return {
                0: (CommandScope.TRAIN, 8),
                1: (CommandScope.TRAIN, 1),
                2: (CommandScope.ACC, 8),
                3: (CommandScope.ACC, 1),
            }.get(mode)
        return {0: (CommandScope.SWITCH, 16), 1: (CommandScope.SWITCH, 8)}.get(mode)

    def check_lcs_state(self, r: Record) -> None:
        """Check deletion protection and configuration ownership of an LCS-backed state."""
        if r.deletable:
            self.report(r.label, "LCS-backed object is marked deletable")
        configs = self.coverage[r.scope, r.address]
        if not configs:
            if r.device == PdiDevice.IRDA:
                self.report(r.label, f"Sensor Track configuration for IRDA {r.parent_id} was not found")
            else:
                self.report(r.label, "associated LCS configuration record is missing or has an invalid mode")
        elif not any(c.device == r.device and c.tmcc_id == r.parent_id for c in configs):
            self.report(r.label, "LCS device type/parent disagrees with configuration coverage")
        if len(configs) > 1:
            self.report(r.label, "multiple LCS devices claim this scope/address")

    def run_devices(self, device: PdiDevice | None = None, address: int | None = None) -> list[Finding]:
        """Validate device modes, address spans, and every configured port state."""
        self.last_findings = []
        # Orphaned LCS states must be checked even when no configuration was registered.
        for r in self.records.values():
            if (
                r.lcs
                and not r.deleted
                and (device is None or r.device == device)
                and (address is None or r.parent_id == address)
            ):
                self.check_lcs_state(r)
        selected = [
            c
            for c in self.configs
            if (device is None or c.device == device) and (address is None or c.tmcc_id == address)
        ]
        if address is not None and not selected:
            self.report(
                f"{device.name if device is not None else 'LCS'} {address}", "LCS configuration record does not exist"
            )
        for c in selected:
            label = f"{c.device.name} {c.tmcc_id}"
            span = self.device_span(c)
            if span is None:
                self.report(
                    label,
                    f"Invalid or unavailable mode; expected:"
                    f" {self.device_modes(c.device)}; found: {getattr(c, 'mode', None)!r}",
                )
                continue
            scope, count = span
            if not 1 <= c.tmcc_id <= 99 or c.tmcc_id + count - 1 > 99:
                self.report(
                    label,
                    f"Configured address span incorrect; expected:"
                    f" within 1 - 99; found: {c.tmcc_id} - {c.tmcc_id + count - 1}",
                )
                continue
            payload: PdiReq | None = getattr(c, "config", None)
            if payload is None:
                self.report(label, "configuration payload is unavailable", True)
            elif payload.tmcc_id != c.tmcc_id or payload.scope != scope:
                self.report(label, "configuration payload identity/scope disagrees with device mode")
            for tmcc_id in range(c.tmcc_id, c.tmcc_id + count):
                r = self.records.get((scope, tmcc_id))
                if r is None or r.deleted:
                    self.report(label, f"missing active {scope.title} {tmcc_id} for configured port")
                elif not r.lcs:
                    self.report(label, f"{r.label} is not marked LCS-backed")
                else:
                    self.check_lcs_state(r)
            if self.verbose:
                log.info("%s: checked %s configured port(s)", label, count)
        return self.findings
