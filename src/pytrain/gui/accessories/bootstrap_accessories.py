# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...accessories.bootstrap_accessories import (
    AccessoryRegistry as AccessoryRegistry,
    Any as Any,
    Callable as Callable,
    ThreadPoolExecutor as ThreadPoolExecutor,
    _import_register_fn as _import_register_fn,
    as_completed as as_completed,
    import_module as import_module,
    register_all_accessory_types as register_all_accessory_types,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...accessories.bootstrap_accessories", __package__)
