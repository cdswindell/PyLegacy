#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from guizero import Box

from .accessory_base import AccessoryBase, S
from .accessory_gui import AccessoryGui
from ...accessories.accessory_type import AccessoryType
from ...db.accessory_state import AccessoryState
from ...utils.path_utils import find_file


class CulvertGui(AccessoryBase):
    ACCESSORY_TYPE = AccessoryType.CULVERT_HANDLER

    def __init__(
        self,
        action: int | None = None,
        variant: str = None,
        *,
        tmcc_id: int | None = None,
        aggregator: AccessoryGui = None,
    ):
        """
        Create a GUI to control a Lionel Command Control Culvert Loader/Unloader.

        :param int action:
            Legacy operation address. Takes precedence when both addresses are provided.

        :param int tmcc_id:
            TMCC ID of the culvert loader/unloader.

        :param str variant:
            Optional; Specifies the variant (Moose Pond, Dairymen's League, Mountain View).
        """

        address = action if action is not None else tmcc_id
        if address is None:
            raise TypeError("CulvertGui requires tmcc_id or action")
        self._action = address
        self._variant = variant
        self._action_button = None
        self._action_state = None
        self._action_image = None
        self._action_label = None

        # Main title + image + eject image (resolved in bind_variant)
        self._title: str | None = None
        self._image: str | None = None

        super().__init__(self._title, self._image, aggregator=aggregator)

    def bind_variant(self) -> None:
        """
        Resolve all metadata (title, main image, op images) via registry + configure_accessory().

        This keeps the public constructor signature stable while moving all metadata
        to your centralized registry/config pipeline.
        """
        self.configure_from_registry(
            self.ACCESSORY_TYPE,
            self._variant,
            tmcc_ids={"action": self._action},
        )

        # Pre-resolve action image
        self._action_image = find_file(self.config.image_for("action"))
        self._action_label = self.config.label_for("action")

    def get_target_states(self) -> list[S]:
        self._action_state = self.state_for("action")
        return [self._action_state]

    def is_active(self, state: AccessoryState) -> bool:
        if self._action_button and hasattr(self._action_button, "text_field"):
            if state.is_aux2_on:
                self._action_button.text_field.value = "Inactive"
            else:
                self._action_button.text_field.value = self._action_label
        return state.is_aux2_on

    def switch_state(self, state: AccessoryState) -> None:
        with self._cv:
            # LATCH behavior for power / conveyor
            self.toggle_latch(state)

    def build_accessory_controls(self, box: Box) -> None:
        assert self.config is not None
        max_text_len = len(self._action_label) + 2

        self._action_button = self.make_power_button(self._action_state, self._action_label, 0, max_text_len, box)
