"""The guide describes the loaded profile, including customized targets and timing."""

import json

import pytest

from pytrain.gui.controller.control_labels import binding_context_sections
from pytrain.gui.controller.steam_deck_input import DEFAULT_PROFILE, ControlProfile
from pytrain_ui.qt.deck_controls import build_controls_guide, guide_category, guide_shortcuts


def rows_in(section):
    return [row for column in section["columns"] for group in column["groups"] for row in group["rows"]]


def test_guide_contains_every_configured_physical_control_and_chord():
    profile = ControlProfile.load()
    guide = build_controls_guide(profile)
    assert len(guide) == 6
    assert all(len(section["columns"]) == 2 for section in guide)
    controls = {row["control"] for section in guide for row in rows_in(section)}
    for control in (
        "A",
        "B",
        "X",
        "Y",
        "L1",
        "R1",
        "L2",
        "R2",
        "L3",
        "R3",
        "View",
        "Menu",
        "L4",
        "R4",
        "L5",
        "R5",
        "Left trackpad",
        "Right trackpad",
        "L1 + R1",
        "L3 + R3",
    ):
        assert control in controls
    assert any("Left stick" in control for control in controls)
    assert any("Right stick" in control for control in controls)
    assert all("D-pad " + direction in controls for direction in ("Up", "Down", "Left", "Right"))


def test_custom_bindings_targets_and_hold_timing_are_visible():
    data = json.loads(DEFAULT_PROFILE.read_text())
    data["buttons"]["1"] = {"action": "reset", "target": "right", "repeat": True, "repeat_interval": 0.2}
    data["long_press_seconds"] = 1.25
    data["ui"] = {"popup": {"close": ["button:16"]}, "catalog": {"select": ["button:3"]}}
    profile = ControlProfile.from_dict(data)
    guide = {section["id"]: section for section in build_controls_guide(profile)}
    reset = next(row for row in rows_in(guide["engine"]) if row["control"] == "B")
    assert reset["action"] == "Reset"
    assert reset["target"] == "Right pane"
    assert "Reset Only" in reset["note"] and "200 ms" in reset["note"]
    startup = next(row for row in rows_in(guide["engine"]) if row["control"] == "R2")
    assert "1.25 s" in startup["note"]
    assert any(
        row["control"] == "Y" and row["action"] == "Select highlighted entry" for row in rows_in(guide["rosters"])
    )
    close, hint = guide_shortcuts(profile)
    assert close == "R4"
    assert "D-pad Up" in hint and "D-pad Down" in hint and "L3 + R3" in hint


def test_opening_context_is_first_without_dropping_other_groups():
    profile = ControlProfile.load()
    guide = {section["id"]: section for section in build_controls_guide(profile, "Sensor Track")}
    accessory = guide["accessories"]
    assert accessory["columns"][0]["groups"][0]["title"] == "Sensor Track"
    names = {group["title"] for column in accessory["columns"] for group in column["groups"]}
    assert {"Sensor Track", "TMCC Accessories", "BPC2/ASC2 Power", "Visible Sliders / AMC2"} <= names
    assert len(names) == sum(len(column["groups"]) for column in accessory["columns"])


@pytest.mark.parametrize(
    "context,category",
    [
        ("Engine / Train", "engine"),
        ("Rosters", "rosters"),
        ("Switch controls", "routes"),
        ("Sensor Track", "accessories"),
        ("LCS configurator", "dialogs"),
        ("Manage PyTrain", "dialogs"),
    ],
)
def test_context_selects_the_relevant_guide_category(context, category):
    assert guide_category(context) == category


def test_sticks_and_face_buttons_are_visible_at_the_top_of_the_engine_guide():
    engine = next(section for section in build_controls_guide(ControlProfile.load()) if section["id"] == "engine")
    assert {column["groups"][0]["title"] for column in engine["columns"]} == {"Sticks / Trackpads", "Face Buttons"}


@pytest.mark.parametrize(
    "scope, category",
    [
        ("ENGINE", "engine"),
        ("TRAIN", "engine"),
        ("SWITCH", "routes"),
        ("ROUTE", "routes"),
        ("ACCESSORY", "accessories"),
    ],
)
def test_roster_guide_category_follows_the_opening_scope(scope, category):
    assert guide_category("Rosters", scope) == category
    section = next(item for item in build_controls_guide(ControlProfile.load(), "Rosters") if item["id"] == category)
    assert section["columns"][0]["groups"][0]["title"] == "Rosters"


@pytest.mark.parametrize("custom", [False, True])
def test_roster_help_matches_the_resolved_operating_and_editing_keys(custom):
    data = json.loads(DEFAULT_PROFILE.read_text())
    if custom:
        for context in ("switch_catalog", "route_catalog", "relay_catalog"):
            data["ui"][context]["edit"] = ["button:12"]
        data["ui"]["relay_catalog"]["hold"] = ["button:13"]
    sections = {section.title: section.entries for section in binding_context_sections(ControlProfile.from_dict(data))}
    for title in ("Switch roster", "Route roster", "BPC2/ASC2 roster"):
        entry = next(row for row in sections[title] if row.action == "Edit highlighted entry")
        assert entry.input == ("Button 12" if custom else "Y")
    assert any(row.input == "X / D-pad Left" and row.action.startswith("Out") for row in sections["Switch roster"])
    assert any(row.input == "A / D-pad Right" and row.action.startswith("On") for row in sections["BPC2/ASC2 roster"])
    hold = next(row for row in sections["BPC2/ASC2 roster"] if row.action.startswith("Hold On"))
    assert hold.input == ("Button 13" if custom else "B")


@pytest.mark.parametrize("custom", [False, True])
def test_state_slider_help_uses_the_configured_axis_and_dialog_actions(custom):
    data = json.loads(DEFAULT_PROFILE.read_text())
    if custom:
        data["ui"]["state_slider"]["adjust"] = ["action:throttle"]
        data["ui"]["popup"]["save"] = ["button:3"]
    guide = next(
        section for section in build_controls_guide(ControlProfile.from_dict(data)) if section["id"] == "dialogs"
    )
    group = next(
        group for column in guide["columns"] for group in column["groups"] if group["title"] == "State Sliders"
    )
    adjust = next(row for row in group["rows"] if row["action"].startswith("Adjust the draft"))
    assert ("↕︎" if custom else "↔︎") in adjust["control"]
    assert any(
        row["control"] == ("Y" if custom else "A") and row["action"].startswith("Save / Apply") for row in group["rows"]
    )
    assert any(row["control"] == "X" and row["action"] == "Close" for row in group["rows"])
