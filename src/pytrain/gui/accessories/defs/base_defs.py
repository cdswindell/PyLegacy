# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ....accessories.defs.base_defs import (
    Any as Any,
    Counter as Counter,
    Iterable as Iterable,
    Mapping as Mapping,
    Sequence as Sequence,
    T as T,
    TypeVar as TypeVar,
    VariantSpec as VariantSpec,
    _iter_alias_values as _iter_alias_values,
    _norm_alias as _norm_alias,
    _norm_key as _norm_key,
    aliases_from_legacy_key as aliases_from_legacy_key,
    dedup_preserve_order as dedup_preserve_order,
    extra_aliases_from_module as extra_aliases_from_module,
    norm_text as norm_text,
    print_registry_entry as print_registry_entry,
    prune_non_unique_variant_aliases as prune_non_unique_variant_aliases,
    replace as replace,
    variant_key_from_filename as variant_key_from_filename,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("....accessories.defs.base_defs", __package__)
