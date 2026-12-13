"""Legacy buttons scripts retain callback globals and observe one public broker."""

import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from src.pytrain import cab_selection
from src.pytrain.cli.pytrain import ButtonsFileLoader
from src.pytrain.protocol.constants import CommandScope


@pytest.fixture(autouse=True)
def selection_session():
    cab_selection.begin_session()
    yield
    cab_selection.close()


def test_buttons_loader_retains_imports_helpers_filename_and_runtime(tmp_path: Path, monkeypatch):
    path = tmp_path / "buttons.py"
    path.write_text(
        "from pytrain import cab_selection, CommandScope\n"
        "def engine_id(target):\n"
        "    return target.tmcc_id if target.scope is CommandScope.ENGINE else None\n"
        "def changed(target):\n"
        "    cab_selection.observations.append((engine_id(target), __file__, self._pytrain))\n"
        "stop = cab_selection.subscribe(changed)\n",
        encoding="utf-8",
    )
    observed = []
    monkeypatch.setattr(cab_selection, "observations", observed, raising=False)
    runtime = Mock()
    loader = ButtonsFileLoader(str(path), runtime)
    loader.join(timeout=5)
    assert not loader.is_alive()
    cab_selection.report_selection(CommandScope.ENGINE, 39)
    cab_selection.report_selection(CommandScope.TRAIN, 8)
    assert observed == [(39, str(path), runtime), (None, str(path), runtime)]


def test_source_buttons_imports_share_runtime_classes_without_global_module_aliases(tmp_path: Path):
    script = tmp_path / "identity.py"
    script.write_text(
        "import src.pytrain as source\n"
        "import pytrain as public\n"
        "from pytrain.selection import cab_selection\n"
        "from pytrain.protocol.constants import CommandScope\n"
        "from pytrain.db.component_state_store import ComponentStateStore\n"
        "from pytrain.cli.pytrain import PyTrain\n"
        "assert source.cab_selection is public.cab_selection is cab_selection\n"
        "assert CommandScope is source.CommandScope\n"
        "assert ComponentStateStore is source.ComponentStateStore\n"
        "assert PyTrain is source.PyTrain\n"
        "self._pytrain.verified = True\n",
        encoding="utf-8",
    )
    source = r"""
import importlib.abc
import sys
from types import SimpleNamespace
class BlockGui(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(("tkinter", "guizero", "PySide6", "pytrain_ui")):
            raise AssertionError("GUI dependency: " + fullname)
sys.meta_path.insert(0, BlockGui())
from src.pytrain.cli.pytrain import ButtonsFileLoader
before = {name: module for name, module in sys.modules.items() if name == "pytrain" or name.startswith("pytrain.")}
runtime = SimpleNamespace(verified=False)
loader = ButtonsFileLoader(sys.argv[1], runtime)
loader.join(timeout=5)
assert not loader.is_alive() and runtime.verified
after = {name: module for name, module in sys.modules.items() if name == "pytrain" or name.startswith("pytrain.")}
assert before == after
"""
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-c", source, str(script)],
        cwd=root,
        env=dict(os.environ, PYTHONPATH=str(root)),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
