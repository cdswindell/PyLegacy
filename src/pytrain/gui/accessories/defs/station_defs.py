# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ....accessories.defs.station_defs import (
    AccessoryRegistry as AccessoryRegistry,
    AccessoryType as AccessoryType,
    AccessoryTypeSpec as AccessoryTypeSpec,
    DEFAULT_STATION as DEFAULT_STATION,
    FLAVOR_BREWING as FLAVOR_BREWING,
    FLAVOR_FREIGHT as FLAVOR_FREIGHT,
    FLAVOR_PASSENGER as FLAVOR_PASSENGER,
    OperationSpec as OperationSpec,
    PortBehavior as PortBehavior,
    VariantSpec as VariantSpec,
    _BREWING_IMAGES as _BREWING_IMAGES,
    _FREIGHT_IMAGES as _FREIGHT_IMAGES,
    _PASSENGER_IMAGES as _PASSENGER_IMAGES,
    _TITLES as _TITLES,
    _VARIANTS as _VARIANTS,
    _aliases_from_legacy as _aliases_from_legacy,
    _flavor_for_image as _flavor_for_image,
    _load_on_image_for_flavor as _load_on_image_for_flavor,
    _variant_key_from_filename as _variant_key_from_filename,
    print_registry_entry as print_registry_entry,
    prune_non_unique_variant_aliases as prune_non_unique_variant_aliases,
    register_station as register_station,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("....accessories.defs.station_defs", __package__)
