#
# PyTrain: characterization tests for dispatcher Base 3 update forwarding.
# SPDX-License-Identifier: LGPL-3.0-only
#
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from src.pytrain.comm.command_listener import CommandDispatcher, REQUIRE_BASE_UPDATE
from src.pytrain.pdi.base_req import BaseReq
from src.pytrain.protocol.command_req import CommandReq
from src.pytrain.protocol.multibyte.multibyte_constants import TMCC2R4LCEnum
from src.pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum


@pytest.mark.parametrize("command", [TMCC2R4LCEnum.TRAIN_ADDRESS, TMCC2R4LCEnum.TRAIN_UNIT])
def test_train_configuration_dispatch_currently_uses_non_sending_handler(command):
    # Baseline: the mapping currently selects the side-effecting handler.
    assert REQUIRE_BASE_UPDATE[command][0] == BaseReq.update_eng


@pytest.mark.parametrize("command", [TMCC2R4LCEnum.TRAIN_ADDRESS, TMCC2R4LCEnum.TRAIN_UNIT])
def test_train_configuration_updates_are_forwarded_to_clients(monkeypatch, command):
    packet = object()
    refresh_marker = object()
    generated = [packet, refresh_marker]
    sender = Mock(return_value=generated)
    processor = Mock()
    client_callback = Mock()
    dispatcher = Mock(spec=CommandDispatcher, update_client_state=client_callback)
    monkeypatch.setitem(REQUIRE_BASE_UPDATE, command, (sender,))
    monkeypatch.setattr(BaseReq, "process_sync_reqs", processor)
    request = CommandReq.build(command, 7, data=1)

    CommandDispatcher.update_base_state(dispatcher, request, update_clients=True)

    sender.assert_called_once_with(request)
    processor.assert_called_once_with(generated, callback=client_callback)


@pytest.mark.parametrize("command", [TMCC2R4LCEnum.TRAIN_ADDRESS, TMCC2R4LCEnum.TRAIN_UNIT])
def test_train_configuration_without_client_forwarding(monkeypatch, command):
    sender = Mock(return_value=[object()])
    processor = Mock()
    dispatcher = Mock(spec=CommandDispatcher, update_client_state=Mock())
    monkeypatch.setitem(REQUIRE_BASE_UPDATE, command, (sender,))
    monkeypatch.setattr(BaseReq, "process_sync_reqs", processor)
    request = CommandReq.build(command, 7, data=1)

    CommandDispatcher.update_base_state(dispatcher, request, update_clients=False)

    sender.assert_called_once_with(request)
    processor.assert_not_called()


def test_unmapped_command_does_not_trigger_base_updates(monkeypatch):
    sender = Mock()
    processor = Mock()
    dispatcher = Mock(spec=CommandDispatcher, update_client_state=Mock())
    monkeypatch.setattr(BaseReq, "do_update_eng", sender)
    monkeypatch.setattr(BaseReq, "process_sync_reqs", processor)
    request = CommandReq.build(TMCC2EngineCommandEnum.BELL_OFF, 7)

    CommandDispatcher.update_base_state(dispatcher, request, update_clients=True)

    sender.assert_not_called()
    processor.assert_not_called()


def test_clear_consist_handler_mapping_is_preserved():
    assert REQUIRE_BASE_UPDATE[TMCC2EngineCommandEnum.CLEAR_CONSIST][0] == CommandDispatcher.on_clear_consist


@pytest.mark.parametrize("scope", ["ENGINE", "TRAIN"])
@pytest.mark.parametrize("is_server", [False, True])
def test_clear_consist_delegates_only_server_train_commands(monkeypatch, scope, is_server):
    from src.pytrain.db.component_state_store import ComponentStateStore
    from src.pytrain.db.engine_state import EngineState
    from src.pytrain.protocol.constants import CommandScope

    engine = Mock(spec=EngineState)
    engine.clear_train_data.return_value = 2.6
    second_engine = Mock(spec=EngineState)
    second_engine.clear_train_data.return_value = 5.2
    train = SimpleNamespace(
        consist_components=[SimpleNamespace(tmcc_id=18), SimpleNamespace(tmcc_id=37), SimpleNamespace(tmcc_id=64)]
    )
    lookup = Mock(side_effect=[train, engine, second_engine, None])
    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    sender = Mock()
    monkeypatch.setattr(CommandReq, "send", sender)
    dispatcher = Mock(spec=CommandDispatcher, is_server=is_server)
    request = CommandReq.build(TMCC2EngineCommandEnum.CLEAR_CONSIST, 37, scope=CommandScope[scope])

    # Call the handler directly without starting the dispatcher's worker thread.
    # noinspection PyProtectedMember
    CommandDispatcher._on_clear_consist(dispatcher, request)

    sender.assert_not_called()
    if scope == "TRAIN" and is_server:
        assert lookup.call_args_list == [
            call(CommandScope.TRAIN, 37, create=False),
            call(CommandScope.ENGINE, 18, create=False),
            call(CommandScope.ENGINE, 37, create=False),
            call(CommandScope.ENGINE, 64, create=False),
        ]
        engine.clear_train_data.assert_called_once_with(delay=0.0)
        second_engine.clear_train_data.assert_called_once_with(delay=2.6)
    else:
        lookup.assert_not_called()
        engine.clear_train_data.assert_not_called()
        second_engine.clear_train_data.assert_not_called()
