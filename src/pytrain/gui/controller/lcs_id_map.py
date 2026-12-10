# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...controls.lcs_id_map import (
    Any as Any,
    Callable as Callable,
    CommandScope as CommandScope,
    LCS_SCOPES as LCS_SCOPES,
    LcsDevice as LcsDevice,
    LcsMode as LcsMode,
    LcsOccupant as LcsOccupant,
    List as List,
    TRAIN_LABEL as TRAIN_LABEL,
    TrainOccupant as TrainOccupant,
    _config_packet as _config_packet,
    _is_lcs_module as _is_lcs_module,
    _mode_of as _mode_of,
    _moniker as _moniker,
    _occupants_of_state as _occupants_of_state,
    _pdi_occupants as _pdi_occupants,
    _pdi_store as _pdi_store,
    _ports_of as _ports_of,
    _state_at as _state_at,
    _state_occupants as _state_occupants,
    _store as _store,
    _train_name as _train_name,
    dataclass as dataclass,
    device_for_pdi_device as device_for_pdi_device,
    devices_for_state as devices_for_state,
    occupant_of as occupant_of,
    occupants as occupants,
    occupants_of as occupants_of,
    overlaps as overlaps,
    reported_mode as reported_mode,
    train_overlaps as train_overlaps,
    trains as trains,
    trains_of as trains_of,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...controls.lcs_id_map", __package__)
