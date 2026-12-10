# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ....accessories.defs.smoke_fluid_loader_defs import (
    AccessoryRegistry as AccessoryRegistry,
    AccessoryType as AccessoryType,
    AccessoryTypeSpec as AccessoryTypeSpec,
    AnalogInputSpec as AnalogInputSpec,
    DEFAULT_OPERATION_REPEAT_MS as DEFAULT_OPERATION_REPEAT_MS,
    DEFAULT_SMOKE_LOADER as DEFAULT_SMOKE_LOADER,
    InputOrientation as InputOrientation,
    OperationSpec as OperationSpec,
    PortBehavior as PortBehavior,
    TMCC1AuxCommandEnum as TMCC1AuxCommandEnum,
    VariantSpec as VariantSpec,
    _TITLES as _TITLES,
    _VARIANTS as _VARIANTS,
    aliases_from_legacy_key as aliases_from_legacy_key,
    dedup_preserve_order as dedup_preserve_order,
    print_registry_entry as print_registry_entry,
    prune_non_unique_variant_aliases as prune_non_unique_variant_aliases,
    register_smoke_fluid_loader as register_smoke_fluid_loader,
    variant_key_from_filename as variant_key_from_filename,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module(
    "....accessories.defs.smoke_fluid_loader_defs", __package__
)
