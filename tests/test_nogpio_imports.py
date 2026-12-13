"""Core startup and accessory data must work with optional GUI/hardware imports blocked."""

import os
from pathlib import Path
import subprocess
import sys


def test_core_imports_without_gpio_or_tk(tmp_path):
    source = Path(__file__).resolve().parents[1] / "src"
    program = """
import importlib.abc
import sys

class RejectHardware(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'gpiozero', 'guizero', 'tkinter', 'RPLCD', 'luma', 'spidev', 'smbus2'}:
            raise ModuleNotFoundError(fullname)
        return None

sys.meta_path.insert(0, RejectHardware())
import pytrain
from pytrain.cli.pytrain import PyTrain
from pytrain.accessories.accessory_registry import AccessoryRegistry
from pytrain.accessories.configured_accessory import ConfiguredAccessory, ConfiguredAccessorySet
from pytrain.controls.lcs_device_registry import configurable_devices
from pytrain.controls.lcs_id_map import occupants
registry = AccessoryRegistry.get()
registry.bootstrap()
assert len(registry.all_specs()) == 14
assert registry.get_spec("launch_pad").presentation == "launch_pad"
accessory = ConfiguredAccessory({'gui': 'milk', 'tmcc_id': 10}, registry)
assert accessory.accessory_type.name == 'MILK_LOADER'
assert accessory.title
from pytrain.resources import gui_resource
assert gui_resource("fonts/digital-dream/DIGITALDREAM.ttf").is_file()
assert gui_resource("images/en-US_pycab_small.png").read_bytes().startswith(bytes.fromhex("89504e47"))
assert 'gpiozero' not in sys.modules
assert 'guizero' not in sys.modules
assert 'tkinter' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-c", program],
        cwd=tmp_path,
        env=dict(os.environ, PYTHONPATH=str(source)),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
