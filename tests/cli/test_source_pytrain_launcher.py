"""Source launchers and buttons files must share the canonical PyTrain package."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("working_directory", ["checkout", "elsewhere"])
def test_source_launcher_registers_qt_buttons_with_the_existing_runtime(tmp_path, working_directory):
    checkout = Path(__file__).resolve().parents[2]
    launcher = checkout / "cli" / "pytrain.py"
    # Embedded source preserves public standard-library module names.
    # noinspection SpellCheckingInspection
    program = r"""
import runpy
import sys
from pathlib import Path
from unittest.mock import Mock, patch

launcher = Path(sys.argv[1])
# Reproduce direct script execution: the script directory precedes PYTHONPATH.
sys.path.insert(0, str(launcher.parent))
entry = runpy.run_path(str(launcher), run_name="source_launcher_test")
from pytrain.cli.pytrain import PyTrain
from pytrain.protocol.constants import CommandScope

assert entry["PyTrain"] is PyTrain, "The launcher must use the Qt runtime's class"
assert hasattr(sys.modules["pytrain"], "__path__"), "pytrain must resolve to a package"
assert "src.pytrain.cli.pytrain" not in sys.modules, "Do not create a second runtime module"
runtime = Mock(spec=PyTrain)
namespace = {}
with patch.object(PyTrain, "current", return_value=runtime):
    exec("from pytrain_ui.qt import QtCabGui; cab = QtCabGui()", namespace)
cab = namespace["cab"]
runtime.register_startup_gui.assert_called_once_with(cab.run, cab.close)
assert cab.selection.scope is None
assert CommandScope.ENGINE.name == "ENGINE"
print("SOURCE_BUTTONS_OK")
"""
    result = subprocess.run(
        [sys.executable, "-c", program, str(launcher)],
        cwd=checkout if working_directory == "checkout" else tmp_path,
        env=dict(os.environ, PYTHONPATH=str(checkout)),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SOURCE_BUTTONS_OK" in result.stdout
