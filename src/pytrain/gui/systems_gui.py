#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

from guizero import Text
from guizero.base import Widget

from ..db.sync_state import SyncState
from ..gui.component_state_gui import ComponentStateGui
from ..gui.state_based_gui import StateBasedGui
from ..protocol.command_req import CommandReq
from ..protocol.constants import PROGRAM_NAME, CommandScope
from ..protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum


class SystemsGui(StateBasedGui):
    def __init__(
        self,
        label: str = None,
        width: int = None,
        height: int = None,
        aggregator: ComponentStateGui = None,
        scale_by: float = 1.0,
        press_for: int = 3,
        exclude_unnamed: bool = True,
        screens: int | None = None,
        stand_alone: bool = True,
        parent=None,
        full_screen: bool = True,
        x_offset: int = 0,
        y_offset: int = 0,
    ) -> None:
        StateBasedGui.__init__(
            self,
            f"{PROGRAM_NAME} Administration",
            label,
            width,
            height,
            aggregator,
            enabled_bg="red",
            disabled_bg="lightgray",
            disabled_text="black",
            scale_by=scale_by,
            exclude_unnamed=exclude_unnamed,
            screens=screens,
            stand_alone=stand_alone,
            parent=parent,
            full_screen=full_screen,
            x_offset=x_offset,
            y_offset=y_offset,
        )
        self._press_for = press_for

    # noinspection PyTypeChecker
    def on_sync(self) -> None:
        if self._sync_state.is_synchronized():
            if self._sync_watcher:
                self._sync_watcher.shutdown()
                self._sync_watcher = None
            self._synchronized = True

            # get all target states; watch for state changes
            accs = self.get_target_states()  # should be just 1
            for acc in accs:
                self._states[acc.tmcc_id] = acc
            self._max_name_len = 12

            # start GUI
            self.start()

    def get_target_states(self) -> list[SyncState]:
        sync_state = self._state_store.get_state(CommandScope.SYNC, 99)
        return [sync_state] if sync_state else []

    def _get_target_states(self) -> None:
        # The admin panel is backed by the singleton SYNC state. It is intentionally
        # unnamed, so do not apply the generic exclude_unnamed component filter.
        for acc in self.get_target_states():
            self._states[(acc.tmcc_id, acc.scope)] = acc
        self._max_name_len = 12

    def is_active(self, state: SyncState) -> bool:
        return False

    def switch_state(self, pd: SyncState) -> None:
        pass

    def _make_state_button(self, pd: SyncState, row: int, col: int, **kwargs) -> tuple[list[Widget], int, int]:
        hold_threshold = kwargs.pop("hold_threshold", self._press_for)
        for w in {self.left_scroll_btn, self.right_scroll_btn, self.by_name, self.by_number}:
            w.hide()
        widgets: list[Widget] = []

        # make title label
        ts = int(round(23 * self._scale_by))
        title = Text(
            self.btn_box,
            text=self.version,
            grid=[col, row, 2, 1],
            size=ts,
            bold=True,
        )
        widgets.append(title)

        # make hold for
        row += 1
        title = Text(
            self.btn_box,
            text=f"Hold for {self._press_for} seconds",
            grid=[col, row, 2, 1],
            size=ts,
            color="red",
        )
        widgets.append(title)

        # make reload button
        row += 1
        self._make_button("Reload Base 3 State", TMCC1SyncCommandEnum.RESYNC, col, hold_threshold, pd, row, widgets)

        # make restart button
        row += 1
        self._make_button("Restart All Nodes", TMCC1SyncCommandEnum.RESTART, col, hold_threshold, pd, row, widgets)

        # make update button
        row += 1
        self._make_button(
            f"Update {PROGRAM_NAME} Software", TMCC1SyncCommandEnum.UPDATE, col, hold_threshold, pd, row, widgets
        )

        # make upgrade button
        row += 1
        self._make_button(
            "Upgrade Raspberry Pi Software", TMCC1SyncCommandEnum.UPGRADE, col, hold_threshold, pd, row, widgets
        )

        # spacer
        row += 1
        sp = int(round(10 * self._scale_by))
        spacer = Text(self.btn_box, text=" ", grid=[col, row], size=sp)
        widgets.append(spacer)

        # make reboot button
        row += 1
        self._make_button("Reboot All Nodes", TMCC1SyncCommandEnum.REBOOT, col, hold_threshold, pd, row, widgets)

        # make shutdown button
        row += 1
        btn, btn_h, btn_y = self._make_button(
            "Shutdown All Nodes", TMCC1SyncCommandEnum.SHUTDOWN, col, hold_threshold, pd, row, widgets
        )

        # noinspection PyTypeChecker
        self._state_buttons[pd.tmcc_id] = widgets
        return widgets, btn_h, btn_y

    def _make_button(self, text, cmd, col: int, hold_threshold, pd: SyncState, row: int, widgets: list[Widget]):
        btn, btn_h, btn_y = super()._make_state_button(
            pd, row, col, hold_threshold=hold_threshold, show_hold_progress=True
        )
        btn.text = text
        btn.on_hold = CommandReq(cmd).send
        self.set_button_inactive(btn)
        widgets.append(btn)
        return btn, btn_h, btn_y
