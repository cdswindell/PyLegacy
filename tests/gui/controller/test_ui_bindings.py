"""Behavioral coverage for profile-defined Deck navigation."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import Mock, call as expected_call

import pytest

from src.pytrain.gui.controller.control_labels import binding_context_sections
from src.pytrain.gui.controller.steam_deck_input import (
    DEFAULT_PROFILE,
    ControlProfile,
    DeckAction,
    DeckInputRouter,
    ProfileError,
    SteamDeckInputProvider,
)


def profile_with_ui(ui):
    data = json.loads(DEFAULT_PROFILE.read_text())
    data["ui"] = ui
    return ControlProfile.from_dict(data)


def navigation_pane():
    return SimpleNamespace(
        controls_visible=False,
        chooser_visible=False,
        lcs_config_visible=False,
        catalog_visible=False,
        switch_active=False,
        route_active=False,
        popup_visible=False,
        admin_visible=False,
        route_picker=None,
        list_scroll_panel=None,
        input_contexts=(),
        close_popup=Mock(),
        close_controls=Mock(),
        page_controls=Mock(),
        move_chooser=Mock(),
        select_chooser=Mock(),
        cancel_chooser=Mock(),
        scroll_catalog=Mock(),
        scroll_catalog_to_end=Mock(),
        select_catalog_entry=Mock(),
        edit_catalog_entry=Mock(),
        on_lcs_command=Mock(),
        on_asc2_momentary=Mock(),
        hide_scope_catalog=Mock(),
        move_lcs_config=Mock(),
        mark_lcs_config=Mock(),
        revert_lcs_config=Mock(),
        advance_lcs_config=Mock(),
        back_lcs_config=Mock(),
        scroll_lcs_config=Mock(),
        on_engine_command=Mock(),
        on_switch_command=Mock(),
    )


def router_for(profile, pane, halt=None):
    return DeckInputRouter(
        profile, left=lambda: pane, right=lambda: pane, focused=lambda: pane, global_actions={"halt": halt or Mock()}
    )


def press(router, name: str = "horn", button: int | None = 3):
    router.handle(DeckAction(name, "focused", 1, "pressed", button))


@pytest.mark.parametrize(
    "flag,context,role,method",
    [
        ("controls_visible", "help", "next", "page_controls"),
        ("chooser_visible", "chooser", "select", "select_chooser"),
        ("lcs_config_visible", "lcs", "advance", "advance_lcs_config"),
        ("catalog_visible", "catalog", "select", "select_catalog_entry"),
        ("popup_visible", "popup", "close", "close_popup"),
    ],
)
def test_custom_navigation_claims_the_command_before_it_can_send(flag, context, role, method):
    profile = profile_with_ui({context: {role: ["button:3"]}})
    pane = navigation_pane()
    setattr(pane, flag, True)
    router = router_for(profile, pane)

    press(router)
    router.tick(0)
    router.tick(0.2)

    getattr(pane, method).assert_called_once()
    pane.on_engine_command.assert_not_called()


def test_help_close_inherits_the_configured_popup_key():
    profile = profile_with_ui({"popup": {"close": ["button:1"]}})
    pane = navigation_pane()
    pane.controls_visible = True
    router = router_for(profile, pane)
    press(router, "reset", 2)
    pane.close_controls.assert_not_called()
    press(router, "bell", 1)
    pane.close_controls.assert_called_once()


def test_remapped_dpad_navigation_can_repeat_and_releases_cleanly():
    profile = profile_with_ui({"catalog": {"previous": ["dpad:right"], "select": ["button:3"]}})
    pane = navigation_pane()
    pane.catalog_visible = True
    router = router_for(profile, pane)
    press(router, "dpad_right", None)
    router.tick(1)
    router.tick(1.1)
    router.tick(1.7)
    router.handle(DeckAction("dpad_right", "focused", 0, "released"))
    router.tick(2)
    assert [call.args for call in pane.scroll_catalog.call_args_list] == [(-1,), (-1,)]
    pane.on_engine_command.assert_not_called()


@pytest.mark.parametrize("button, label", [(12, "Button 12"), (9, "L3")])
def test_catalog_jump_modifier_can_be_a_physical_button_without_a_command(button, label):
    profile = profile_with_ui({"catalog": {"jump_modifier": [f"button:{button}"]}})
    assert profile.catalog_jump_modifier_buttons == {button}
    assert button in profile.ui.button_indices
    section = next(item for item in binding_context_sections(profile) if item.title == "Rosters")
    assert any(entry.input == label and entry.action.startswith("Hold with navigation") for entry in section.entries)
    pane = navigation_pane()
    pane.catalog_visible = True
    router = router_for(profile, pane)
    router.handle(DeckAction("dpad_down", "focused", 1, "pressed", jump_modifier=True))
    pane.scroll_catalog_to_end.assert_called_once_with(to_top=False)
    pane.scroll_catalog.assert_not_called()


def test_route_picker_uses_its_configured_add_clear_and_cancel_controls():
    profile = profile_with_ui({"route_picker": {"add": ["button:3"], "clear": ["button:16"], "cancel": ["button:17"]}})
    pane = navigation_pane()
    pane.route_picker = SimpleNamespace(pad_step=Mock(), pad_add=Mock(), pad_clear=Mock(), cancel=Mock())
    router = router_for(profile, pane)
    press(router)
    press(router, "volume_up", 16)
    press(router, "volume_down", 17)
    pane.route_picker.pad_add.assert_called_once()
    pane.route_picker.pad_clear.assert_called_once()
    pane.route_picker.cancel.assert_called_once()
    pane.on_engine_command.assert_not_called()


def test_admin_modifier_can_move_to_a_repeating_button_without_sending_reset():
    profile = profile_with_ui({"admin": {"modifier": ["button:2"]}})
    pane = navigation_pane()
    pane.admin_visible = True
    router = router_for(profile, pane)
    press(router, "reset", 2)
    router.tick(1)
    router.tick(2)
    pane.on_engine_command.assert_not_called()


def test_global_halt_cannot_be_consumed_by_ui_overrides():
    profile = profile_with_ui({"popup": {"close": ["action:halt"]}})
    pane = navigation_pane()
    pane.popup_visible = True
    halt = Mock()
    router = router_for(profile, pane, halt)
    router.handle(DeckAction("halt", "global", 1, "pressed"))
    halt.assert_called_once()
    pane.close_popup.assert_not_called()


def test_ui_only_buttons_and_startup_buttons_are_delivered_on_press():
    data = json.loads(DEFAULT_PROFILE.read_text())
    data["ui"] = {"catalog": {"select": ["button:12", "button:3"]}}
    data["buttons"]["3"] = {"action": "startup", "target": "focused"}
    profile = ControlProfile.from_dict(data)
    pane = navigation_pane()
    pane.catalog_visible = True
    router = router_for(profile, pane)
    events = []

    def drain():
        pending = list(events)
        events.clear()
        return pending

    pygame = SimpleNamespace(
        event=SimpleNamespace(get=drain),
        JOYAXISMOTION=1,
        JOYBUTTONDOWN=2,
        JOYBUTTONUP=3,
        JOYHATMOTION=4,
        JOYDEVICEADDED=5,
        JOYDEVICEREMOVED=6,
    )
    provider = SteamDeckInputProvider(profile, pygame_module=pygame)
    provider.set_ui_resolver(router.ui_claims)
    for button in (12, 3):
        events.append(SimpleNamespace(type=2, button=button))
        for action in provider.poll():
            router.handle(action)
        assert pane.select_catalog_entry.call_count == (1 if button == 12 else 2)
        events.append(SimpleNamespace(type=3, button=button))
        for action in provider.poll():
            router.handle(action)
    assert pane.select_catalog_entry.call_count == 2
    pane.on_engine_command.assert_not_called()


@pytest.mark.parametrize(
    "ui",
    [
        [],
        {"missing": {}},
        {"popup": {"missing": []}},
        {"popup": {"close": 3}},
        {"popup": {"close": ["button:-1"]}},
        {"popup": {"close": ["action:missing"]}},
        {"catalog": {"select": ["dpad:up"]}},
    ],
)
def test_invalid_ui_configuration_is_rejected(ui):
    with pytest.raises(ProfileError):
        profile_with_ui(ui)


def test_null_disables_a_ui_role_without_changing_the_engine_binding():
    profile = profile_with_ui({"popup": {"close": None}})
    assert profile.ui.action("help", "reset", 2) is None
    assert profile.buttons[2].action == "reset"


def test_profile_help_names_custom_controls_and_dispatches():
    profile = profile_with_ui({"popup": {"close": ["button:16"]}, "catalog": {"select": ["button:3"]}})
    sections = {section.title: section for section in binding_context_sections(profile)}
    assert [(entry.input, entry.action) for entry in sections["Popups"].entries] == [
        ("A", "Save / Apply (when available; panel assignments take priority)"),
        ("R4", "Close"),
        ("B", "Back"),
    ]
    selected = next(entry for entry in sections["Rosters"].entries if entry.action == "Select highlighted entry")
    assert selected.input == "Y"
    assert any(entry.action == "Align route" for entry in sections["Route controls"].entries)


def test_old_profiles_retain_navigation_and_copies_do_not_share_mutable_roles():
    original = profile_with_ui(None)
    customized = profile_with_ui({"popup": {"close": ["button:3"]}})
    assert original.ui.action("help", "reset", 2) == "close"
    assert original.ui.action("catalog", "bell", 0) == "select"
    assert customized.ui.action("help", "horn", 3) == "close"
    assert original.ui.action("help", "horn", 3) is None


def test_help_omits_inherited_close_when_a_more_specific_role_owns_the_key():
    profile = profile_with_ui({"popup": {"close": ["button:1"]}})
    sections = {section.title: section for section in binding_context_sections(profile)}
    assert any(entry.input == "B" and entry.action == "Close" for entry in sections["Controls guide"].entries)
    assert any(entry.input == "B" and entry.action == "Back" for entry in sections["LCS configurator"].entries)
    assert not any(entry.input == "B" and entry.action == "Close" for entry in sections["LCS configurator"].entries)


def test_help_omits_action_aliases_shadowed_by_physical_or_global_assignments():
    profile = profile_with_ui({"catalog": {"previous": ["action:bell"], "select": ["button:1"]}})
    section = next(item for item in binding_context_sections(profile) if item.title == "Rosters")
    assert any(entry.input == "B" and entry.action == "Select highlighted entry" for entry in section.entries)
    assert not any(entry.action == "Move up" for entry in section.entries)
    global_profile = profile_with_ui({"catalog": {"select": ["button:9"]}})
    section = next(item for item in binding_context_sections(global_profile) if item.title == "Rosters")
    assert not any(entry.action == "Select highlighted entry" for entry in section.entries)


def test_switch_roster_left_throws_out_and_right_throws_thru_without_leaving_roster():
    pane = navigation_pane()
    pane.catalog_visible = pane.switch_active = True
    router = router_for(profile_with_ui({}), pane)
    press(router, "dpad_left", None)
    router.handle(DeckAction("dpad_left", "focused", 0, "released"))
    press(router, "dpad_right", None)
    router.tick(1)
    router.tick(1.5)
    assert pane.on_switch_command.call_args_list == [expected_call(False), expected_call(True)]
    pane.select_catalog_entry.assert_not_called()
    pane.hide_scope_catalog.assert_not_called()
    pane.on_engine_command.assert_not_called()


def test_switch_roster_out_binding_is_configurable_and_documented():
    profile = profile_with_ui({"switch_catalog": {"out": ["button:3"], "edit": ["button:2"]}})
    pane = navigation_pane()
    pane.catalog_visible = pane.switch_active = True
    router = router_for(profile, pane)
    assert router.ui_claims(DeckAction("horn", "focused", 1, "pressed", 3))
    press(router)
    pane.on_switch_command.assert_called_once_with(False)
    pane.on_engine_command.assert_not_called()
    section = next(item for item in binding_context_sections(profile) if item.title == "Switch roster")
    assert any(entry.input == "Y" and entry.action == "Out (highlighted turnout)" for entry in section.entries)


@pytest.mark.parametrize("context", ["switch_catalog", "route_catalog", "relay_catalog"])
@pytest.mark.parametrize("custom_button", [None, 12])
def test_roster_editor_uses_configured_key_without_operating_the_selection(context, custom_button):
    profile = profile_with_ui({context: {"edit": [f"button:{custom_button}"]}} if custom_button else {})
    pane = navigation_pane()
    pane.catalog_visible = True
    pane.catalog_context = context
    router = router_for(profile, pane)
    button = custom_button if custom_button else 3
    action = DeckAction("horn", "focused", 1, "pressed", button)
    assert router.ui_claims(action)
    router.handle(action)
    router.handle(DeckAction("horn", "focused", 0, "released", button))
    router.tick(1)
    pane.edit_catalog_entry.assert_called_once_with()
    pane.on_engine_command.assert_not_called()
    pane.on_switch_command.assert_not_called()
    pane.on_lcs_command.assert_not_called()
    pane.select_catalog_entry.assert_not_called()


@pytest.mark.parametrize("custom", [False, True])
def test_relay_roster_controls_operate_in_place_and_preserve_momentary_ownership(custom):
    controls = {"on": ["button:12"], "off": ["button:13"], "hold": ["button:16"]} if custom else {}
    profile = profile_with_ui({"relay_catalog": controls})
    pane, other = navigation_pane(), navigation_pane()
    pane.catalog_visible = True
    pane.catalog_context = "relay_catalog"
    focused = [pane]
    router = DeckInputRouter(
        profile, left=lambda: pane, right=lambda: other, focused=lambda: focused[0], global_actions={}
    )
    for button, expected in ((12 if custom else 0, True), (13 if custom else 2, False)):
        press(router, "ui_control", button)
        router.handle(DeckAction("ui_control", "focused", 0, "released", button))
        assert pane.on_lcs_command.call_args == expected_call(expected)
    if not custom:
        press(router, "dpad_right", None)
        press(router, "dpad_left", None)
        assert pane.on_lcs_command.call_args_list == [expected_call(True), expected_call(False)] * 2
    hold_button = 16 if custom else 1
    press(router, "bell", hold_button)
    press(router, "bell", hold_button)
    pane.on_asc2_momentary.assert_called_once_with(True)
    pane.popup_visible = True
    pane.catalog_visible = False
    focused[0] = other
    router.handle(DeckAction("bell", "focused", 0, "released", hold_button))
    assert pane.on_asc2_momentary.call_args_list == [expected_call(True), expected_call(False)]
    other.on_asc2_momentary.assert_not_called()
    pane.on_engine_command.assert_not_called()
    pane.hide_scope_catalog.assert_not_called()
    pane.select_catalog_entry.assert_not_called()
    router.clear()
    assert pane.on_asc2_momentary.call_count == 2, "Disconnect must not release an already released output"


def test_relay_roster_disconnect_releases_a_held_output_once():
    pane = navigation_pane()
    pane.catalog_visible = True
    pane.catalog_context = "relay_catalog"
    router = router_for(profile_with_ui({}), pane)
    press(router, "bell", 1)
    router.clear()
    router.clear()
    assert pane.on_asc2_momentary.call_args_list == [expected_call(True), expected_call(False)]


def test_default_dialog_save_back_and_cancel_take_precedence_over_train_controls():
    pane = navigation_pane()
    pane.popup_visible = True
    pane.save_popup = Mock()
    pane.back_popup = Mock()
    router = router_for(profile_with_ui({}), pane)
    for button, method in ((0, pane.save_popup), (1, pane.back_popup), (2, pane.close_popup)):
        press(router, button=button)
        router.handle(DeckAction("horn", "focused", 0, "released", button))
        method.assert_called_once_with()
    pane.on_engine_command.assert_not_called()


def test_old_popup_close_override_keeps_priority_over_new_dialog_defaults():
    profile = profile_with_ui({"popup": {"close": ["button:0"]}})
    pane = navigation_pane()
    pane.popup_visible = True
    pane.save_popup = Mock()
    router = router_for(profile, pane)
    press(router, button=0)
    pane.close_popup.assert_called_once_with()
    pane.save_popup.assert_not_called()


def test_explicit_dialog_role_conflicts_are_still_rejected():
    with pytest.raises(ProfileError, match="Conflicting UI selectors"):
        profile_with_ui({"popup": {"save": ["button:0"], "close": ["button:0"]}})


def test_back_cancels_choice_and_route_picker_without_applying_a_selection():
    pane = navigation_pane()
    pane.popup_visible = True
    pane.chooser_visible = True
    router = router_for(profile_with_ui({}), pane)
    press(router, button=1)
    pane.cancel_chooser.assert_called_once_with()
    pane.select_chooser.assert_not_called()
    pane.chooser_visible = False
    pane.route_picker = SimpleNamespace(pad_step=Mock(), pad_add=Mock(), pad_clear=Mock(), cancel=Mock())
    press(router, button=1)
    pane.route_picker.cancel.assert_called_once_with()
    pane.route_picker.pad_add.assert_not_called()
    press(router, button=3)
    pane.route_picker.pad_clear.assert_called_once_with()
