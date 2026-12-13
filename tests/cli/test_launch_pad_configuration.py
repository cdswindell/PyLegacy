"""Configure named Launch Pads without importing a GUI toolkit."""

import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from src.pytrain.accessories.accessory_registry import AccessoryRegistry
from src.pytrain.accessories.accessory_type import AccessoryType
from src.pytrain.accessories.config_catalog import AccessoryConfigCatalog
from src.pytrain.accessories.configured_accessory import ConfiguredAccessory, ConfiguredAccessorySet

# Normalize the serialized CLI result before testing its file round trip.
# noinspection PyProtectedMember
from src.pytrain.cli.configure import _clean_accessory_list, prompt_accessory
from src.pytrain.protocol.constants import CommandScope


def test_launch_pad_prompt_and_json_round_trip(tmp_path: Path, monkeypatch):
    registry = AccessoryRegistry.get()
    registry.bootstrap()
    answers = iter(("Launch", "", "4", "East Launch Pad"))
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    configured = prompt_accessory(AccessoryConfigCatalog(), registry).to_dict()
    assert configured == {
        "gui": "launch",
        "type": "launch_pad",
        "variant": "launch_pad",
        "instance_id": "launch_launch_pad_39",
        "tmcc_id": 39,
        "track_id": 4,
        "display_name": "East Launch Pad",
    }
    kept, removed = _clean_accessory_list(
        [configured], registry=registry, validate_variants=True, drop_unknown_keys=True
    )
    assert kept == [configured] and not removed
    second = dict(configured, instance_id="west", tmcc_id=40, display_name="West Launch Pad")
    path = tmp_path / "accessories.json"
    path.write_text(json.dumps({"accessories": [configured, second]}), encoding="utf-8")
    loaded = ConfiguredAccessorySet.from_file(path)
    assert loaded.verify_config().valid
    assert [entry.label for entry in loaded.configured_all()] == ["East Launch Pad", "West Launch Pad"]
    assert loaded.configured_all()[0].raw["track_id"] == 4
    spec = registry.get_spec(AccessoryType.LAUNCH_PAD)
    assert (spec.presentation, spec.address_scope, spec.default_tmcc_id) == ("launch_pad", CommandScope.ENGINE, 39)
    assert spec.optional_addresses[0].scope == CommandScope.ACC
    assert all(
        operation.command.command_def.scope == CommandScope.ENGINE
        for operation in spec.operations
        if operation.command is not None
    )


@pytest.mark.parametrize("track_id", [None, True, 0, 100, "4"])
def test_launch_pad_rejects_invalid_optional_track_address(track_id):
    registry = AccessoryRegistry.get()
    registry.bootstrap()
    raw = {
        "gui": "launch",
        "type": "launch_pad",
        "variant": "launch_pad",
        "instance_id": "pad",
        "tmcc_id": 39,
        "track_id": track_id,
    }
    kept, removed = _clean_accessory_list([raw], registry=registry)
    assert not kept
    assert removed[0][1] == "track_id must be an integer between 1 and 99"


def test_launch_pad_configuration_imports_no_tk_or_gui_modules():
    source = r"""
import importlib.abc
import sys
from types import SimpleNamespace
class BlockGui(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(("tkinter", "guizero", "pytrain.gui")):
            raise AssertionError("GUI import: " + fullname)
sys.meta_path.insert(0, BlockGui())
from pytrain.cli.configure import prompt_accessory
from pytrain.accessories.config_catalog import AccessoryConfigCatalog
from pytrain.accessories.accessory_registry import AccessoryRegistry
registry = AccessoryRegistry.get()
registry.bootstrap()
assert any(entry.key == "launch" for entry in AccessoryConfigCatalog().entries())
assert registry.get_definition("launch_pad").variant.title == "Launch Pad"
"""
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-c", source],
        env=dict(os.environ, PYTHONPATH=str(root / "src")),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_launch_pad_file_verification_reports_invalid_scoped_addresses(tmp_path: Path):
    path = tmp_path / "accessories.json"
    path.write_text(
        json.dumps(
            {
                "accessories": [
                    {
                        "gui": "launch",
                        "type": "launch_pad",
                        "variant": "launch_pad",
                        "instance_id": "bad",
                        "tmcc_id": 0,
                        "track_id": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    result = ConfiguredAccessorySet.from_file(path).verify_config()
    assert not result.valid
    assert result.issue_count == 2
    assert any("track_id" in issue for issue in result.issues)
    assert any("tmcc_id" in issue for issue in result.issues)


def test_legacy_gui_specs_skip_launch_pad_and_preserve_other_accessories(tmp_path: Path, monkeypatch, caplog):
    registry = AccessoryRegistry.get()
    registry.bootstrap()
    entries = [
        {
            "gui": registry.config_key_for_type(spec.type),
            "type": spec.type.name,
            "variant": registry.default_variant(spec).key,
            "instance_id": spec.type.name,
            "display_name": spec.type.name,
            "tmcc_id": 39,
        }
        for spec in registry.all_specs()
    ]
    path = tmp_path / "accessories.json"
    path.write_text(json.dumps({"accessories": entries}), encoding="utf-8")
    loaded = ConfiguredAccessorySet.from_file(path)
    monkeypatch.setattr(
        ConfiguredAccessory, "build_gui_spec", lambda accessory, **_kwargs: SimpleNamespace(label=accessory.label)
    )
    specs = loaded.gui_specs()
    expected = sorted(entry["display_name"] for entry in entries if entry["type"] != "LAUNCH_PAD")
    assert [spec.label for spec in specs] == expected
    assert "requires the Qt presentation" in caplog.text
