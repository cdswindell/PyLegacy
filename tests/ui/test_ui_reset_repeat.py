"""Keep Reset dependencies on the initial press and suppress them on held repeats."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from pytrain.comm.comm_buffer import CommBuffer
from pytrain.gui.controller.steam_deck_input import ControlProfile, DeckAction, DeckInputRouter
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
from pytrain_ui.adapters.commands import PyTrainCabCommandAdapter


@pytest.mark.parametrize("engine_commands", [TMCC1EngineCommandEnum, TMCC2EngineCommandEnum])
@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
def test_reset_only_preserves_wire_command_and_skips_dependency_expansion(engine_commands, scope):
    reset = CommandReq.build(engine_commands.RESET, 7, scope=scope)
    reset_only = CommandReq.build(engine_commands.RESET_ONLY, 7, scope=scope)
    assert reset_only.as_bytes == reset.as_bytes
    assert reset_only.command_def.is_ignore_impacts
    assert reset_only.command_def.interval == 100
    with patch.object(CommBuffer, "build") as build_buffer:
        with patch.object(CommandReq, "results_in", return_value={engine_commands.RING_BELL}) as dependencies:
            reset.send()
            dependencies.assert_called_once_with(reset)
            assert build_buffer.return_value.enqueue_command.call_count == 2
            dependencies.reset_mock()
            build_buffer.return_value.enqueue_command.reset_mock()
            reset_only.send()
            dependencies.assert_not_called()
            build_buffer.return_value.enqueue_command.assert_called_once_with(reset_only, 0)


@pytest.mark.parametrize("is_legacy", [False, True])
@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
def test_reset_uses_standard_action_dispatch_for_press_and_repeat(is_legacy, scope):
    state_adapter = Mock()
    state_adapter.state = SimpleNamespace(tmcc_id=7, scope=scope, is_legacy=is_legacy)
    sender = Mock()
    adapter = PyTrainCabCommandAdapter(state_adapter, request_sender=sender)
    assert adapter.perform("reset")
    assert adapter.perform("reset_only")
    assert adapter.perform("reset_only")
    assert adapter.perform("reset")
    requests = [call.args[0] for call in sender.call_args_list]
    engine_commands = TMCC2EngineCommandEnum if is_legacy else TMCC1EngineCommandEnum
    assert [request.command for request in requests] == [
        engine_commands.RESET,
        engine_commands.RESET_ONLY,
        engine_commands.RESET_ONLY,
        engine_commands.RESET,
    ]
    assert all(request.address == 7 and request.scope == scope for request in requests)


def test_controller_reset_hold_repeats_reset_only_and_rearms_normal_reset_after_release():
    profile = ControlProfile.from_dict(
        {
            "dead_zone": 0.15,
            "hysteresis": 0.05,
            "throttle_rate": 20.0,
            "repeat_interval": 0.1,
            "direction_threshold": 0.75,
            "axes": {},
            "buttons": {"2": {"action": "reset", "target": "focused", "repeat": True}},
        }
    )
    commands = []
    pane = SimpleNamespace(on_engine_command=commands.append, throttle_state=None)
    router = DeckInputRouter(profile, left=lambda: pane, right=lambda: pane, focused=lambda: pane, global_actions={})
    router.handle(DeckAction("reset", "focused", 1.0, "pressed", button=2))
    router.tick(10.0)
    router.tick(10.1)
    router.tick(10.2)
    router.handle(DeckAction("reset", "focused", 0.0, "released", button=2))
    router.tick(10.3)
    assert commands == ["RESET", "RESET_ONLY", "RESET_ONLY"]
    router.handle(DeckAction("reset", "focused", 1.0, "pressed", button=2))
    assert commands[-1] == "RESET"
