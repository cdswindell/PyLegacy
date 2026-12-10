# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ....accessories.defs.culvert_handler_defs import (
    ALIASES as ALIASES,
    AccessoryRegistry as AccessoryRegistry,
    AccessoryType as AccessoryType,
    AccessoryTypeSpec as AccessoryTypeSpec,
    DEFAULT_CULVERT as DEFAULT_CULVERT,
    FLAVOR_LOADER as FLAVOR_LOADER,
    FLAVOR_UNLOADER as FLAVOR_UNLOADER,
    OperationSpec as OperationSpec,
    PortBehavior as PortBehavior,
    TMCC1AuxCommandEnum as TMCC1AuxCommandEnum,
    VariantSpec as VariantSpec,
    _LOADERS as _LOADERS,
    _MOTION_IMAGE as _MOTION_IMAGE,
    _MOTION_TEXT as _MOTION_TEXT,
    _TITLES as _TITLES,
    _UNLOADERS as _UNLOADERS,
    _VARIANTS as _VARIANTS,
    _flavor_for_image as _flavor_for_image,
    aliases_from_legacy_key as aliases_from_legacy_key,
    dedup_preserve_order as dedup_preserve_order,
    extra_aliases_from_module as extra_aliases_from_module,
    print_registry_entry as print_registry_entry,
    prune_non_unique_variant_aliases as prune_non_unique_variant_aliases,
    register_culvert_handler as register_culvert_handler,
    variant_key_from_filename as variant_key_from_filename,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module(
    "....accessories.defs.culvert_handler_defs", __package__
)
