#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

"""Standalone and interactive validation share the read-only CommandBase operation."""

from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock, create_autospec

import pytest

from src.pytrain.cli.pytrain import PyTrain
from src.pytrain.cli.validate import ValidateCli, ValidateCmd
from src.pytrain.db.comp_data import EngineData, SwitchData
from src.pytrain.db.component_state import ComponentState
from src.pytrain.db.validation import Record
from src.pytrain.pdi.base_req import BaseReq
from src.pytrain.pdi.constants import IrdaAction, PdiCommand
from src.pytrain.pdi.pdi_device import IrdaDeviceConfig, PdiDevice
from src.pytrain.pdi.irda_req import IrdaReq
from src.pytrain.pdi.pdi_state_store import PdiStateStore
from src.pytrain.pdi.pdi_req import PdiReq
from src.pytrain.protocol.constants import CommandScope


@pytest.fixture
def runtime(monkeypatch):
    store = Mock()
    store.scopes.return_value = set()
    pt = SimpleNamespace(store=store, is_synchronized=lambda: True, pdi_listener=Mock(), pdi_dispatcher=Mock())
    monkeypatch.setattr(PyTrain, "current", classmethod(lambda cls, **_kwargs: pt))
    return pt


@pytest.mark.parametrize(
    "tokens,scope,device,address",
    [
        ([], None, None, None),
        (["engine"], CommandScope.ENGINE, None, None),
        (["eng", "2000"], CommandScope.ENGINE, None, 2000),
        (["train", "550"], CommandScope.TRAIN, None, 550),
        (["accessory", "7"], CommandScope.ACC, None, 7),
        (["asc2", "10"], None, PdiDevice.ASC2, 10),
        (["lcs"], None, None, None),
    ],
)
@pytest.mark.usefixtures("runtime")
def test_cli_selects_all_scope_or_one_object(tokens, scope, device, address):
    cli = ValidateCli(cmd_line=tokens, do_fire=False)
    assert isinstance(cli.command, ValidateCmd)
    assert cli.scope == scope
    assert cli.device == device
    assert cli.tmcc_id == address


@pytest.mark.parametrize("tokens", (["engine", "0"], ["engine", "10000"], ["switch", "100"], ["lcs", "10"]))
@pytest.mark.usefixtures("runtime")
def test_invalid_target_is_rejected_before_starting_a_command(tokens):
    with pytest.raises(ValueError):
        ValidateCli(cmd_line=tokens, do_fire=False)


def test_interactive_dispatch_registers_validation():
    # Inspect the private parser because it is the interactive command registry.
    # noinspection PyProtectedMember
    args = PyTrain._command_parser().parse_args(["-validate"])
    assert args.command is ValidateCli


def test_command_does_not_send_anything_when_no_sentinels_are_needed(runtime):
    cli = ValidateCli(cmd_line=[], do_fire=False)
    cli.command.send()
    runtime.pdi_dispatcher.enqueue_command.assert_not_called()


def test_lcs_selection_does_not_validate_unrelated_state(runtime, caplog):
    cli = ValidateCli(cmd_line=["lcs"], do_fire=False)
    cli.command.send()
    assert not cli.command.findings
    runtime.pdi_dispatcher.enqueue_command.assert_not_called()
    assert "configuration is unavailable" not in caplog.text


def test_incomplete_sync_is_reported_without_querying_or_sending(runtime, caplog):
    runtime.is_synchronized = lambda: False
    cli = ValidateCli(cmd_line=[], do_fire=False)
    cli.command.send()
    assert "synchronization is incomplete" in caplog.text
    runtime.store.scopes.assert_not_called()
    runtime.pdi_dispatcher.enqueue_command.assert_not_called()


def test_sentinel_reads_are_scoped_and_subscriptions_are_cleaned_up(runtime):
    cli = ValidateCli(cmd_line=["switch"], do_fire=False)
    cmd = cli.command
    cmd.read_sentinels([CommandScope.SWITCH], timeout=0)
    request = runtime.pdi_dispatcher.enqueue_command.call_args.args[0]
    assert isinstance(request, BaseReq)
    assert request.pdi_command == PdiCommand.BASE_MEMORY
    assert request.tmcc_id == 100
    assert request.scope == CommandScope.SWITCH
    assert request.flags == 2
    runtime.pdi_listener.subscribe.assert_called_once_with(cmd.receive, CommandScope.SWITCH, 100)
    runtime.pdi_listener.unsubscribe.assert_called_once_with(cmd.receive, CommandScope.SWITCH, 100)


def test_sentinel_subscription_is_cleaned_up_after_dispatch_failure(runtime):
    cli = ValidateCli(cmd_line=["switch"], do_fire=False)
    runtime.pdi_dispatcher.enqueue_command.side_effect = OSError("offline")
    with pytest.raises(OSError, match="offline"):
        cli.command.read_sentinels([CommandScope.SWITCH], timeout=0)
    runtime.pdi_listener.unsubscribe.assert_called_once_with(cli.command.receive, CommandScope.SWITCH, 100)


def test_capture_detaches_configuration_without_changing_live_state():
    data = SwitchData(None, 5)
    state = SimpleNamespace(
        synchronizer=RLock(),
        scope=CommandScope.SWITCH,
        address=5,
        comp_data=data,
        is_deleted=False,
        is_deletable=True,
        is_lcs=False,
    )
    typed_state = create_autospec(ComponentState, instance=True)
    for name, value in vars(state).items():
        setattr(typed_state, name, value)
    snapshot = Record.capture(typed_state)
    data.road_name = "Changed"
    assert snapshot.value("road_name") is None
    assert state.comp_data is data


def test_command_reports_invalid_raw_configuration_without_mutating_store(runtime, caplog):
    data = EngineData(None, 12)
    data.speed = 200
    state = SimpleNamespace(
        synchronizer=RLock(),
        scope=CommandScope.ENGINE,
        address=12,
        comp_data=data,
        is_deleted=False,
        is_deletable=True,
        is_lcs=False,
        is_comp_data_empty=False,
    )
    runtime.store.scopes.return_value = {CommandScope.ENGINE}
    runtime.store.addresses.return_value = {12}
    runtime.store.query.return_value = state
    cli = ValidateCli(cmd_line=["engine", "12"], do_fire=False)
    cli.command.send()
    assert any(
        "Speed incorrect; expected: 0 - 199 or 255 (undefined); found: 200" in finding.message
        for finding in cli.command.findings
    )
    assert "no validation errors found" not in caplog.text
    assert data.speed == 200
    runtime.store.get_state.assert_not_called()
    runtime.pdi_dispatcher.enqueue_command.assert_not_called()
    assert "Speed incorrect; expected: 0 - 199 or 255 (undefined); found: 200" in caplog.text


def test_snapshot_skips_road_number_alias_but_keeps_orphaned_index(runtime):
    data = SwitchData(None, 5)
    state = SimpleNamespace(
        synchronizer=RLock(),
        scope=CommandScope.SWITCH,
        address=5,
        comp_data=data,
        is_deleted=False,
        is_deletable=True,
        is_lcs=False,
    )
    entries = {5: state, 1234: state}
    runtime.store.scopes.return_value = {CommandScope.SWITCH}
    runtime.store.addresses.side_effect = lambda _scope: set(entries)
    runtime.store.query.side_effect = lambda _scope, address: entries.get(address)
    snapshots = ValidateCmd.capture_store(runtime.store)
    assert len(snapshots) == 1
    assert snapshots[0].store_address == 5
    del entries[5]
    snapshots = ValidateCmd.capture_store(runtime.store)
    assert len(snapshots) == 1
    assert snapshots[0].store_address == 1234


def test_single_engine_receives_header_reply_without_timeout(runtime, caplog):
    caplog.set_level("INFO")
    data = EngineData(None, 74)
    data.road_name, data.road_name_len = "Alpha", 5
    data.prev_link, data.next_link = 100, 101
    state = create_autospec(ComponentState, instance=True)
    state.synchronizer, state.scope, state.address = RLock(), CommandScope.ENGINE, 74
    state.comp_data, state.is_comp_data_empty = data, False
    state.is_deleted, state.is_deletable, state.is_lcs = False, True, False
    runtime.store.scopes.return_value = {CommandScope.ENGINE}
    runtime.store.addresses.return_value = {74}
    runtime.store.query.return_value = state
    cli = ValidateCli(cmd_line=["engine", "74"], do_fire=False)
    header = bytearray(b"\xff" * 192)
    header[:3] = bytes((101, 74, 4))
    reply = BaseReq(100, PdiCommand.BASE_MEMORY, scope=CommandScope.ENGINE, data_bytes=bytes(header))
    runtime.pdi_dispatcher.enqueue_command.side_effect = lambda _request: cli.command.receive(
        PdiReq.from_bytes(reply.as_bytes)
    )

    cli.command.send()

    assert cli.command.findings == []
    runtime.pdi_dispatcher.enqueue_command.assert_called_once()
    assert data.prev_link == 100
    assert data.next_link == 101

    assert "Engine 74: no validation errors found" in caplog.text


@pytest.mark.parametrize("scope,label", [("engine", "Engine"), ("route", "Route"), ("asc2", "ASC2")])
@pytest.mark.usefixtures("runtime")
def test_empty_scope_reports_no_validation_errors_without_verbose(caplog, scope, label):
    caplog.set_level("INFO")
    cli = ValidateCli(cmd_line=[scope], do_fire=False)
    cli.command.send()
    assert f"{label}: no validation errors found" in caplog.text
    assert cli.command.findings == []


@pytest.mark.parametrize("tokens,label", [(["engine"], "Engine"), (["engine", "74"], "Engine 74")])
@pytest.mark.usefixtures("runtime")
def test_inconclusive_target_confirmation_explicitly_counts_incomplete_checks(monkeypatch, caplog, tokens, label):
    caplog.set_level("INFO")
    monkeypatch.setattr(ValidateCmd, "capture_store", Mock(return_value=[Record(CommandScope.ENGINE, 74, None)]))
    cli = ValidateCli(cmd_line=tokens, do_fire=False)
    cli.command.send()
    assert f"{label}: no validation errors found; 1 inconclusive check(s)" in caplog.text
    assert len(cli.command.findings) == 1
    assert cli.command.findings[0].inconclusive


@pytest.mark.parametrize("tokens", [["engine", "74"], ["asc2", "10"]])
@pytest.mark.usefixtures("runtime")
def test_missing_target_does_not_receive_a_success_message(caplog, tokens):
    caplog.set_level("INFO")
    cli = ValidateCli(cmd_line=tokens, do_fire=False)
    cli.command.send()
    assert cli.command.findings
    assert "no validation errors found" not in caplog.text


@pytest.mark.usefixtures("runtime")
def test_full_validation_reports_clean_scopes_but_does_not_hide_repeated_device_errors(monkeypatch, caplog):
    caplog.set_level("INFO")
    state = Record(CommandScope.SWITCH, 10, None, device=PdiDevice.ASC2, parent_id=10, lcs=True)
    monkeypatch.setattr(ValidateCmd, "capture_store", Mock(return_value=[state]))
    cli = ValidateCli(cmd_line=[], do_fire=False)
    cli.command.send()
    assert "Route: no validation errors found" in caplog.text
    assert "Switch: no validation errors found" not in caplog.text
    assert "ASC2: no validation errors found" not in caplog.text
    assert caplog.text.count("LCS-backed object is marked deletable") == 1


# The protocol acronym must match the CLI device label.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("tokens,label", [(["irda"], "IRDA"), (["irda", "50"], "IRDA 50")])
def test_valid_lcs_device_reports_no_validation_errors(runtime, monkeypatch, caplog, tokens, label):
    caplog.set_level("INFO")
    state = Record(CommandScope.IRDA, 50, None, deletable=False, device=PdiDevice.IRDA, parent_id=50, lcs=True)
    config = IrdaDeviceConfig(IrdaReq(50, PdiCommand.IRDA_RX, IrdaAction.CONFIG))
    configs = Mock()
    configs.get_all.side_effect = lambda device: [config] if device == PdiDevice.IRDA else []
    monkeypatch.setattr(PdiStateStore, "is_built", Mock(return_value=True))
    monkeypatch.setattr(PdiStateStore, "get", Mock(return_value=configs))
    monkeypatch.setattr(ValidateCmd, "capture_store", Mock(return_value=[state]))
    cli = ValidateCli(cmd_line=tokens, do_fire=False)
    cli.command.send()
    assert cli.command.findings == []
    assert f"{label}: no validation errors found" in caplog.text
    runtime.pdi_dispatcher.enqueue_command.assert_not_called()
