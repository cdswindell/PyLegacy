"""Retained Tk culvert GUI address binding."""

from typing import Any
from unittest.mock import patch
import pytest
from src.pytrain.accessories.accessory_registry import AccessoryRegistry
from src.pytrain.accessories.configured_accessory import ConfiguredAccessory
from src.pytrain.gui.accessories.accessory_base import AccessoryBase
from src.pytrain.gui.accessories.accessory_gui_catalog import AccessoryGuiCatalog


@pytest.fixture
def reg():
    registry = AccessoryRegistry.get()
    registry.reset_for_tests()
    return registry


@pytest.mark.parametrize(
    ("addresses", "expected"),
    [
        ({"tmcc_id": 60}, 60),
        ({"tmcc_ids": {"action": 61}}, 61),
        ({"tmcc_id": 60, "tmcc_ids": {"action": 61}}, 61),
    ],
)
def test_legacy_culvert_gui_binds_configured_address(
    reg: AccessoryRegistry, addresses: dict[str, Any], expected: int
) -> None:
    reg.bootstrap()
    configured = ConfiguredAccessory({"gui": "culvert", **addresses}, reg, AccessoryGuiCatalog())

    with patch.object(AccessoryBase, "__init__", return_value=None):
        gui = configured.create_gui(aggregator=None)

    # Inspect the resolved address without starting Tk or layout communication.
    # noinspection PyProtectedMember
    assert gui._action == expected
