"""All Stop must not let an existing held gesture recreate canceled commands."""

from types import SimpleNamespace
from typing import Literal
from unittest.mock import Mock

import pytest

from pytrain.gui.controller.steam_deck_input import ControlProfile, DeckAction, DeckInputRouter


def input_router(contexts=()):
    pane = SimpleNamespace(
        input_contexts=contexts,
        catalog_visible=False,
        on_engine_command=Mock(),
        on_acc_speed_command=Mock(),
    )
    router = DeckInputRouter(
        ControlProfile.load(),
        left=lambda: pane,
        right=lambda: pane,
        focused=lambda: pane,
        global_actions={"halt": Mock()},
    )
    return router, pane


@pytest.mark.parametrize("target", ["left", "right", "focused"])
def test_held_accessory_axis_must_return_to_neutral_after_halt(target: Literal["left", "right", "focused"]):
    router, pane = input_router(("acc_generic", "acc"))
    router.handle(DeckAction("throttle", target, 1.0, "changed"))
    pane.on_acc_speed_command.assert_called_once_with(5)
    router.emergency_stop()
    router.handle(DeckAction("throttle", target, 1.0, "changed"))
    router.tick(1.0)
    assert pane.on_acc_speed_command.call_count == 1
    router.handle(DeckAction("throttle", target, 0.0, "changed"))
    router.handle(DeckAction("throttle", target, -1.0, "changed"))
    assert pane.on_acc_speed_command.call_count == 2
    pane.on_acc_speed_command.assert_called_with(-5)
    pane.on_engine_command.assert_not_called()


def test_repeating_button_does_not_restart_until_released_and_pressed_again():
    router, pane = input_router()
    router.handle(DeckAction("horn", "focused", 1.0, "pressed", 3))
    assert pane.on_engine_command.call_count == 1
    router.emergency_stop()
    router.handle(DeckAction("horn", "focused", 1.0, "pressed", 3))
    router.tick(1.0)
    assert pane.on_engine_command.call_count == 1
    router.handle(DeckAction("horn", "focused", 0.0, "released", 3))
    router.handle(DeckAction("horn", "focused", 1.0, "pressed", 3))
    assert pane.on_engine_command.call_count == 2
