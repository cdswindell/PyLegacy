# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...controls.engine_add_session import (
    BaseReq as BaseReq,
    CONTROL_TYPE as CONTROL_TYPE,
    CompData as CompData,
    EngineAddSession as EngineAddSession,
    EngineData as EngineData,
    EngineState as EngineState,
    LOCO_TYPE as LOCO_TYPE,
    SOUND_TYPE as SOUND_TYPE,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...controls.engine_add_session", __package__)
