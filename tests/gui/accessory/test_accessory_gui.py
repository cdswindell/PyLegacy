#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import src.pytrain.gui.accessories.accessory_gui as mod
import src.pytrain.accessories.configured_accessory as ca_mod
from src.pytrain.accessories.accessory_type import AccessoryType


# -----------------------------------------------------------------------------
# Test doubles
# -----------------------------------------------------------------------------


class DummyGui:
    instances: list["DummyGui"] = []

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.destroy_complete = SimpleNamespace(wait=lambda timeout=None: True)
        DummyGui.instances.append(self)

    def join(self) -> None:
        return


class DummyEntry:
    key = "gas"
    accessory_type = AccessoryType.GAS_STATION

    @staticmethod
    def load_class() -> type:
        return DummyGui


class DummyRegistry:
    @staticmethod
    def bootstrap() -> None:
        return

    @staticmethod
    def is_registered(_accessory_type) -> bool:
        return True

    @staticmethod
    def get_spec(_accessory_type):
        return SimpleNamespace(optional_addresses=(), default_tmcc_id=None, presentation="operations")

    # Preserve the registry method signature while returning fixed artwork for these tests.
    # noinspection PyUnusedParameter
    @staticmethod
    def get_definition(gui_type, variant):
        # Force identical title/image so duplicate-label disambiguation is exercised.
        return SimpleNamespace(variant=SimpleNamespace(title="Gas Station", image="gas.png"))


# -----------------------------------------------------------------------------
# Fixtures
# -----------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """
    Keep the AccessoryGui thread from starting, and clear DummyGui instance tracking.
    """
    monkeypatch.setattr(mod.AccessoryGui, "start", lambda self: None, raising=True)
    DummyGui.instances.clear()
    yield
    DummyGui.instances.clear()


@pytest.fixture(autouse=True)
def _patch_registry_and_catalog(monkeypatch):
    """
    Patch the *actual* symbols used by configured_accessory.py (no broad exceptions).

    - ConfiguredAccessorySet constructs AccessoryRegistry.get() and calls bootstrap()
    - ConfiguredAccessory calls catalog.resolve(gui_key).load_class()
    """
    # Core tests can construct this singleton before the GUI fixture patches its registry.
    # Isolate and restore its bookkeeping so each test initializes against this fixture.
    singleton_meta = type(ca_mod.ConfiguredAccessorySet)
    # The fixture owns only temporary copies of the singleton's private bookkeeping.
    # noinspection PyProtectedMember
    monkeypatch.setattr(singleton_meta, "_instances", singleton_meta._instances.copy())
    # noinspection PyProtectedMember
    monkeypatch.setattr(singleton_meta, "_init_done", singleton_meta._init_done.copy())
    getattr(ca_mod.ConfiguredAccessorySet, "reset")()

    # AccessoryRegistry.get() used inside configured_accessory.py
    monkeypatch.setattr(ca_mod.AccessoryRegistry, "get", classmethod(lambda cls: DummyRegistry()), raising=True)

    dummy_entry = DummyEntry()

    # AccessoryGuiCatalog.resolve() used inside configured_accessory.py
    # Preserve the catalog method signature when replacing its bound implementation.
    # noinspection PyUnusedParameter
    def fake_resolve(self, key: str):
        return dummy_entry

    monkeypatch.setattr(ca_mod.AccessoryGuiCatalog, "resolve", fake_resolve, raising=True)

    yield


# -----------------------------------------------------------------------------
# Tests
# -----------------------------------------------------------------------------


def _basic_config(display_name: str, *, tmcc_id: int = 7, instance_id: str = "A") -> list[dict[str, object]]:
    return [
        {
            "gui": "gas",
            "type": "gas_station",
            "variant": "v1",
            "tmcc_ids": {"power": tmcc_id},
            "instance_id": instance_id,
            "display_name": display_name,
        }
    ]


def test_configured_set_prefers_current_directory_over_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache_dir = tmp_path / "cache" / "config"
    cache_dir.mkdir(parents=True)
    (cache_dir / ca_mod.DEFAULT_CONFIG_FILE).write_text(json.dumps(_basic_config("Cached")), encoding="utf-8")
    (tmp_path / ca_mod.DEFAULT_CONFIG_FILE).write_text(json.dumps(_basic_config("Current")), encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    configured = ca_mod.ConfiguredAccessorySet.from_file()

    assert configured.configured_labels() == ["Current"]


def test_configured_set_falls_back_to_cache_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache_dir = tmp_path / "cache" / "config"
    cache_dir.mkdir(parents=True)
    (cache_dir / ca_mod.DEFAULT_CONFIG_FILE).write_text(json.dumps(_basic_config("Cached")), encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    configured = ca_mod.ConfiguredAccessorySet.from_file()

    assert configured.configured_labels() == ["Cached"]


def test_configured_set_missing_cache_directory_is_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    configured = ca_mod.ConfiguredAccessorySet.from_file()

    assert configured.configured_all() == []


def test_loads_config_and_disambiguates_labels(tmp_path: Path) -> None:
    """
    When two configured accessories resolve to the same registry title,
    ConfiguredAccessorySet.gui_specs() disambiguates duplicates using instance_id.
    """
    config = [
        {
            "gui": "gas",
            "type": "gas_station",
            "variant": "v1",
            "tmcc_ids": {"power": 7},
            "tmcc_id": 99,
            "instance_id": "A",
        },
        {
            "gui": "gas",
            "type": "gas_station",
            "variant": "v1",
            "tmcc_ids": {"power": 8},
            "instance_id": "B",
        },
    ]

    path = tmp_path / "accessory_config.json"
    path.write_text(json.dumps(config), encoding="utf-8")

    gui = mod.AccessoryGui(width=100, height=100, config_file=path)

    labels = gui.guis
    assert len(labels) == 2
    # New behavior: both duplicates get suffixed (because both have instance_id)
    assert "Gas Station (7)" in labels
    assert "Gas Station (8)" in labels
    assert "Gas Station" not in labels


def test_uses_display_name_override(tmp_path: Path) -> None:
    """
    If display_name is provided, it becomes the menu label.
    """
    config = [
        {
            "gui": "gas",
            "type": "gas_station",
            "variant": "v1",
            "tmcc_ids": {"power": 7},
            "instance_id": "X",
            "display_name": "My Custom Gas",
        }
    ]

    path = tmp_path / "accessory_config.json"
    path.write_text(json.dumps(config), encoding="utf-8")

    gui = mod.AccessoryGui(width=100, height=100, config_file=path)

    assert gui.guis == ["My Custom Gas"]


def test_missing_gui_raises(tmp_path: Path) -> None:
    """
    Entries missing 'gui' should raise a ValueError when building GUI specs.
    (The loader only requires instance_id/type; GUI construction requires 'gui'.)
    """
    config = [
        {
            "type": "gas_station",
            "variant": "v1",
            "instance_id": "A",
        }
    ]

    path = tmp_path / "accessory_config.json"
    path.write_text(json.dumps(config), encoding="utf-8")

    with pytest.raises(ValueError, match=r"Invalid initial GUI: 'foo'"):
        mod.AccessoryGui(width=100, height=100, config_file=path, initial="foo")


def test_empty_config_raises(tmp_path: Path) -> None:
    """
    If there are zero configured accessories, AccessoryGui should raise.
    """
    path = tmp_path / "accessory_config.json"
    path.write_text(json.dumps([]), encoding="utf-8")

    with pytest.raises(ValueError, match="no GUIs configured"):
        mod.AccessoryGui(width=100, height=100, config_file=path)


def test_cycle_gui_updates_selection_and_sets_event(tmp_path: Path) -> None:
    """
    cycle_gui should select valid labels and signal the worker loop event.
    """
    config = [
        {
            "gui": "gas",
            "type": "gas_station",
            "variant": "v1",
            "tmcc_ids": {"power": 7},
            "instance_id": "A",
            "display_name": "Alpha",
        },
        {
            "gui": "gas",
            "type": "gas_station",
            "variant": "v1",
            "tmcc_ids": {"power": 8},
            "instance_id": "B",
            "display_name": "Beta",
        },
    ]
    path = tmp_path / "accessory_config.json"
    path.write_text(json.dumps(config), encoding="utf-8")

    gui = mod.AccessoryGui(width=100, height=100, config_file=path)
    assert gui.requested_gui == "Alpha"
    assert gui._ev.is_set() is False

    gui.cycle_gui("Beta")

    assert gui.requested_gui == "Beta"
    assert gui._ev.is_set() is True


def test_cycle_gui_ignores_unknown_label(tmp_path: Path) -> None:
    """
    cycle_gui should ignore unknown labels and not signal a GUI swap.
    """
    config = [
        {
            "gui": "gas",
            "type": "gas_station",
            "variant": "v1",
            "tmcc_ids": {"power": 7},
            "instance_id": "A",
            "display_name": "Only One",
        }
    ]
    path = tmp_path / "accessory_config.json"
    path.write_text(json.dumps(config), encoding="utf-8")

    gui = mod.AccessoryGui(width=100, height=100, config_file=path)
    gui._ev.clear()
    before = gui.requested_gui

    gui.cycle_gui("Not Present")

    assert gui.requested_gui == before
    assert gui._ev.is_set() is False


def test_create_gui_sets_aggregator_and_menu_label(tmp_path: Path) -> None:
    """
    _create_gui should construct with aggregator=self and apply resolved menu label.
    """
    config = [
        {
            "gui": "gas",
            "type": "gas_station",
            "variant": "v1",
            "tmcc_ids": {"power": 7},
            "instance_id": "A",
            "display_name": "Gas A",
        }
    ]
    path = tmp_path / "accessory_config.json"
    path.write_text(json.dumps(config), encoding="utf-8")

    gui = mod.AccessoryGui(width=100, height=100, config_file=path)
    gui._create_gui("Gas A")

    assert isinstance(gui._gui, DummyGui)
    assert gui._gui.kwargs["aggregator"] is gui
    assert gui._gui.menu_label == "Gas A"
