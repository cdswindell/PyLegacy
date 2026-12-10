"""Detached presentation data for the Deck's context-sensitive controls guide."""

from __future__ import annotations

from pytrain.gui.controller.control_labels import (
    ADMIN_CHORD_ACTIONS,
    action_label,
    action_note,
    axis_label,
    binding_context_sections,
    button_label,
    chord_label,
    touchpad_label,
)
from pytrain.gui.controller.steam_deck_input import ControlProfile

CATEGORIES = (
    ("engine", "Engines / Trains", "Engine commands use each control's configured pane."),
    ("rosters", "Rosters", "Browse and select entries using the bindings in your profile."),
    ("routes", "Switches / Routes", "Operate the selected switch or route; navigation follows the active roster."),
    ("accessories", "Accessories", "Bindings depend on the accessory type and the visible control."),
    ("dialogs", "Dialogs / Admin", "The active editor takes precedence over ordinary operating commands."),
    ("global", "Focus / Help", "Emergency halt stays available while this guide is open."),
)
CONTEXT_CATEGORIES = {
    "Rosters": "rosters",
    "Scrolling lists": "rosters",
    "Switch controls": "routes",
    "Switch roster": "routes",
    "Route roster": "routes",
    "Accessory roster": "accessories",
    "BPC2/ASC2 roster": "accessories",
    "Route controls": "routes",
    "Route Builder": "routes",
    "Accessory navigation": "accessories",
    "Accessory defaults": "accessories",
    "TMCC accessories": "accessories",
    "BPC2/ASC2 power": "accessories",
    "ASC2 momentary output": "accessories",
    "Sensor Track": "accessories",
    "Popups": "dialogs",
    "State sliders": "dialogs",
    "Info choices": "dialogs",
    "LCS configurator": "dialogs",
    "Route picker": "dialogs",
    "Manage PyTrain": "dialogs",
    "Controls guide": "global",
}
NAVIGATION_ACTIONS = {"focus_left", "focus_right", "focus_toggle", "show_controls", "scope_catalog", "halt"}
TARGETS = {"focused": "Focused pane", "left": "Left pane", "right": "Right pane", "global": "Global"}


def guide_heading(value: str) -> str:
    if value == "Engine / Train":
        return "Engines / Trains"
    return " ".join(word.capitalize() if word.islower() else word for word in value.replace(" & ", " / ").split())


def guide_category(context: str, scope: str = "") -> str:
    if context == "Rosters" and scope:
        return {
            "ENGINE": "engine",
            "TRAIN": "engine",
            "SWITCH": "routes",
            "ROUTE": "routes",
            "ACCESSORY": "accessories",
        }.get(scope, "rosters")
    return CONTEXT_CATEGORIES.get(context, "engine")


def _entry(control, action, note="", target="") -> dict:
    return {"control": control, "action": action, "note": note, "target": target}


def _note(action: str, binding, profile: ControlProfile) -> str:
    if action in {"focus_left", "focus_right"}:
        return "Press again while this pane is active to open its controls guide."
    if action in {"startup", "shutdown"}:
        return f"Short press: immediate. Hold {profile.long_press_seconds:g} s: with dialog, when supported."
    repeat = getattr(binding, "repeat", False)
    if repeat:
        interval = getattr(binding, "repeat_interval", None) or profile.repeat_interval
        command = "Reset Only; " if action == "reset" else ""
        return f"Hold: {command}repeat every {interval * 1000:g} ms."
    if action == "throttle":
        return (
            f"{action_note(action, profile).capitalize()}. Relative: −5 to +5; release centers at 0. "
            "Absolute speed is retained."
        )
    if action == "quilling_horn":
        return "Position controls intensity; release to stop."
    if action == "scope_catalog":
        return "Engine/Train: roster or cab. Switch/Route/Accessory: open or close Options."
    return action_note(action, profile)


def _columns(groups: list[dict], priority: str) -> list[dict]:
    """Balance complete groups while keeping the opening context first."""

    def weight(group):
        return 2 + sum(2 + len(row["note"]) / 55 + len(row["action"]) / 45 for row in group["rows"])

    columns, sizes = [[], []], [0.0, 0.0]
    ordered = sorted(enumerate(groups), key=lambda item: (item[1]["title"] != priority, item[0]))
    for index, group in ordered:
        column = 0 if group["title"] == priority else sizes.index(min(sizes))
        columns[column].append((index, group))
        sizes[column] += weight(group)
    return [
        {"groups": [group for _, group in sorted(column, key=lambda item: (item[1]["title"] != priority, item[0]))]}
        for column in columns
    ]


def build_controls_guide(profile: ControlProfile, context: str = "Engine / Train") -> list[dict]:
    """Build only from the resolved profile; no state-store, hardware, or file reads."""
    sections = {
        key: {"id": key, "title": title, "description": description, "groups": []}
        for key, title, description in CATEGORIES
    }
    engine_groups = {
        title: []
        for title in (
            "Sticks & trackpads",
            "Face buttons",
            "Shoulders & triggers",
            "D-pad",
            "Rear paddles",
            "Other buttons",
        )
    }
    navigation, admin = [], []
    axis_order = {"throttle": 0, "direction": 1}
    target_order = {"left": 0, "right": 1, "focused": 2, "global": 3}
    for index, binding in sorted(
        profile.axes.items(),
        key=lambda item: (axis_order.get(item[1].action, 2), target_order[item[1].target], item[0]),
    ):
        group = "Shoulders & triggers" if binding.trigger else "Sticks & trackpads"
        (
            navigation if binding.action in NAVIGATION_ACTIONS or binding.target == "global" else engine_groups[group]
        ).append(
            _entry(
                axis_label(index),
                action_label(binding.action),
                _note(binding.action, binding, profile),
                TARGETS[binding.target],
            )
        )
    for index, binding in profile.touchpads.items():
        engine_groups["Sticks & trackpads"].append(
            _entry(
                touchpad_label(index),
                action_label(binding.action),
                _note(binding.action, binding, profile),
                TARGETS[binding.target],
            )
        )
    for index, binding in profile.buttons.items():
        row = _entry(
            button_label(index),
            action_label(binding.action),
            _note(binding.action, binding, profile),
            TARGETS[binding.target],
        )
        if binding.action in ADMIN_CHORD_ACTIONS:
            admin.append(row)
        elif binding.action in NAVIGATION_ACTIONS or binding.target == "global":
            navigation.append(row)
        else:
            group = (
                "Face buttons"
                if index in {0, 1, 2, 3}
                else "Shoulders & triggers"
                if index in {4, 5}
                else "Rear paddles"
                if index in {16, 17, 18, 19}
                else "Other buttons"
            )
            engine_groups[group].append(row)
    for direction, binding in profile.dpad.items():
        engine_groups["D-pad"].append(
            _entry(
                "D-pad " + direction.removeprefix("dpad_").title(),
                action_label(binding.action),
                _note(binding.action, binding, profile),
                TARGETS[binding.target],
            )
        )
    for chord in profile.chords:
        row = _entry(
            chord_label(chord.buttons),
            action_label(chord.action).removesuffix(" **"),
            "Hold for 3 seconds; release early to cancel." if chord.action in ADMIN_CHORD_ACTIONS else "",
            TARGETS[chord.target],
        )
        if chord.action in ADMIN_CHORD_ACTIONS:
            admin.append(row)
        elif chord.action in NAVIGATION_ACTIONS or chord.target == "global":
            navigation.append(row)
        else:
            engine_groups["Other buttons"].append(row)
    shoulder_order = {"L1": 0, "R1": 1, "L2": 2, "R2": 3}
    engine_groups["Shoulders & triggers"].sort(key=lambda row: shoulder_order.get(row["control"], 4))
    sections["engine"]["groups"] = [{"title": title, "rows": rows} for title, rows in engine_groups.items() if rows]
    if navigation:
        sections["global"]["groups"].append({"title": "Navigation & global actions", "rows": navigation})
    if admin:
        sections["dialogs"]["groups"].append({"title": "Maintenance · Manage PyTrain only", "rows": admin})
    for section in binding_context_sections(profile):
        if not section.entries:
            continue
        group = {"title": section.title, "rows": [_entry(row.input, row.action, row.note) for row in section.entries]}
        category = CONTEXT_CATEGORIES.get(section.title, "accessories")
        sections[category]["groups"].append(group)
        if section.title == "Rosters":
            for scope_category in ("engine", "routes", "accessories"):
                sections[scope_category]["groups"].append(group)
    sections["accessories"]["groups"].append(
        {
            "title": "Visible sliders & AMC2",
            "rows": [
                _entry(
                    "Assigned stick",
                    "Follow the visible slider axis",
                    "Horizontal: left/right. Vertical: up/down. Relative sliders center at 0 on release.",
                ),
                _entry(
                    "Other stick axis", "Operate Dir when shown", "Direction is applied or toggled once per deflection."
                ),
                _entry("AMC2", "Use on-screen motor and light controls"),
            ],
        }
    )
    sections["global"]["groups"].append(
        {
            "title": "System controls",
            "rows": [
                _entry("Steam / Quick Access", "Managed by SteamOS"),
                _entry("Volume / Power", "Hardware controls"),
                _entry(
                    "Trackpad clicks", "No PyCab assignment", "Trackpad touch uses the action assigned in your profile."
                ),
            ],
        }
    )
    for section in sections.values():
        section["columns"] = _columns(section.pop("groups"), context)
        for column in section["columns"]:
            for group in column["groups"]:
                group["title"] = guide_heading(group["title"])
    return list(sections.values())


def guide_shortcuts(profile: ControlProfile) -> tuple[str, str]:
    section = next(item for item in binding_context_sections(profile) if item.title == "Controls guide")
    roles = {item.action: item.input for item in section.entries}
    close = roles.get("Close", "").split(" / ")[0]
    scrolling = " / ".join(roles[action] for action in ("Move up", "Move down") if action in roles)
    hint = f"{scrolling}: scroll" if scrolling else "Drag to scroll"
    for action, caption in (("Scroll while held", "scroll"), ("Move between tabs", "tabs")):
        if action in roles:
            hint += " · " + roles[action] + ": " + caption
    toggles = [chord_label(chord.buttons) for chord in profile.chords if chord.action == "show_controls"]
    if toggles:
        hint += " · " + " / ".join(toggles) + ": toggle guide"
    return close, hint
