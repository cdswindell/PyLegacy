# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ....accessories.defs.hobby_shop_defs import (
    ALIASES as ALIASES,
    AccessoryRegistry as AccessoryRegistry,
    AccessoryType as AccessoryType,
    AccessoryTypeSpec as AccessoryTypeSpec,
    DEFAULT_HOBBY_SHOP as DEFAULT_HOBBY_SHOP,
    OperationSpec as OperationSpec,
    PortBehavior as PortBehavior,
    VariantSpec as VariantSpec,
    _TITLES as _TITLES,
    _VARIANTS as _VARIANTS,
    aliases_from_legacy_key as aliases_from_legacy_key,
    dedup_preserve_order as dedup_preserve_order,
    extra_aliases_from_module as extra_aliases_from_module,
    print_registry_entry as print_registry_entry,
    register_hobby_shop as register_hobby_shop,
    variant_key_from_filename as variant_key_from_filename,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("....accessories.defs.hobby_shop_defs", __package__)
