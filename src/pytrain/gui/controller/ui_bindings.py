# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...controls.ui_bindings import (
    DEFAULT_UI_BINDINGS as DEFAULT_UI_BINDINGS,
    Mapping as Mapping,
    UI_PARENTS as UI_PARENTS,
    UiBindings as UiBindings,
    dataclass as dataclass,
    field as field,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...controls.ui_bindings", __package__)
