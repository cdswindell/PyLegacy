# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ....accessories.defs.construction_defs import (
    AccessoryRegistry as AccessoryRegistry,
    AccessoryType as AccessoryType,
    AccessoryTypeSpec as AccessoryTypeSpec,
    DEFAULT_CONSTRUCTION as DEFAULT_CONSTRUCTION,
    OperationSpec as OperationSpec,
    PortBehavior as PortBehavior,
    VariantSpec as VariantSpec,
    _MOTION_IMAGE as _MOTION_IMAGE,
    _MOTION_TEXT as _MOTION_TEXT,
    _TITLES as _TITLES,
    _VARIANTS as _VARIANTS,
    aliases_from_legacy_key as aliases_from_legacy_key,
    dedup_preserve_order as dedup_preserve_order,
    print_registry_entry as print_registry_entry,
    register_construction as register_construction,
    variant_key_from_filename as variant_key_from_filename,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("....accessories.defs.construction_defs", __package__)
