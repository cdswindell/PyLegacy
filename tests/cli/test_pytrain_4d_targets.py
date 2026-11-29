"""Interactive commands reject unknown 4D targets before sending any sequence."""

from unittest.mock import Mock

import pytest

from src.pytrain.cli import pytrain as module
from src.pytrain.db.engine_state import EngineState, TrainState
from src.pytrain.protocol.constants import CommandScope
from src.pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum


# Build only the parser and local store; no transport or background worker may start.
# noinspection PyProtectedMember
@pytest.fixture
def cli_targets(bare_pytrain, monkeypatch):
    monkeypatch.setattr(module.PyTrain, "_current", bare_pytrain)
    monkeypatch.setattr(module.ComponentStateStore, "_instance", None)
    monkeypatch.setattr(module.CommBuffer, "is_server", staticmethod(lambda: False))
    monkeypatch.setattr(module.ComponentStateStore, "is_state_synchronized", classmethod(lambda cls: False))
    bare_pytrain._state_store = module.ComponentStateStore.build()
    monkeypatch.setattr(module.Thread, "start", Mock(side_effect=AssertionError("Unexpected thread")))
    monkeypatch.setattr(module.CommBuffer, "build", Mock(side_effect=AssertionError("Unexpected transport")))
    sent = Mock()
    # EngineCli inherits send; keep the patch's existence check.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(module.EngineCli, "send", sent)
    return bare_pytrain, sent


# Represent database discovery and stale snapshots without hardware or worker threads.
# noinspection PyProtectedMember
def record_for(scope, address=450, invalid=None):
    state = TrainState() if scope is CommandScope.TRAIN else EngineState()
    state.initialize(scope, address)
    state._address = address
    state._empty = False
    state._is_d4 = True
    state._d4_rec_no = 0
    if invalid == "placeholder":
        state._d4_rec_no = None
    elif invalid == "empty":
        state._empty = True
    elif invalid == "deleted":
        state._deleted = True
    elif invalid == "bad_record":
        state._d4_rec_no = 0xFFFF
    elif invalid == "alias":
        state._address = 451
    module.ComponentStateStore.set_state(scope, address, state)
    return state


# Call the interactive entry point without starting PyTrain's input loop.
# noinspection PyProtectedMember
@pytest.mark.parametrize("verb,scope", [("en", CommandScope.ENGINE), ("tr", CommandScope.TRAIN)])
@pytest.mark.parametrize("operation", ["sp 5", "sp 5 -i", "-b"])
@pytest.mark.parametrize("invalid", ["missing", "placeholder", "empty", "deleted", "bad_record", "alias"])
def test_invalid_4d_target_is_reported_and_never_sent(cli_targets, caplog, verb, scope, operation, invalid):
    host, sent = cli_targets
    if invalid != "missing":
        record_for(scope, invalid=invalid)

    host._handle_command(f"{verb} 450 {operation}")

    sent.assert_not_called()
    assert f"{scope.label} TMCC ID 450 not found" in caplog.text
    if invalid == "missing":
        assert module.ComponentStateStore.get_state(scope, 450, create=False) is None


# The interactive entry point must keep allowing unrecorded two-digit devices.
# noinspection PyProtectedMember
@pytest.mark.parametrize("verb,scope", [("en", CommandScope.ENGINE), ("tr", CommandScope.TRAIN)])
@pytest.mark.parametrize("operation", ["sp 5", "sp 5 -i", "-b"])
def test_unknown_two_digit_target_is_still_sent(cli_targets, verb, scope, operation):
    host, sent = cli_targets

    host._handle_command(f"{verb} 7 {operation}")

    sent.assert_called_once_with()
    assert module.ComponentStateStore.get_state(scope, 7, create=False) is None


# Database record zero is valid and must not fail a truthiness-based check.
# noinspection PyProtectedMember
@pytest.mark.parametrize("verb,scope", [("en", CommandScope.ENGINE), ("tr", CommandScope.TRAIN)])
def test_confirmed_four_digit_record_zero_allows_command(cli_targets, verb, scope):
    host, sent = cli_targets
    record_for(scope)

    host._handle_command(f"{verb} 450 -b")

    sent.assert_called_once_with()


# Address programming intentionally targets an engine that may not be discovered yet.
# noinspection PyProtectedMember
def test_four_digit_address_programming_is_allowed(cli_targets, caplog):
    host, sent = cli_targets

    with caplog.at_level("INFO", logger=module.log.name):
        host._handle_command("en 3233 -a")

    sent.assert_called_once_with()
    assert "not found" not in caplog.text
    assert module.ComponentStateStore.get_state(CommandScope.ENGINE, 3233, create=False) is None


# Parse-only requests are inert and remain usable for decoding and previews.
# noinspection PyProtectedMember
def test_parse_only_unknown_four_digit_command_does_not_send(cli_targets):
    host, sent = cli_targets

    request = host.parse_cli("tr 450 -b")

    assert isinstance(request, module.CommandReq)
    assert request.address == 450
    sent.assert_not_called()
    assert module.ComponentStateStore.get_state(CommandScope.TRAIN, 450, create=False) is None


# Raw send intentionally bypasses target validation for explicit wire commands.
# noinspection PyProtectedMember
@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
def test_raw_send_allows_unknown_four_digit_target(cli_targets, monkeypatch, caplog, scope):
    host, _ = cli_targets
    raw_send = Mock()
    monkeypatch.setattr(module.CommandReq, "send", raw_send)
    request = module.CommandReq.build(TMCC2EngineCommandEnum.DIESEL_RPM, 450, 0, scope)

    host._handle_command(f"send {request.as_bytes.hex()}")

    raw_send.assert_called_once_with()
    assert "not found" not in caplog.text
    assert module.ComponentStateStore.get_state(scope, 450, create=False) is None


# Database/discovery commands must continue through their dedicated PDI path.
# noinspection PyProtectedMember
def test_pdi_discovery_is_not_blocked_by_control_target_guard(cli_targets, monkeypatch):
    host, sent = cli_targets
    discover = Mock()
    # The runtime method is present on PyTrain despite the fixture's inferred type.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(host, "_do_pdi", discover)

    host._handle_command("pdi engine")

    discover.assert_called_once_with(["engine"])
    sent.assert_not_called()


# Unknown two-digit train IDs above nine remain usable with explicit Legacy syntax.
# noinspection PyProtectedMember
@pytest.mark.parametrize("verb", ["en", "tr"])
def test_unknown_two_digit_legacy_target_is_still_sent(cli_targets, verb):
    host, sent = cli_targets

    host._handle_command(f"{verb} 37 -legacy -b")

    sent.assert_called_once_with()


# A pseudo train addresses the known owner's two-digit receivers, not a separate 4D record.
# noinspection PyProtectedMember
def test_known_pseudo_train_alias_remains_allowed(cli_targets):
    host, sent = cli_targets
    owner = record_for(CommandScope.TRAIN, 550)
    data = owner.comp_data
    assert data is not None
    data.pseudo_train_id = 100
    module.ComponentStateStore.set_state(CommandScope.TRAIN, 550, owner)
    assert module.ComponentStateStore.is_pseudo_train_id(100)

    host._handle_command("tr 100 -b")

    sent.assert_called_once_with()
    assert module.ComponentStateStore.get_state(CommandScope.TRAIN, 100, create=False) is None


# Raw PDI send has the same explicit bypass as raw TMCC send.
# noinspection PyProtectedMember
@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
def test_raw_pdi_send_allows_unknown_four_digit_target(cli_targets, monkeypatch, caplog, scope):
    host, _ = cli_targets
    raw_send = Mock()
    # TmccReq inherits send from PdiReq; retain the patch's existence check.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(module.TmccReq, "send", raw_send)
    request = module.CommandReq.build(TMCC2EngineCommandEnum.DIESEL_RPM, 450, 0, scope)
    packet = module.TmccReq(request, module.PdiCommand.TMCC4_TX)

    host._handle_command(f"send {packet.as_bytes.hex()}")

    raw_send.assert_called_once_with()
    assert "not found" not in caplog.text
    assert module.ComponentStateStore.get_state(scope, 450, create=False) is None
