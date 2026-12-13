"""Toolkit-independent configuration keys for registry-backed accessories."""

from dataclasses import dataclass

from .accessory_registry import AccessoryRegistry
from .accessory_type import AccessoryType


@dataclass(frozen=True)
class ConfigCatalogEntry:
    key: str
    accessory_type: AccessoryType


class AccessoryConfigCatalog:
    def entries(self) -> list[ConfigCatalogEntry]:
        registry = AccessoryRegistry.get()
        registry.bootstrap()
        return sorted(
            (ConfigCatalogEntry(registry.config_key_for_type(spec.type), spec.type) for spec in registry.all_specs()),
            key=lambda entry: entry.accessory_type.clean_title,
        )
