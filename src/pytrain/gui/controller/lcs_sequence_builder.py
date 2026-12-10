# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...controls.lcs_sequence_builder import (
    Any as Any,
    CommandReq as CommandReq,
    LcsDevice as LcsDevice,
    LcsMode as LcsMode,
    LcsProgram as LcsProgram,
    List as List,
    MAX_TMCC_ID as MAX_TMCC_ID,
    Mapping as Mapping,
    PdiReq as PdiReq,
    Press as Press,
    _press_text as _press_text,
    build_program as build_program,
    dataclass as dataclass,
    field as field,
    included_presses as included_presses,
    max_base as max_base,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...controls.lcs_sequence_builder", __package__)
