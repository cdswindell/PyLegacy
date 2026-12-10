"""Profile-driven physical controls for Deck navigation and modal panels."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

# Defaults also appear in steam_deck_default.json. Keeping a fallback here lets older
# custom profiles retain their navigation without acquiring new required sections.
DEFAULT_UI_BINDINGS: dict[str, dict[str, tuple[str, ...]]] = {
    "popup": {"save": ("button:0",), "close": ("button:2",), "back": ("button:1",)},
    "state_slider": {"adjust": ("action:direction",)},
    "help": {
        "previous": ("dpad:up",),
        "next": ("dpad:down",),
        "scroll": ("action:throttle",),
        "tabs": ("action:direction",),
        "tab_previous": ("dpad:left",),
        "tab_next": ("dpad:right",),
    },
    "chooser": {
        "previous": ("dpad:up",),
        "next": ("dpad:down",),
        "select": ("button:0", "dpad:right"),
        "cancel": ("dpad:left",),
    },
    "catalog": {
        "previous": ("dpad:up",),
        "next": ("dpad:down",),
        "select": ("button:0", "dpad:right"),
        "back": ("dpad:left",),
        "jump_modifier": ("action:front_coupler",),
    },
    "switch_catalog": {
        "out": ("button:2", "dpad:left"),
        "thru": ("button:0", "dpad:right"),
        "edit": ("button:3",),
    },
    "route_catalog": {"edit": ("button:3",)},
    "accessory_catalog": {"edit": ("button:3",)},
    "relay_catalog": {
        "on": ("button:0", "dpad:right"),
        "off": ("button:2", "dpad:left"),
        "hold": ("button:1",),
        "edit": ("button:3",),
        "select": (),
        "back": (),
    },
    "lcs": {
        "previous": ("dpad:up",),
        "next": ("dpad:down",),
        "mark": ("dpad:right",),
        "revert": ("dpad:left",),
        "advance": ("button:0",),
        "back": ("button:1",),
        "scroll": ("action:throttle",),
        "scroll_pad": ("action:quilling_horn",),
    },
    "route_picker": {
        "previous": ("dpad:up",),
        "next": ("dpad:down",),
        "add": ("button:0", "dpad:right"),
        "cancel": ("dpad:left",),
        "clear": ("button:3",),
    },
    "route_builder": {
        "element_previous": ("dpad:left",),
        "element_next": ("dpad:right",),
        "elements": ("action:direction",),
        "out": ("button:3",),
        "thru": ("button:0",),
        "toggle_out": ("button:1",),
        "reorder_modifier": ("action:rear_coupler", "action:front_coupler"),
    },
    "accessory": {"back": ("button:1",)},
    "admin": {"modifier": ("action:rear_coupler",)},
    "list": {
        "scroll": ("action:throttle",),
        "scroll_pad": ("action:quilling_horn",),
        "ignore": ("action:direction",),
    },
}
UI_PARENTS = {name: "popup" for name in ("help", "chooser", "lcs", "route_picker", "route_builder", "state_slider")}
UI_PARENTS.update(
    {name: "catalog" for name in ("switch_catalog", "route_catalog", "accessory_catalog", "relay_catalog")}
)


@dataclass(frozen=True)
class UiBindings:
    """Resolved controls, shared by the legacy and Qt Deck frontends.

    Roles replace whole selector lists; null removes that role. Physical button
    selectors take priority over action selectors. Global actions bypass
    modal overrides, so emergency halt stays available.
    """

    contexts: Mapping[str, Mapping[str, tuple[str, ...]]] = field(
        default_factory=lambda: {name: dict(roles) for name, roles in DEFAULT_UI_BINDINGS.items()}
    )

    @classmethod
    def from_dict(cls, raw, known_actions: set[str]) -> UiBindings:
        if raw is None:
            return cls()
        if not isinstance(raw, Mapping):
            raise ValueError("ui must be an object")
        merged = {name: dict(roles) for name, roles in DEFAULT_UI_BINDINGS.items()}
        for context, overrides in raw.items():
            if context not in merged or not isinstance(overrides, Mapping):
                raise ValueError(f"Unknown or invalid UI context: {context!r}")
            for role, selectors in overrides.items():
                parent = UI_PARENTS.get(context, "")
                if role not in DEFAULT_UI_BINDINGS[context] and role not in DEFAULT_UI_BINDINGS.get(parent, {}):
                    raise ValueError(f"Unknown UI role: {context}.{role}")
                if selectors is None:
                    selectors = []
                if not isinstance(selectors, list) or not all(isinstance(s, str) for s in selectors):
                    raise ValueError(f"UI role {context}.{role} requires a list of selectors or null")
                for selector in selectors:
                    kind, _, value = selector.partition(":")
                    valid = (
                        (kind == "button" and value.isdecimal() and str(int(value)) == value)
                        or (kind == "dpad" and value in {"up", "down", "left", "right"})
                        or (kind == "action" and value in known_actions)
                    )
                    if not valid:
                        raise ValueError(f"Invalid UI selector: {selector!r}")
                merged[context][role] = tuple(selectors)
        # Older profiles could assign A or B as their popup Close key before
        # Save/Back defaults existed. Preserve that explicit assignment; users
        # can still configure all three roles and explicit collisions are errors.
        popup_overrides = raw.get("popup", {})
        explicitly_used = {selector for selectors in popup_overrides.values() if selectors for selector in selectors}
        for role in ("save", "back"):
            if role not in popup_overrides:
                merged["popup"][role] = tuple(
                    selector for selector in merged["popup"][role] if selector not in explicitly_used
                )
        result = cls(merged)
        for context in merged:
            seen: set[str] = set()
            for selectors in merged[context].values():
                if seen.intersection(selectors):
                    raise ValueError(f"Conflicting UI selectors in {context!r}")
                seen.update(selectors)
        return result

    def roles(self, context: str) -> dict[str, tuple[str, ...]]:
        roles = dict(self.contexts.get(context, {}))
        for role, selectors in self.contexts.get(UI_PARENTS.get(context, ""), {}).items():
            roles.setdefault(role, selectors)
        return roles

    def action(self, context: str, name: str, button: int | None = None) -> str | None:
        selectors = ([f"button:{button}"] if button is not None else []) + [
            "dpad:" + name.removeprefix("dpad_") if name.startswith("dpad_") else "action:" + name
        ]
        roles = self.roles(context)
        for selector in selectors:
            for role, controls in roles.items():
                if selector in controls:
                    return role
        return None

    @property
    def button_indices(self) -> frozenset[int]:
        return frozenset(
            int(selector.split(":", 1)[1])
            for roles in self.contexts.values()
            for selectors in roles.values()
            for selector in selectors
            if selector.startswith("button:")
        )

    def buttons_for(self, context: str, role: str, actions: Mapping[int, str]) -> frozenset[int]:
        return frozenset(
            button
            for button in set(actions) | self.button_indices
            if self.action(context, actions.get(button, "ui_control"), button) == role
        )
