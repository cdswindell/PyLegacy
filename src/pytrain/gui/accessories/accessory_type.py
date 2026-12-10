# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...accessories.accessory_type import (
    AccessoryType as AccessoryType,
    Mixins as Mixins,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...accessories.accessory_type", __package__)
