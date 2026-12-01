#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

"""Synthetic resync requests stay server-local and enable repairs only for that scan."""

from unittest.mock import Mock, patch
from typing import cast

import pytest

from src.pytrain.cli import pytrain as cli
from src.pytrain.comm.comm_buffer import CommBuffer, CommBufferProxy, CommBufferSingleton
from src.pytrain.comm.command_listener import CommandDispatcher
from src.pytrain.comm.enqueue_proxy_requests import EnqueueHandler, SENDING_STATE_REQUEST
from src.pytrain.protocol.command_req import CommandReq
from src.pytrain.protocol.constants import CommandScope
from src.pytrain.protocol.multibyte.dcds_command_req import VariableCommandReq
from src.pytrain.protocol.multibyte.multibyte_command_req import MultiByteReq
from src.pytrain.protocol.multibyte.multibyte_constants import (
    PyTrainCommandEnum,
    PyTrainCommandDef,
    TMCC2EngineCommandEnumEx,
    VariableCommandDef,
    TMCC2VariableEnum,
)
from src.pytrain.protocol.multibyte.pytrain_command_req import PyTrainCommandReq


def variable_packet(payload=b"\x01", command_id=0xFE00, address=1, train=False):
    """Build wire packets with independent checksums, including invalid semantic payloads."""
    prefix = bytes((0xFB, address * 2 + int(train)))
    packet = bytes((0xF9 if train else 0xF8, address * 2 + 1, 0x6F))
    for value in (len(payload), command_id & 255, command_id >> 8, *payload):
        packet += prefix + bytes((value,))
    packet += prefix
    return packet + MultiByteReq.checksum(packet)


@pytest.mark.parametrize("repair", [False, True])
@pytest.mark.parametrize("parser", [CommandReq, MultiByteReq, VariableCommandReq, PyTrainCommandReq])
def test_resync_roundtrip_uses_reserved_admin_id_and_existing_decoder(repair, parser):
    request = PyTrainCommandReq.create(PyTrainCommandEnum.RESYNC, data_bytes=int(repair))
    assert request.as_bytes == variable_packet(bytes((int(repair),)))
    decoded = parser.from_bytes(request.as_bytes)
    assert isinstance(decoded, PyTrainCommandReq)
    assert decoded.command is PyTrainCommandEnum.RESYNC
    assert decoded.command_id == 0xFE00
    assert bytes(decoded.data_bytes) == bytes((int(repair),))
    assert decoded.is_noop
    assert decoded.as_bytes == request.as_bytes
    for command in (TMCC2EngineCommandEnumEx.RAMP_CLAIM, TMCC2EngineCommandEnumEx.RAMP_RELEASE):
        definition = command.value
        assert isinstance(definition, VariableCommandDef)
        # PyCharm treats this enum-backed integer descriptor as a property object.
        bits = cast(object, definition.bits)
        assert isinstance(bits, int)
        assert 0xF100 <= bits <= 0xF1FF


@pytest.mark.parametrize("payload", [b"", b"\x02", b"\xff", b"\x01\x00"])
def test_decoder_rejects_missing_extra_or_unknown_options(payload):
    with pytest.raises(ValueError):
        CommandReq.from_bytes(variable_packet(payload))


@pytest.mark.parametrize(
    "packet", [variable_packet(command_id=0xFE01), variable_packet(address=2), variable_packet(train=True)]
)
def test_decoder_rejects_unknown_admin_commands_and_noncanonical_framing(packet):
    with pytest.raises(ValueError):
        CommandReq.from_bytes(packet)


def test_decoder_rejects_bad_checksum_and_transport_send():
    packet = variable_packet()
    with pytest.raises(ValueError):
        CommandReq.from_bytes(packet[:-1] + bytes((packet[-1] ^ 1,)))
    with pytest.raises(ValueError, match="state-update transport"):
        PyTrainCommandReq.create(PyTrainCommandEnum.RESYNC, data_bytes=1).send()


@pytest.mark.parametrize("data", [True, 2, -1, [256], [1, 0]])
def test_constructor_rejects_invalid_options(data):
    with pytest.raises(ValueError):
        PyTrainCommandReq.build(PyTrainCommandEnum.RESYNC, address=1, data_bytes=data)


@pytest.mark.parametrize("as_bytes", [False, True])
def test_hardware_enqueue_redirects_admin_requests_to_state_transport(as_bytes):
    buffer = Mock(spec=CommBufferSingleton)
    request = PyTrainCommandReq.create(PyTrainCommandEnum.RESYNC, data_bytes=1)
    command = request.as_bytes if as_bytes else request
    CommBufferSingleton.enqueue_command(buffer, command)
    buffer.update_state.assert_called_once_with(command)


@pytest.mark.parametrize("options", ["-repair", "server -repair", "-repair server"])
@pytest.mark.parametrize("server", [False, True])
def test_cli_repair_resync_runs_locally_unless_server_is_explicitly_selected(pytrain_startup, options, server):
    d = pytrain_startup
    pt = d.initialize(["-base", "192.0.2.30"] if server else ["-client"])
    d.roster.reset_mock()
    pt._handle_command("resync " + options)
    if server or "server" not in options.split():
        d.roster.assert_called_once_with(repair=True)
        pt.tmcc_buffer.update_state.assert_not_called()
    else:
        request = d.client_buffer.update_state.call_args.args[0]
        assert isinstance(request, PyTrainCommandReq)
        assert bytes(request.data_bytes) == b"\x01"
        d.roster.assert_not_called()
        d.client_buffer.enqueue_command.assert_not_called()


@pytest.mark.parametrize("options", ["-unknown", "-repair me", "-repair extra arguments"])
def test_invalid_resync_options_do_not_send_requests(pytrain_startup, options, caplog):
    d = pytrain_startup
    pt = d.initialize(["-client"])
    pt._handle_command("resync " + options)
    d.client_buffer.update_state.assert_not_called()
    d.client_buffer.enqueue_command.assert_not_called()
    assert caplog.records


# The fake server uses private CLI state to exercise the real transport and roster entry point.
# noinspection PyProtectedMember
@pytest.fixture
def server_context(bare_pytrain, monkeypatch):
    server = bare_pytrain
    server._tmcc_buffer = Mock(spec=CommBufferSingleton)
    server._echo = False
    server._state_store = Mock(spec=cli.ComponentStateStore)
    server._state_store.get_state.return_value = None
    server._pdi_buffer = Mock(spec=cli.PdiListener)
    server._pdi_state_store = Mock(spec=cli.PdiStateStore)
    server._dispatcher = Mock(spec=CommandDispatcher)
    server._force_sync = server._no_d4 = server._no_wait = server._repair = False
    server._base_addr = "192.0.2.30"
    factory = Mock()
    # Replace the imported factory at its runtime lookup; keep the existence check.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(cli, "StartupState", factory)
    dispatcher = Mock(spec=CommandDispatcher)
    monkeypatch.setattr(CommandDispatcher, "get", lambda: dispatcher)

    def publish(scope, request):
        assert scope is CommandScope.SYNC
        server(request)

    dispatcher.publish.side_effect = publish
    return server, factory, dispatcher


# Observe the server's private repair setting to verify the override is not persistent.
# noinspection PyProtectedMember
@pytest.mark.parametrize("repair", [False, True])
def test_client_state_transport_decodes_on_server_and_reaches_startup_with_override(server_context, repair):
    server, factory, dispatcher = server_context
    client = Mock(spec=CommBufferProxy)
    CommBufferProxy.update_state(client, PyTrainCommandReq.create(PyTrainCommandEnum.RESYNC, data_bytes=int(repair)))
    packet = client.enqueue_command.call_args.args[0]
    assert packet == SENDING_STATE_REQUEST + variable_packet(bytes((int(repair),)))
    handler = object.__new__(EnqueueHandler)
    handler.request = Mock()
    handler.request.recv.side_effect = [packet, b""]
    handler.client_address = ("192.0.2.20", 12345)
    buffer = Mock(spec=CommBufferSingleton)
    buffer.update_state.side_effect = lambda data: CommBufferSingleton.update_state(buffer, data)
    proxy = Mock()
    handler.server = Mock(ack=b"ack", dispatcher=dispatcher, enqueue_proxy=proxy)
    # The receiver uses the same existing singleton accessor as ordinary state updates.
    with patch.object(CommBuffer, "get", return_value=buffer):
        handler.handle()
    assert factory.call_args.kwargs["repair"] is repair
    assert server._repair is False
    dispatcher.publish.assert_called_once()
    dispatcher.offer.assert_not_called()
    dispatcher.update_client_state.assert_not_called()
    dispatcher.update_base_state.assert_not_called()
    proxy.enqueue_request.assert_not_called()
    buffer.enqueue_command.assert_not_called()


# Model the live startup thread through the same private field used by resync.
# noinspection PyProtectedMember
def test_overlapping_resync_is_rejected_without_starting_another_scan(server_context, caplog):
    server, factory, _dispatcher = server_context
    server._startup_state = Mock()
    server._startup_state.is_alive.return_value = True
    server._get_system_state(repair=True)
    factory.assert_not_called()
    assert "already in progress" in caplog.text


# Clients subscribe to SYNC too; the request's policy determines local execution.
# noinspection PyProtectedMember
def test_client_executes_resync_when_its_command_policy_allows_it(pytrain_startup):
    d = pytrain_startup
    client = d.initialize(["-client"])
    client._command_processor_available.set()
    client(PyTrainCommandReq.create(PyTrainCommandEnum.RESYNC, data_bytes=1))
    d.roster.assert_called_once_with(repair=True)
    d.thread.assert_not_called()


@pytest.mark.parametrize("multiple_bytes", [False, True])
def test_envelope_accepts_new_command_definitions_without_command_specific_changes(monkeypatch, multiple_bytes):
    from src.pytrain.protocol.multibyte import dcds_command_req as decoder_module
    from src.pytrain.protocol.multibyte import pytrain_command_req as envelope_module

    class FutureAdminCommands(TMCC2VariableEnum):
        LEVEL = PyTrainCommandDef(0xFE01, 1, d_max=7)
        PAYLOAD = PyTrainCommandDef(0xFE02, 3, server_only=False)

    # Simulate extending the declarations; patch their imported runtime lookups.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(decoder_module, "PyTrainCommandEnum", FutureAdminCommands)
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(envelope_module, "PyTrainCommandEnum", FutureAdminCommands)
    definition = FutureAdminCommands.PAYLOAD if multiple_bytes else FutureAdminCommands.LEVEL
    payload = b"\x01\x80\xff" if multiple_bytes else b"\x07"
    # The runtime enum has deliberately been replaced with the future declarations above.
    command = cast(PyTrainCommandEnum, cast(object, definition))
    request = PyTrainCommandReq.create(command, payload)
    decoded = CommandReq.from_bytes(request.as_bytes)
    assert isinstance(decoded, PyTrainCommandReq)
    assert decoded.command is definition
    assert decoded.server_only is not multiple_bytes
    assert decoded.can_execute(is_server=False) is multiple_bytes
    assert decoded.can_execute(is_server=True)
    assert bytes(decoded.data_bytes) == payload
    with pytest.raises(ValueError):
        PyTrainCommandReq.create(command, payload + b"\x00")
    if not multiple_bytes:
        with pytest.raises(ValueError):
            PyTrainCommandReq.create(command, 8)


def test_synthetic_action_is_registered_and_uses_its_declared_default():
    action = cli.PyTrain._admin_enum("resync_repair")
    assert action is PyTrainCommandEnum.RESYNC
    assert cli.ACTION_TO_ADMIN_COMMAND_MAP[action] == "resync_repair"
    assert cli.PyTrain._command_parser().parse_args(["-resync_repair"]).command == "resync_repair"
    request = PyTrainCommandReq.create(PyTrainCommandEnum.RESYNC)
    assert bytes(request.data_bytes) == b"\x01"


@pytest.mark.parametrize("server", [False, True])
def test_registered_repair_alias_uses_synthetic_routing(pytrain_startup, server):
    d = pytrain_startup
    pt = d.initialize(["-base", "192.0.2.30"] if server else ["-client"])
    d.roster.reset_mock()
    pt._handle_command("resync_repair")
    d.roster.assert_called_once_with(repair=True)
    pt.tmcc_buffer.update_state.assert_not_called()
    pt.tmcc_buffer.enqueue_command.assert_not_called()


# Temporary metadata changes exercise the generic policy gate, not an alternate request class.
# noinspection PyProtectedMember
@pytest.mark.parametrize("received", [False, True])
def test_client_forwards_server_only_actions_and_rejects_local_execution(
    pytrain_startup, monkeypatch, caplog, received
):
    definition = PyTrainCommandEnum.RESYNC.value
    assert isinstance(definition, PyTrainCommandDef)
    monkeypatch.setattr(definition, "_server_only", True)
    d = pytrain_startup
    pt = d.initialize(["-client"])
    request = PyTrainCommandReq.create(PyTrainCommandEnum.RESYNC)
    assert request.server_only and not request.can_execute(is_server=False)
    if received:
        pt._command_processor_available.set()
        pt(request)
        assert "requires server execution" in caplog.text
        d.client_buffer.update_state.assert_not_called()
    else:
        pt._handle_command("resync_repair")
        d.client_buffer.update_state.assert_called_once()
    d.roster.assert_not_called()


# Construct the client CLI without network I/O to inspect the real resync entry point.
# noinspection PyProtectedMember
@pytest.mark.parametrize("startup", [False, True])
def test_client_scan_uses_local_pdi_listener_and_normal_proxy(bare_pytrain, monkeypatch, startup):
    pt = bare_pytrain
    pt._tmcc_buffer = Mock(spec=CommBufferProxy)
    pt._tmcc_buffer.base3_address = "192.0.2.30"
    pt._pdi_buffer = None
    pt._state_store = Mock(spec=cli.ComponentStateStore)
    pt._state_store.get_state.return_value = None
    pt._pdi_state_store = Mock(spec=cli.PdiStateStore)
    pt._dispatcher = Mock(spec=CommandDispatcher)
    pt._force_sync = pt._no_d4 = pt._repair = False
    pt._no_wait = True
    pt._base_addr = None
    listener = Mock(spec=cli.PdiListener)
    monkeypatch.setattr(cli.PdiListener, "get", lambda: listener)
    factory = Mock()
    # Replace the imported worker factory at its runtime lookup; retain the existence check.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(cli, "StartupState", factory)
    pt._get_system_state(is_startup=startup, repair=True)
    assert factory.call_args.args[0] is listener
    assert factory.call_args.kwargs["request_sender"] is pt._tmcc_buffer
    assert factory.call_args.kwargs["repair"] is not startup
    pt._tmcc_buffer.update_state.assert_not_called()
    pt._tmcc_buffer.enqueue_command.assert_not_called()


@pytest.mark.parametrize("action", ["count", "first"])
def test_server_forwards_addressless_discovery_replies_without_component_publication(action):
    from src.pytrain.pdi.constants import D4Action, PdiCommand
    from src.pytrain.pdi.d4_req import D4Req
    from src.pytrain.pdi.pdi_listener import PdiDispatcher

    command = PdiCommand.D4_ENGINE
    if action == "count":
        reply = D4Req(D4Req(0, command, D4Action.COUNT, count=0).as_bytes)
    else:
        reply = D4Req(D4Req(65535, command, D4Action.FIRST_REC).as_bytes)
    dispatcher = Mock(spec=PdiDispatcher)
    dispatcher.is_broadcasts_enabled = False
    dispatcher.is_server = True
    # Call only the real dispatch method; topic publication is captured to avoid singleton threads.
    # noinspection PyProtectedMember
    PdiDispatcher._dispatch_request(dispatcher, reply)
    dispatcher.update_client_state.assert_called_once_with(reply)
    dispatcher._publish_request_topics.assert_called_once_with(reply, False)
