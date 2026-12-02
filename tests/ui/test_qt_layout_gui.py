"""The layout buttons-file interface reuses the runtime and main-thread hook."""

from unittest.mock import Mock

import pytest

from pytrain_ui.qt import gui as gui_module
from pytrain_ui.qt.controls_gui import QtControlsGui


@pytest.fixture
def runtime(monkeypatch):
    current = Mock()
    monkeypatch.setattr(gui_module.PyTrain, "current", Mock(return_value=current))
    return current


def test_layout_interface_registers_one_startup_hook_and_reuses_runtime(runtime, monkeypatch):
    app = pytest.importorskip("pytrain_ui.qt.app")
    run = Mock(return_value=0)
    monkeypatch.setattr(app, "_run", run)
    layout = QtControlsGui(
        screen_components=["Power Districts,Routes", ["Motors", "Accessories"]],
        width=1600,
        height=480,
        scale_by=1.25,
        columns=3,
    )
    runtime.register_startup_gui.assert_called_once_with(layout.run, layout.close)
    assert layout.run() == 0
    arguments = run.call_args.kwargs
    assert arguments["layout_panels"] == (("power", "routes"), ("motors", "accessories"))
    assert (arguments["width"], arguments["height"], arguments["deck"]) == (1600, 480, False)
    assert arguments["layout_scale_by"] == 1.25
    assert arguments["layout_columns"] == 3
    assert arguments["interface"] is layout
    runtime.shutdown.assert_not_called()


@pytest.mark.usefixtures("runtime")
def test_layout_interface_observes_scope_and_id_changes():
    layout = QtControlsGui()
    observer = Mock()
    unsubscribe = layout.subscribe(observer)
    layout.report_selection("ROUTE", 7)
    assert layout.scope.name == "ROUTE"
    assert layout.tmcc_id == 7
    observer.assert_called_once_with(layout.selection)
    layout.report_selection("ROUTE", 7)
    assert observer.call_count == 1
    unsubscribe()
    layout.report_selection("ACC", 26)
    assert observer.call_count == 1
    layout.close()


@pytest.mark.parametrize(
    "options",
    [
        {"screens": 0},
        {"columns": 0},
        {"columns": 5},
        {"scale_by": 0},
        {"scale_by": -1},
        {"scale_by": float("nan")},
        {"scale_by": float("inf")},
        {"first_screen": "unknown"},
        {"first_screen": "Routes", "screen_components": ["Motors"]},
        {"screens": 2, "screen_components": ["power"]},
        {"screen_components": []},
        {"screen_components": ["invalid"]},
        {"launch_tmcc_id": 0},
        {"launch_track_id": 100},
        {"width": 0},
    ],
)
def test_invalid_layout_options_do_not_register_a_gui(runtime, options):
    with pytest.raises(ValueError):
        QtControlsGui(**options)
    runtime.register_startup_gui.assert_not_called()


@pytest.mark.parametrize("first_screen", ["Routes", "routes", "ROUTES", f" {'Routes'.swapcase()} "])
def test_buttons_file_can_choose_its_initial_panel_on_the_existing_runtime(runtime, monkeypatch, first_screen):
    import pytrain_ui.qt as qt

    assert qt.QtControlsGui is QtControlsGui
    app = pytest.importorskip("pytrain_ui.qt.app")
    run = Mock(return_value=0)
    monkeypatch.setattr(app, "_run", run)
    layout = QtControlsGui(first_screen=first_screen, full_screen=False)
    runtime.register_startup_gui.assert_called_once_with(layout.run, layout.close)
    assert layout.run() == 0
    assert run.call_args.kwargs["layout_panels"][0][0] == "routes"
    assert run.call_args.kwargs["interface"] is layout
    runtime.shutdown.assert_not_called()
