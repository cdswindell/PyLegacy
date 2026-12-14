"""Retired metadata imports share core objects without duplicate editable files."""

from importlib import import_module
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("namespace", ["pytrain", "src.pytrain"])
@pytest.mark.parametrize(
    "module_name",
    [
        "accessory_registry",
        "accessory_type",
        "bootstrap_accessories",
        "config",
        "configured_accessory",
        "defs",
        "defs.base_defs",
        "defs.gas_station_defs",
        "defs.launch_pad_defs",
        "defs.milk_loader_defs",
    ],
)
def test_retired_metadata_import_is_the_authoritative_module(namespace, module_name):
    canonical = import_module(f"{namespace}.accessories.{module_name}")
    legacy = import_module(f"{namespace}.gui.accessories.{module_name}")
    assert legacy is canonical
    assert legacy.__file__ == canonical.__file__


def test_retired_metadata_source_files_are_absent():
    gui_directory = Path(__file__).resolve().parents[2] / "src/pytrain/gui/accessories"
    assert not (gui_directory / "defs").exists()
    for name in ("accessory_registry", "accessory_type", "bootstrap_accessories", "config", "configured_accessory"):
        assert not (gui_directory / f"{name}.py").exists()
    assert (gui_directory / "accessory_base.py").is_file()
    assert (gui_directory / "gas_station_gui.py").is_file()


def test_legacy_metadata_aliases_work_without_loading_a_gui():
    project = Path(__file__).resolve().parents[2]
    program = """
import importlib
import importlib.abc
import sys

sys.path[:0] = [sys.argv[1], sys.argv[1] + '/src']

class RejectGuiImports(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'tkinter', 'guizero'}:
            raise AssertionError('Metadata attempted to load GUI toolkit: ' + fullname)
        return None

sys.meta_path.insert(0, RejectGuiImports())
for namespace in ('pytrain', 'src.pytrain'):
    old = importlib.import_module(namespace + '.gui.accessories.accessory_registry')
    core = importlib.import_module(namespace + '.accessories.accessory_registry')
    assert old is core
    registry = old.AccessoryRegistry.get()
    registry.bootstrap()
    assert len(registry.all_specs()) == 14
    assert registry.get_spec('launch_pad').address_scope.name == 'ENGINE'
    legacy_definition = importlib.import_module(namespace + '.gui.accessories.defs.gas_station_defs')
    definition = importlib.import_module(namespace + '.accessories.defs.gas_station_defs')
    assert legacy_definition is definition
assert 'tkinter' not in sys.modules and 'guizero' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", program, str(project)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
