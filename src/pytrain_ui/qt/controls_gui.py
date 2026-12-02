"""Buttons-file entry point for the Qt single-screen and widescreen layout host."""

from collections.abc import Iterable
from math import isfinite

from .gui import QtCabGui
from .layout_config import PANELS, initial_panels, panel_choices


class QtControlsGui(QtCabGui):
    """Register layout panes on the existing runtime's main-thread startup hook."""

    def __init__(
        self,
        *,
        screen_components: Iterable[str | Iterable[str]] | None = None,
        screens: int | None = None,
        first_screen: str | None = None,
        scale_by: float = 1.0,
        columns: int | None = None,
        width: int = 800,
        height: int = 480,
        full_screen: bool | None = None,
        launch_tmcc_id: int = 39,
        launch_track_id: int | None = None,
    ):
        if not isfinite(scale_by) or scale_by <= 0:
            raise ValueError("The control scale must be finite and positive")
        if columns is not None and not 1 <= columns <= 4:
            raise ValueError("The preferred column count must be between 1 and 4")
        self._layout_columns = columns
        self._layout_scale_by = scale_by
        if screens is not None and screens < 1:
            raise ValueError("The number of layout panes must be positive")
        if not 1 <= launch_tmcc_id <= 99 or launch_track_id is not None and not 1 <= launch_track_id <= 99:
            raise ValueError("Launch Pad and track addresses must be between 1 and 99")
        if screen_components is None:
            panes = [tuple(PANELS)] * (screens or 1)
        else:
            panes = [panel_choices(value if isinstance(value, str) else ",".join(value)) for value in screen_components]
        if not panes or screens is not None and screens != len(panes):
            raise ValueError("The pane count must match screen_components")
        self._layout_panels = initial_panels(tuple(panes), first_screen)
        self._layout_launch_id = launch_tmcc_id
        self._layout_track_id = launch_track_id
        super().__init__(width=width, height=height, full_screen=full_screen, deck=False)
