"""Qt-independent layout panel names, accents, and pane configuration parsing."""

PANELS = {
    "power": ("Track Power", "#b28aff"),
    "switches": ("Switches", "#c1ccd8"),
    "routes": ("Routes", "#ff0000"),
    "accessories": ("Accessories", "#e5ac45"),
    "motors": ("Motor Control", "#9fe9e2"),
    "operating": ("Operating Accessories", "#c6a24e"),
    "admin": ("Manage PyTrain", "#62b8f0"),
    "launch": ("Launch Pad", "#b8a0f3"),
}


def panel_choices(value: str) -> tuple[str, ...]:
    """Normalize a comma-separated pane configuration without creating a runtime."""
    aliases = {label.casefold(): key for key, (label, _) in PANELS.items()}
    aliases.update(
        {
            "power districts": "power",
            "motors": "motors",
            "administration": "admin",
            "pytrain administration": "admin",
            "systems": "admin",
        }
    )
    result = []
    for item in value.split(","):
        key = aliases.get(item.strip().casefold(), item.strip().casefold())
        if key not in PANELS:
            raise ValueError(f"Unknown layout panel: {item!r}")
        if key not in result:
            result.append(key)
    if not result:
        raise ValueError("Each pane must contain at least one panel")
    return tuple(result)


def first_panel(value: str) -> str:
    """Accept one panel key or display label for the startup pane."""
    choices = panel_choices(value)
    if len(choices) != 1:
        raise ValueError("Specify exactly one first screen")
    return choices[0]


def initial_panels(panes: tuple[tuple[str, ...], ...], first_screen: str | None) -> tuple[tuple[str, ...], ...]:
    """Select the first pane's startup screen independently of menu ordering."""
    if first_screen is None:
        return panes
    selected = first_panel(first_screen)
    if not panes or selected not in panes[0]:
        raise ValueError("The first screen must be one of the first pane's configured panels")
    return ((selected, *(key for key in panes[0] if key != selected)), *panes[1:])
