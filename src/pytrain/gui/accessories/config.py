# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...accessories.config import (
    AccessoryDefinition as AccessoryDefinition,
    AccessoryRegistry as AccessoryRegistry,
    Any as Any,
    ConcreteAccessory as ConcreteAccessory,
    ConfiguredOperation as ConfiguredOperation,
    Mapping as Mapping,
    PortBehavior as PortBehavior,
    _norm as _norm,
    configure_accessory as configure_accessory,
    dataclass as dataclass,
    log as log,
    logging as logging,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...accessories.config", __package__)
