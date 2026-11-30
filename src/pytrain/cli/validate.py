#!/usr/bin/env python3
#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

"""Validate state and Base 3 configuration without sending control or update commands."""

from __future__ import annotations

import logging
import sys
from argparse import ArgumentParser
from collections.abc import Sequence
from typing import TYPE_CHECKING
from threading import Condition

from ..db.validation import DEVICES, SCOPES, Finding, Record, StateValidator
from ..pdi.base_req import BaseReq
from ..pdi.constants import PdiCommand
from ..pdi.pdi_state_store import PdiStateStore
from ..pdi.pdi_device import PdiDevice
from ..protocol.command_base import CommandBase
from ..protocol.constants import DEFAULT_BAUDRATE, DEFAULT_PORT, CommandScope
from ..utils.argument_parser import PyTrainArgumentParser, UniqueChoice
from . import CliBase

if TYPE_CHECKING:
    from ..db.component_state_store import ComponentStateStore

log = logging.getLogger(__name__)
SCOPE_NAMES = {
    "engine": CommandScope.ENGINE,
    "train": CommandScope.TRAIN,
    "switch": CommandScope.SWITCH,
    "accessory": CommandScope.ACC,
    "route": CommandScope.ROUTE,
}
DEVICE_NAMES = {d.name.lower(): d for d in DEVICES}


class ValidateCmd(CommandBase):
    """A CommandBase operation whose only outbound requests are sentinel reads."""

    def __init__(self, cli: ValidateCli) -> None:
        self._cli = cli
        self._cv = Condition()
        self._pending: set[CommandScope] = set()
        self._sentinels: dict[CommandScope, tuple[int, int]] = {}
        self.findings: list[Finding] = []
        super().__init__(
            None,
            None,
            1,
            scope=cli.scope,
            server=getattr(cli.args, "server", None),
            client=getattr(cli.args, "client", False),
            base=getattr(cli.args, "base", None),
        )

    def receive(self, message: object) -> None:
        """Collect only pending BASE_MEMORY sentinel replies from scoped topics."""
        response = message
        if (
            not isinstance(response, BaseReq)
            or response.pdi_command != PdiCommand.BASE_MEMORY
            or response.tmcc_id != 100
        ):
            return
        with self._cv:
            if response.scope in self._pending:
                previous, following = response.reverse_link, response.forward_link
                if response.status in (None, 0) and isinstance(previous, int) and isinstance(following, int):
                    self._sentinels[response.scope] = (previous, following)
                self._pending.remove(response.scope)
                self._cv.notify_all()

    def read_sentinels(self, scopes: Sequence[CommandScope], timeout: float = 15) -> None:
        """Read record 100 for each scope, waiting at most timeout seconds in total.

        These reads supply the list header omitted from normal state enumeration.
        Missing/failed replies remain unavailable evidence. Subscriptions are always
        removed, including after a dispatch failure; no repair is attempted.
        """
        pytrain = self.pytrain
        if pytrain is None:
            return
        listener, dispatcher = pytrain.pdi_listener, pytrain.pdi_dispatcher
        if listener is None or dispatcher is None:
            return
        subscribed = []
        self._sentinels = {}
        with self._cv:
            self._pending = set(scopes)
        try:
            for scope in scopes:
                listener.subscribe(self.receive, scope, 100)
                subscribed.append(scope)
                # Default BASE_MEMORY flags request a read; never construct a configuration update.
                dispatcher.enqueue_command(BaseReq(100, PdiCommand.BASE_MEMORY, scope=scope))
            with self._cv:
                self._cv.wait_for(lambda: not self._pending, timeout=timeout)
        finally:
            for scope in subscribed:
                listener.unsubscribe(self.receive, scope, 100)

    def send(
        self,
        repeat=None,
        delay=None,
        duration=None,
        interval=None,
        shutdown=False,
        baudrate=DEFAULT_BAUDRATE,
        port=DEFAULT_PORT,
        server=None,
    ):
        # Standalone initialization is asynchronous, as it is for reindex/cache.
        # Interactive commands can be retried after the existing session synchronizes.
        if not self.is_daemon:
            self.wait_for_sync()
        if not self.is_synchronized():
            message = "state synchronization is incomplete; retry after synchronization"
            self.findings = [Finding("Validation", message, inconclusive=True)]
            log.warning("Validation is inconclusive: %s", message)
            return
        pytrain = self.pytrain
        store = pytrain.store if pytrain is not None else None
        if store is None:
            message = "state store is unavailable"
            self.findings = [Finding("Validation", message, inconclusive=True)]
            log.warning("Validation is inconclusive: %s", message)
            return
        records = self.capture_store(store)
        configs = (
            [config for device in DEVICES for config in PdiStateStore.get().get_all(device)]
            if PdiStateStore.is_built()
            else []
        )
        scope, device, address = self._cli.scope, self._cli.device, self._cli.tmcc_id
        scopes = [
            s
            for s in SCOPE_NAMES.values()
            if (scope is None or scope == s)
            and device is None
            and not self._cli.is_lcs_only
            and any(
                r.scope == s
                and not r.deleted
                and isinstance(r.address, int)
                and 1 <= r.address < 99
                and r.configured
                and (address is None or r.address == address)
                and r.value("road_name")
                for r in records
            )
        ]
        try:
            self.read_sentinels(scopes)
        except (OSError, RuntimeError) as exc:
            log.warning("Validation sentinel reads are inconclusive: %s", exc)
        validator = StateValidator(records, configs, self._sentinels, self._cli.is_verbose)
        if device is None and not self._cli.is_lcs_only:
            for selected_scope in SCOPES if scope is None else (scope,):
                validator.run(selected_scope, address)
                label = selected_scope.title if address is None else f"{selected_scope.title} {address}"
                self.report_result(label, validator.last_findings)
        if scope is None:
            for selected_device in DEVICES if device is None else (device,):
                validator.run_devices(selected_device, address)
                label = selected_device.name if address is None else f"{selected_device.name} {address}"
                self.report_result(label, validator.last_findings)
        self.findings = validator.findings
        if self._cli.is_verbose:
            errors = sum(not f.inconclusive for f in self.findings)
            log.info("Validation complete: %s issue(s), %s inconclusive check(s)", errors, len(self.findings) - errors)

    @staticmethod
    def report_result(label: str, findings: Sequence[Finding]) -> None:
        """Confirm error-free targets while explicitly preserving incomplete evidence."""
        if any(not finding.inconclusive for finding in findings):
            return
        incomplete = sum(finding.inconclusive for finding in findings)
        if incomplete:
            log.info("%s: no validation errors found; %s inconclusive check(s)", label, incomplete)
        else:
            log.info("%s: no validation errors found", label)

    @staticmethod
    def capture_store(store: ComponentStateStore) -> list[Record]:
        """Snapshot canonical records and orphaned keys using noncreating lookups."""
        records = []
        # addresses() is safe here because scopes() limits us to existing mappings.
        # Skip legitimate aliases only when the canonical key points to the same state.
        for scope in store.scopes().intersection(SCOPES):
            for address in sorted(store.addresses(scope)):
                state = store.query(scope, address)
                if state is None or isinstance(state, list):
                    continue
                if address != state.address and store.query(scope, state.address) is state:
                    continue
                records.append(Record.capture(state, scope, address))
        return records

    def _build_command(self) -> None:
        return None

    def _command_prefix(self) -> None:
        return None

    def _encode_address(self, command_op: int) -> None:
        return None


class ValidateCli(CliBase):
    """Parse standalone or interactive targets and execute the same ValidateCmd."""

    _command: ValidateCmd

    @classmethod
    def command_parser(cls) -> ArgumentParser:
        parser = PyTrainArgumentParser(add_help=False)
        parser.add_argument(
            "scope",
            nargs="?",
            type=UniqueChoice([*SCOPE_NAMES, "lcs", *DEVICE_NAMES]),
            help="Object scope or LCS device type; omit to validate all objects",
        )
        parser.add_argument("tmcc_id", nargs="?", type=int, help="Validate one object in the specified scope")
        parser.add_argument(
            "-verbose", "--verbose", action="store_true", help="Show checked objects and undefined fields"
        )
        return PyTrainArgumentParser(
            "Validate state and Base 3 configuration (read-only)", parents=[parser, cls.cli_parser()]
        )

    def __init__(
        self, arg_parser: ArgumentParser | None = None, cmd_line: list[str] | None = None, do_fire: bool = True
    ) -> None:
        super().__init__(arg_parser, cmd_line, do_fire)
        name = self._args.scope
        self._scope = SCOPE_NAMES.get(name)
        self._device = DEVICE_NAMES.get(name)
        if self._args.tmcc_id is not None:
            if name in (None, "lcs"):
                raise ValueError("An object scope or specific LCS device type is required with a TMCC ID")
            limit = 9999 if self.scope in (CommandScope.ENGINE, CommandScope.TRAIN) else 99
            if not 1 <= self._args.tmcc_id <= limit:
                raise ValueError(f"TMCC ID must be between 1 and {limit}")
        command = ValidateCmd(self)
        self._command = command
        if self.do_fire:
            command.fire(baudrate=self._baudrate, port=self._port, server=self._server)

    @property
    def command(self) -> ValidateCmd:
        """Expose the validation operation and its structured findings to callers."""
        return self._command

    @property
    def scope(self) -> CommandScope | None:
        return self._scope

    @property
    def is_lcs_only(self) -> bool:
        return self._args.scope == "lcs"

    @property
    def device(self) -> PdiDevice | None:
        return self._device

    @property
    def tmcc_id(self) -> int | None:
        return self._args.tmcc_id

    @property
    def is_verbose(self) -> bool:
        return self._args.verbose


def main(args: list[str] | None = None) -> int:
    """Console entry point; findings are logged and do not trigger configuration writes."""
    from ..utils.logging_manager import LoggingManager

    if not LoggingManager.initialize():
        raise RuntimeError("Failed to initialize PyTrain logging")
    ValidateCli(cmd_line=sys.argv[1:] if args is None else args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
