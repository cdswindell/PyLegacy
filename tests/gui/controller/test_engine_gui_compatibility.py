from __future__ import annotations

from concurrent.futures import Future
from types import SimpleNamespace

import pytest

import src.pytrain.gui.controller.engine_gui as mod
from src.pytrain.gui.controller.engine_gui_conf import ENTER_KEY

from src.pytrain.protocol.constants import CommandScope
from src.pytrain.selection import CabSelection, CabSelectionMonitor
from src.pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from src.pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum


def _initialize_selection_state(gui: mod.EngineGui) -> None:
    """Match constructor-owned selection state in GUI doubles created with __new__."""
    vars(gui).update(
        _selection_monitor=CabSelectionMonitor(),
        _selection_ready=False,
        _transition_depth=0,
        _options_rebuild_pending=False,
        scope=CommandScope.ENGINE,
        _scope_tmcc_ids={CommandScope.ENGINE: 0},
    )


def _remote_speed_gui(monkeypatch, remote=True):
    state = SimpleNamespace(
        is_remote_ramping=remote, is_legacy=True, is_cab1=False, tmcc_id=7, scope=CommandScope.ENGINE
    )
    gui = mod.EngineGui.__new__(mod.EngineGui)
    monkeypatch.setattr(mod.EngineGui, "throttle_state", property(lambda _self: state))
    calls = []
    gui.clear_throttle = lambda: calls.append("clear")
    gui.submit_request = lambda req, **_kwargs: calls.append(req)
    monkeypatch.setattr(mod, "RampSpeedReq", lambda *args: ("ramp", args))
    monkeypatch.setattr(mod, "RampSpeedDialogReq", lambda *args: ("dialog", args))
    return gui, state, calls


@pytest.mark.parametrize("speed", [45, "SPEED_NORMAL", "SPEED_NORMAL, SPEED_FAST"])
def test_remote_claim_blocks_speed_requests_and_allows_fresh_request_after_release(monkeypatch, speed) -> None:
    gui, state, calls = _remote_speed_gui(monkeypatch)
    gui.on_speed_command(speed)
    assert calls == ["clear"]
    state.is_remote_ramping = False
    gui.on_speed_command(speed)
    assert len(calls) == 2
    assert calls[-1][0] in {"ramp", "dialog"}


def test_remote_claim_does_not_block_emergency_stop_speed_mapping(monkeypatch) -> None:
    gui, state, calls = _remote_speed_gui(monkeypatch)
    gui.on_engine_command = lambda command, **kwargs: calls.append((command, kwargs))
    gui.on_speed_command("EMERGENCY_STOP")
    assert calls == [("EMERGENCY_STOP", {"state": state, "scope": state.scope})]
    assert state.is_ramping is False


@pytest.mark.parametrize("stage", ["construct", "submit"])
def test_ramp_rejection_race_does_not_raise_from_speed_callback(monkeypatch, stage) -> None:
    gui, state, calls = _remote_speed_gui(monkeypatch, remote=False)

    def reject(*_args):
        state.is_remote_ramping = True
        raise ValueError("Ramp owned by another process")

    if stage == "construct":
        monkeypatch.setattr(mod, "RampSpeedReq", reject)
    else:
        gui.submit_request = reject
    gui.on_speed_command(45)
    assert calls == ["clear"]


@pytest.mark.parametrize("command", ["BOOST_SPEED", "BRAKE_SPEED", "ABSOLUTE_SPEED", "RELATIVE_SPEED", "RAMP_SPEED"])
def test_remote_claim_blocks_commands_that_bypass_the_speed_callback(monkeypatch, command) -> None:
    gui, state, calls = _remote_speed_gui(monkeypatch)
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    assert gui.do_engine_command(7, command, 1, state.scope, False, False, 2, state) is False
    assert calls == ["clear"]


@pytest.mark.parametrize("stage", ["construct", "submit"])
def test_mapped_speed_rejection_race_does_not_raise_from_command_callback(monkeypatch, stage) -> None:
    gui, state, calls = _remote_speed_gui(monkeypatch, remote=False)

    def reject(*_args, **_kwargs):
        state.is_remote_ramping = True
        raise ValueError("Ramp owned by another process")

    if stage == "construct":
        monkeypatch.setattr(mod.CommandReq, "build", reject)
    else:
        gui.submit_request = reject
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    assert gui.do_engine_command(7, "ABSOLUTE_SPEED", 45, state.scope, False, False, 2, state) is False
    assert calls == ["clear"]


@pytest.mark.parametrize(
    "command", ["RESET", "FORWARD_DIRECTION", "REVERSE_DIRECTION", "STOP_IMMEDIATE", "SHUTDOWN_IMMEDIATE"]
)
def test_remote_claim_does_not_block_safety_command_dispatch(monkeypatch, command) -> None:
    gui, state, calls = _remote_speed_gui(monkeypatch)
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    assert gui.do_engine_command(7, command, 0, state.scope, False, False, 2, state) is True
    assert len(calls) == 1
    assert isinstance(calls[0], mod.CommandReq)


class _ImmediateExecutor:
    @staticmethod
    def submit(_callable) -> Future:
        future = Future()
        future.set_result(None)
        return future


class _Widget:
    def __init__(self, master, *_args, **kwargs) -> None:
        self.master = master
        self.kwargs = kwargs
        self.width = kwargs.get("width")
        self.pack_configs = []
        self.grid_configs = []
        self.grid_columns = []
        self.grid_propagates = []
        self.tk_configs = []
        self.tk = SimpleNamespace(
            winfo_width=lambda: 600,
            winfo_height=lambda: 100,
            config=lambda **tk_config: self.tk_configs.append(tk_config),
            pack_configure=lambda **config: self.pack_configs.append(config),
            pack_propagate=lambda _value: None,
            grid_propagate=lambda _value: self.grid_propagates.append(_value),
            grid_columnconfigure=lambda column, **config: self.grid_columns.append((column, config)),
            grid_configure=lambda **config: self.grid_configs.append(config),
        )

    def hide(self) -> None:
        pass


def test_default_constructor_preserves_standalone_portrait_options(monkeypatch: pytest.MonkeyPatch) -> None:
    base_init: dict[str, object] = {}

    def fake_base_init(_self, **kwargs) -> None:
        base_init.update(kwargs)
        _self.width = 600
        _self.button_size = 100
        _self.title = "Engine/Train Control"
        _self._executor = _ImmediateExecutor()

    accessories = SimpleNamespace(path=None)
    monkeypatch.setattr(mod.GuiZeroBase, "__init__", fake_base_init)
    monkeypatch.setattr(mod.EngineGui, "init_complete", lambda _self: None)
    monkeypatch.setattr(mod.EngineGui, "_accessory_config_signature", lambda _self, _path: ("", False, None, None))
    monkeypatch.setattr(mod, "PopupManager", lambda host: SimpleNamespace(host=host))
    monkeypatch.setattr(mod, "ImagePresenter", lambda host: SimpleNamespace(host=host))
    monkeypatch.setattr(mod, "ControllerView", lambda host: SimpleNamespace(host=host))
    monkeypatch.setattr(mod, "KeypadView", lambda host: SimpleNamespace(host=host))
    monkeypatch.setattr(mod.ConfiguredAccessorySet, "from_file", lambda *_args, **_kwargs: accessories)
    monkeypatch.setattr(mod, "ConfiguredAccessoryAdapterProvider", lambda configured, host: (configured, host))

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyArgumentList,PyNoneFunctionAssignment
    gui = mod.EngineGui()

    assert base_init == {
        "title": "Engine GUI",
        "width": None,
        "height": None,
        "enabled_bg": "green",
        "disabled_bg": "white",
        "enabled_text": "black",
        "disabled_text": "lightgrey",
        "active_bg": "green",
        "inactive_bg": "#f7f7f7",
        "scale_by": 1.5,
        "full_screen": True,
        "x_offset": 0,
        "y_offset": 0,
    }
    assert "stand_alone" not in base_init
    assert gui.scope == CommandScope.ENGINE
    assert gui.initial is None
    assert gui.repeat == 2
    assert gui.num_recents == 5
    assert gui.auto_scroll is True
    assert gui.enable_editing is True


def test_standalone_emergency_row_keeps_local_halt_and_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    widgets: list[_Widget] = []

    def make_widget(master, **kwargs):
        widget = _Widget(master, **kwargs)
        widgets.append(widget)
        return widget

    monkeypatch.setattr(mod, "Box", make_widget)
    monkeypatch.setattr(mod, "Text", make_widget)
    monkeypatch.setattr(mod, "HoldButton", make_widget)
    app = SimpleNamespace(tk=SimpleNamespace(update_idletasks=lambda: None))
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._app = app
    gui.width = 600
    gui.text_pad_x = 20
    gui.text_pad_y = 20
    gui.s_20 = 30
    gui.border_size = 3
    gui._scale_factor = 1.0

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui.make_emergency_buttons(app)

    assert gui.emergency_box.master is app
    assert gui.halt_btn.kwargs == {
        "text": mod.HALT_KEY,
        "grid": [0, 1],
        "align": "top",
        # The colored border is drawn outside the padding, so it comes out of the
        # padding: 17 + a 3px border is the 20 the row was laid out with.
        "padx": 17,
        "pady": 17,
        "width": 11,
        "bg": "red",
        "text_bold": True,
        "text_size": 30,
        "command": gui.on_keypress,
        "args": [mod.HALT_KEY],
    }
    # HALT is red and Reset gray, and macOS paints neither face, so both wear their
    # color as a border instead (see HoldButton.border_color).
    assert gui.halt_btn.border_thickness == 3
    assert gui.reset_btn.border_thickness == 3
    assert gui.reset_btn.kwargs["text"] == "Reset"
    assert gui.reset_btn.kwargs["enabled"] is False
    assert gui.reset_btn.kwargs["on_press"] == (gui.on_engine_command, ["RESET"])
    assert gui.reset_btn.kwargs["on_repeat"] == (gui.on_engine_command, ["RESET"])
    assert gui.reset_btn.kwargs["repeat_interval"] == pytest.approx(0.1)
    assert widgets[0] is gui.emergency_box


def test_halt_command_is_dispatched_immediately_on_calling_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui.scope = CommandScope.ENGINE
    gui._scope_tmcc_ids = {CommandScope.ENGINE: 0}
    halt = SimpleNamespace(send_calls=0)
    halt.send = lambda: setattr(halt, "send_calls", halt.send_calls + 1)
    monkeypatch.setitem(mod.KEY_TO_COMMAND, mod.HALT_KEY, halt)
    gui.submit_request = lambda *_args, **_kwargs: pytest.fail("Halt must not be queued")

    gui.do_command(mod.HALT_KEY)

    assert halt.send_calls == 1


def test_engine_command_splits_targets_and_preserves_dispatch_order() -> None:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui.scope = CommandScope.ENGINE
    gui.repeat = 2
    gui._scope_tmcc_ids = {CommandScope.ENGINE: 17}
    gui._state_store = SimpleNamespace(get_state=lambda *_args: None)
    gui.tmcc_id_text = SimpleNamespace(value="0017")
    dispatched: list[tuple] = []
    gui.do_engine_command = lambda *args: dispatched.append(args)

    gui.on_engine_command("HORN, BELL", data=3, repeat=4)

    assert [call[1] for call in dispatched] == ["HORN", "BELL"]
    assert [call[8] for call in dispatched] == [0.0, 0.1]
    assert all(call[0] == 17 for call in dispatched)
    assert all(call[2] == 3 and call[6] == 4 for call in dispatched)


def _horn_gui() -> "mod.EngineGui":
    # A bare EngineGui with only the state do_engine_command touches for the
    # horn path, plus a recording submit_request so we can inspect the resolved
    # command.
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui.scope = CommandScope.ENGINE
    gui.repeat = 1
    gui._scope_tmcc_ids = {CommandScope.ENGINE: 5}
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyUnresolvedReferences
    gui.submitted = []
    gui.submit_request = lambda cmd, repeat=None, delay=0.0: gui.submitted.append(cmd)
    return gui


def test_horn_command_sounds_quilling_horn_with_intensity_for_legacy_engine() -> None:
    # The trackpad/trigger horn sends the HORN_COMMAND fallback list with the
    # drag intensity. A Legacy (TMCC2) engine must resolve it to the Quilling
    # Horn, honoring the 0..15 intensity.
    gui = _horn_gui()
    state = SimpleNamespace(is_legacy=True, tmcc_id=5, scope=CommandScope.ENGINE)

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui.on_engine_command(["QUILLING_HORN", "BLOW_HORN_ONE"], data=15, state=state)

    assert len(gui.submitted) == 1
    assert gui.submitted[0].command is TMCC2EngineCommandEnum.QUILLING_HORN
    assert gui.submitted[0].data == 15


def test_horn_command_falls_back_to_blow_horn_for_non_legacy_engine() -> None:
    # A non-Legacy (TMCC1/Cab-1) engine has no Quilling Horn, so the fallback
    # list must fall through to the plain Blow Horn (the intensity is ignored).
    gui = _horn_gui()
    state = SimpleNamespace(is_legacy=False, tmcc_id=5, scope=CommandScope.ENGINE)

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui.on_engine_command(["QUILLING_HORN", "BLOW_HORN_ONE"], data=15, state=state)

    assert len(gui.submitted) == 1
    assert gui.submitted[0].command is TMCC1EngineCommandEnum.BLOW_HORN_ONE


@pytest.mark.parametrize("alias, real", sorted(mod.COMMAND_ALIASES.items()))
def test_an_aliased_button_sends_exactly_what_the_button_it_copies_sends(
    alias: str, real: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The extra function column beside the sliders repeats buttons that are already on screen,
    # so each of its cells is registered under a name of its own -- a name no command enum
    # knows. Unresolved, every one of them dispatches nothing at all, silently.
    state = SimpleNamespace(is_legacy=True, tmcc_id=5, scope=CommandScope.ENGINE)

    # Which enum each name resolves to is the whole question here, and some of these are
    # sequence commands, which reach for the component state store the moment one is really
    # built. So the build is recorded instead of performed; the resolution above it is untouched.
    def record(command, address=None, data=0, scope=None):
        return SimpleNamespace(command=command, address=address, data=data, scope=scope)

    monkeypatch.setattr(mod.CommandReq, "build", record)
    aliased, original = _horn_gui(), _horn_gui()

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    aliased.on_engine_command(alias, state=state)
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    original.on_engine_command(real, state=state)

    assert original.submitted, f"{real} is not a command this panel can send"
    assert [cmd.command for cmd in aliased.submitted] == [cmd.command for cmd in original.submitted]


def test_a_command_that_is_not_an_alias_is_passed_through_untouched() -> None:
    # The table is consulted on every dispatch, so anything it does not know has to come out the
    # far side exactly as it went in.
    assert mod.EngineGui.resolve_command_alias("BLOW_HORN_ONE") == "BLOW_HORN_ONE"
    assert mod.EngineGui.resolve_command_alias("SHUTDOWN_IMMEDIATE_WIDE") == "SHUTDOWN_IMMEDIATE"


def test_destroy_gui_releases_standalone_subscriptions_and_widget_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._accessory_config_watcher_future = None
    gui._accessory_overlay_prewarm_generation = 0
    gui.engine_ops_cells = {"key": object()}
    gui.box = object()
    gui.acc_box = object()
    gui._image = object()
    calls: list[object] = []
    gui.clear_cache = lambda: calls.append("clear_cache")
    dispatcher = SimpleNamespace(
        unsubscribe_create=lambda target: calls.append(("create", target)),
        unsubscribe_delete=lambda target: calls.append(("delete", target)),
    )
    monkeypatch.setattr(mod.PdiDispatcher, "is_built", staticmethod(lambda: True))
    monkeypatch.setattr(mod.PdiDispatcher, "get", staticmethod(lambda: dispatcher))

    gui.destroy_gui()

    assert calls == [("create", gui), ("delete", gui), "clear_cache"]
    assert gui.engine_ops_cells == {}
    assert gui.box is None
    assert gui.acc_box is None
    assert gui._image is None


def test_embedded_constructor_uses_parent_root_and_owner_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    base_init: dict[str, object] = {}
    attached: list[object] = []
    app = object()
    pane = object()
    sync_state = object()
    owner = SimpleNamespace(app=app, sync_state=sync_state)

    def fake_base_init(_self, **kwargs) -> None:
        base_init.update(kwargs)
        _self.width = kwargs["width"]
        _self.button_size = 100
        _self.title = "Engine/Train Control"
        _self._executor = _ImmediateExecutor()

    accessories = SimpleNamespace(path=None)
    monkeypatch.setattr(mod.GuiZeroBase, "__init__", fake_base_init)
    monkeypatch.setattr(mod.GuiZeroBase, "attach_to_parent_queue", lambda _self, parent: attached.append(parent))
    monkeypatch.setattr(mod.EngineGui, "init_complete", lambda _self: None)
    monkeypatch.setattr(mod.EngineGui, "_accessory_config_signature", lambda _self, _path: ("", False, None, None))
    monkeypatch.setattr(mod, "PopupManager", lambda host: SimpleNamespace(host=host))
    monkeypatch.setattr(mod, "ImagePresenter", lambda host: SimpleNamespace(host=host))
    monkeypatch.setattr(mod, "ControllerView", lambda host: SimpleNamespace(host=host))
    monkeypatch.setattr(mod, "KeypadView", lambda host: SimpleNamespace(host=host))
    monkeypatch.setattr(mod.ConfiguredAccessorySet, "from_file", lambda *_args, **_kwargs: accessories)
    monkeypatch.setattr(mod, "ConfiguredAccessoryAdapterProvider", lambda configured, host: (configured, host))

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyArgumentList,PyNoneFunctionAssignment
    gui = mod.EngineGui(
        width=620,
        height=720,
        stand_alone=False,
        parent=pane,
        parent_gui=owner,
        compact=True,
        show_halt=False,
    )

    assert base_init["stand_alone"] is False
    assert gui.app is app
    assert gui.root is pane
    assert gui.compact is True
    assert gui.show_halt is False
    assert gui.sync_state is sync_state
    assert attached == [owner]


@pytest.mark.parametrize(
    ("stand_alone", "parent", "parent_gui"),
    [
        (True, object(), None),
        (False, None, SimpleNamespace(app=object())),
        (False, object(), None),
    ],
)
def test_invalid_embedded_parent_combinations_are_rejected(stand_alone, parent, parent_gui) -> None:
    with pytest.raises(ValueError):
        # This test substitutes lightweight state/widgets and records calls without a live Tk application.
        # noinspection PyArgumentList
        mod.EngineGui(stand_alone=stand_alone, parent=parent, parent_gui=parent_gui)


def test_embedded_emergency_row_can_hide_halt_without_removing_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    widgets: list[_Widget] = []

    def make_widget(master, **kwargs):
        widget = _Widget(master, **kwargs)
        widgets.append(widget)
        return widget

    monkeypatch.setattr(mod, "Box", make_widget)
    monkeypatch.setattr(mod, "Text", make_widget)
    monkeypatch.setattr(mod, "HoldButton", make_widget)
    app = SimpleNamespace(tk=SimpleNamespace(update_idletasks=lambda: None))
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._app = app
    gui.width = 600
    gui.text_pad_x = 20
    gui.text_pad_y = 20
    gui.s_20 = 30
    gui.s_18 = 27
    gui.border_size = 3
    gui._scale_factor = 1.0
    gui._show_halt = False
    gui._compact = False

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui.make_emergency_buttons(object())

    assert gui.halt_btn is None
    assert gui.reset_btn.kwargs["text"] == "Reset"
    assert [widget.kwargs.get("text") for widget in widgets].count("Reset") == 1


def test_compact_emergency_row_uses_short_actions_and_minimal_padding(monkeypatch: pytest.MonkeyPatch) -> None:
    widgets: list[_Widget] = []

    def make_widget(master, **kwargs):
        widget = _Widget(master, **kwargs)
        widgets.append(widget)
        return widget

    monkeypatch.setattr(mod, "Box", make_widget)
    monkeypatch.setattr(mod, "Text", make_widget)
    monkeypatch.setattr(mod, "HoldButton", make_widget)
    app = SimpleNamespace(tk=SimpleNamespace(update_idletasks=lambda: None))
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._app = app
    gui.width = 632
    gui.text_pad_x = 20
    gui.text_pad_y = 20
    gui.s_20 = 18
    gui.s_18 = 16
    gui.border_size = 3
    gui._scale_factor = 1.0
    gui._show_halt = False
    gui._compact = True
    gui._linked_car_transfer = object()

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui.make_emergency_buttons(object())

    # 1 + a 3px colored border is the 4 the compact row is laid out with, the border
    # being drawn outside the padding.
    assert gui.reset_btn.kwargs["padx"] == 1
    assert gui.reset_btn.kwargs["pady"] == 1
    assert gui.reset_btn.border_thickness == 3
    assert gui.linked_cars_btn.kwargs["text"] == "Cars..."
    assert gui.linked_cars_btn.kwargs["padx"] == 1
    assert gui.linked_cars_btn.border_thickness == 3
    assert [widget.kwargs.get("text") for widget in widgets].count(" ") == 0
    assert gui.emergency_box.pack_configs == [{"fill": "x", "expand": False}]
    # The emergency box is a grid container, so it must disable grid propagation
    # (not just pack propagation) to hold its full width and let the column
    # weights stretch the action buttons across the whole row.
    assert gui.emergency_box.grid_propagates == [False]
    assert gui.reset_btn.grid_configs == [{"sticky": "ew"}]
    assert gui.linked_cars_btn.grid_configs == [{"sticky": "ew"}]


@pytest.mark.parametrize(
    "compact, scale, expected_height",
    [(False, 1.0, 34), (False, 0.9, 30), (True, 0.9, 36)],
)
def test_scope_row_wears_its_color_as_a_border_without_taking_more_room(
    monkeypatch: pytest.MonkeyPatch,
    compact: bool,
    scale: float,
    expected_height: int,
) -> None:
    # The selected scope is signaled by color alone, which macOS will not paint on a
    # button's face, so the border carries it. Each button occupies a fifth of the panel and the
    # border extends beyond the configured dimensions. Subtract those pixels from the button:
    # five borders' worth of growth would push the row past the panel.
    widgets: list[_Widget] = []
    images: list[SimpleNamespace] = []

    def make_widget(master, **kwargs):
        widget = _Widget(master, **kwargs)
        widgets.append(widget)
        return widget

    def make_image(**kwargs):
        image = SimpleNamespace(**kwargs)
        images.append(image)
        return image

    monkeypatch.setattr(mod, "Box", make_widget)
    monkeypatch.setattr(mod, "HoldButton", make_widget)
    monkeypatch.setattr(mod.tk, "PhotoImage", make_image)
    selected: list[CommandScope] = []
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui.scope_box = None
    gui.scope_size = 96  # a 480 wide panel, five scopes across
    gui._scale_by = scale
    gui._compact = compact
    gui.border_size = 3
    gui.s_18 = 18
    gui._btn_images = []
    gui._scope_buttons = {}
    gui._scope_tmcc_ids = {}
    gui.scope = CommandScope.ENGINE
    gui.on_scope = lambda selection: selected.append(selection)

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui.make_scope(object())

    assert set(gui._scope_buttons) == {
        CommandScope.ACC,
        CommandScope.SWITCH,
        CommandScope.ROUTE,
        CommandScope.TRAIN,
        CommandScope.ENGINE,
    }
    for scope, button in gui._scope_buttons.items():
        assert button.border_thickness == 3, scope
        (config,) = button.tk_configs
        # The borders stay inside the budget, including the compact row's extra 6px.
        assert config["width"] == 90, scope
        assert config["height"] == expected_height, scope
        # The blank image is what sizes the button in pixels, so it has to match the face
        # the border leaves rather than the one it was drawn around.
        assert config["image"] is images[0]
    assert [(image.width, image.height) for image in images] == [(90, expected_height)]
    # Still ends by highlighting the scope in force, which is what paints the border.
    assert selected == [CommandScope.ENGINE]


def test_compact_info_text_expands_vertically_within_road_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "Box", _Widget)
    monkeypatch.setattr(mod, "TitleBox", _Widget)
    monkeypatch.setattr(mod, "Text", _Widget)
    monkeypatch.setattr(mod, "ScrollingText", _Widget)
    monkeypatch.setattr(mod, "Picture", _Widget)
    # A detector is attached to the image and to the container owning the margin
    # beside it; the latter passes a should_start region predicate.
    monkeypatch.setattr(mod, "SwipeDetector", lambda _widget, should_start=None, bind_directly=False: SimpleNamespace())
    app = SimpleNamespace(tk=SimpleNamespace(after=lambda *_args: None))
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._compact = True
    gui.button_size = 79
    gui.scope = SimpleNamespace(title="Road Number")
    gui.s_10 = 9
    gui.s_12 = 11
    gui.s_18 = 16
    gui.s_20 = 18
    gui.auto_scroll = True
    gui._bind_image_long_press = lambda: None

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui.make_info_box(app)

    assert gui.tmcc_id_text.pack_configs == [{"fill": "both", "expand": True}]
    assert gui.name_text.pack_configs == [{"fill": "both", "expand": True}]


def test_compact_keypad_uses_ascii_enter_label_without_changing_command_value() -> None:
    captured: dict[str, object] = {}
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._compact = True
    gui.on_keypress = lambda _key: None
    gui._build_keypad_button = lambda **kwargs: captured.update(kwargs) or (object(), object())
    gui.ops_cells = set()
    gui.entry_cells = set()

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui.make_keypad_button(object(), ENTER_KEY, 0, 0)

    assert captured["label"] == ENTER_KEY
    assert captured["args"] == [ENTER_KEY]


def test_compact_image_baseline_is_positive_and_bounded_by_pane() -> None:
    def widget(width: int, height: int):
        return SimpleNamespace(tk=SimpleNamespace(winfo_reqwidth=lambda: width, winfo_reqheight=lambda: height))

    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._app = SimpleNamespace(tk=SimpleNamespace(update_idletasks=lambda: None))
    gui._compact = True
    gui.width = 632
    gui.height = 724
    gui.header = widget(632, 34)
    gui.emergency_box = widget(900, 36)
    gui.emergency_box_width = 900
    gui.emergency_box_height = 36
    gui.info_box = widget(632, 30)
    gui.scope_box = widget(632, 36)
    gui.controller_box = widget(632, 400)

    gui._compute_engine_image_baseline()

    assert gui.avail_image_height == 108
    assert gui.avail_image_width == 324


def test_portrait_image_baseline_matches_the_measurements_taken_on_the_pi() -> None:
    """The number the Pi's engine image box is sized from, pinned to a real device reading.

    Every figure here came off the Pi's own log line -- "Computed engine image baseline
    height=296 (hdr=69, em=112, info=89, scope=70, ctrl=624)" -- during the session where
    portrait lost its image box. The baseline was healthy at the time, which is what ruled out
    mis-sizing and pointed at the layout instead. It is here so the next change to what sits in
    the app's pack has to notice if it moves one of these requested heights.

    Portrait keeps whatever fit_image_box_size is given (the 3:1 clamp is compact-only), so the
    baseline reaches the image box unmodified.
    """

    def widget(width: int, height: int):
        return SimpleNamespace(tk=SimpleNamespace(winfo_reqwidth=lambda: width, winfo_reqheight=lambda: height))

    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._app = SimpleNamespace(tk=SimpleNamespace(update_idletasks=lambda: None))
    gui._compact = False
    gui.width = 800
    gui.height = 1280
    gui.header = widget(800, 69)
    gui.emergency_box = widget(780, 112)
    gui.emergency_box_width = 780
    gui.emergency_box_height = 112
    gui.info_box = widget(800, 89)
    gui.scope_box = widget(800, 70)
    gui.controller_box = widget(800, 624)

    gui._compute_engine_image_baseline()

    # 1280 - 69 - 112 - 89 - 70 - 624 - 20 = 296
    assert gui.avail_image_height == 296
    assert gui.avail_image_height_engine == 296
    assert gui.avail_image_width == 780


def test_the_baseline_reserves_nothing_for_the_controller_info_row_by_default() -> None:
    """Which is what the reading above is: the Pi's own log line, with nothing held back.

    The controller's info row (Mom, Brake, Smoke, Speed Lim, Effort, RPM) is built while the
    controller box is hidden, so it is not packed when this runs and none of its height is
    counted. The image takes those pixels. Ops mode leaves the row squeezed into the
    20 px of slack below. controller_info_reserve is the seam for holding it back instead,
    and it is the stand-alone desktop window that overrides it (see PyCabPanelGui); every
    host that builds EngineGui itself keeps the arithmetic it has always had.
    """
    gui = mod.EngineGui.__new__(mod.EngineGui)

    assert gui.controller_info_reserve == 0


def test_a_pane_keeps_its_id_row_and_its_title_rows_however_a_popup_is_drawn() -> None:
    """The three answers an EngineGui pane gives about a popup, all of them the Pi's own.

    Each is the seam a stand-alone desktop window turns the other way (see PyCabPanelGui),
    and each is asked here of the base class, so a host that says nothing keeps the layout
    it has always had: no popup covers the ID/road-name row, the panel is not the window --
    the frame's close box quits the program rather than dismissing what is over the pane --
    and a title row stays the height the key size made it.
    """
    gui = mod.EngineGui.__new__(mod.EngineGui)

    assert gui.popup_may_cover_info_box is False
    assert gui.panel_owns_window is False
    assert gui.fit_popup_title_height(88, 200) == 88, "even a title far too big for its row"


def test_a_reserved_info_row_is_taken_out_of_the_image_and_nothing_else() -> None:
    class ReservingGui(mod.EngineGui):
        # A property on the class it inherits from, so a plain value shadows it here.
        controller_info_reserve = 74

    def widget(width: int, height: int):
        return SimpleNamespace(tk=SimpleNamespace(winfo_reqwidth=lambda: width, winfo_reqheight=lambda: height))

    gui = ReservingGui.__new__(ReservingGui)
    gui._app = SimpleNamespace(tk=SimpleNamespace(update_idletasks=lambda: None))
    gui._compact = False
    gui.width = 800
    gui.height = 1280
    gui.header = widget(800, 69)
    gui.emergency_box = widget(780, 112)
    gui.emergency_box_width = 780
    gui.emergency_box_height = 112
    gui.info_box = widget(800, 89)
    gui.scope_box = widget(800, 70)
    gui.controller_box = widget(800, 624)

    gui._compute_engine_image_baseline()

    # The Pi's 296, less the 74 the row asked for: the image is the residual, so it is the
    # image that gives the pixels up -- and the width is untouched.
    assert gui.avail_image_height == 296 - 74
    assert gui.avail_image_height_engine == 296 - 74
    assert gui.avail_image_width == 780


def test_compact_image_box_is_three_times_wider_and_height_limited() -> None:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._compact = True
    gui.height = 800

    assert gui.fit_image_box_size(available_height=260, available_width=632) == (120, 360)
    assert gui.fit_image_box_size(available_height=260, available_width=200) == (66, 198)
    assert gui.fit_image_box_size(available_height=-1, available_width=632) == (0, 0)

    gui._compact = False
    assert gui.fit_image_box_size(available_height=260, available_width=632) == (260, 632)


def test_compact_image_scaling_preserves_source_aspect_ratio() -> None:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui.calc_image_box_size = lambda: (120, 360)

    gui._compact = True
    assert gui._calc_scaled_image_size(600, 300) == (240, 120)

    gui._compact = False
    assert gui._calc_scaled_image_size(600, 300) == (360, 120)


def test_info_box_height_is_bounded_only_in_compact_mode() -> None:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui.button_size = 79
    gui.width = 632
    gui.s_16 = 14
    gui.s_18 = 16
    gui.s_20 = 18

    gui._compact = True
    assert gui.info_box_height == 44
    assert gui.fit_info_box_height(68) == 44
    assert gui.fit_info_id_width(actual_width=1, required_width=84) == 84
    assert gui.fit_emergency_box_width(500) == 632
    assert gui.info_id_text_size == 16
    assert gui.info_name_text_size == 16

    gui._compact = False
    assert gui.info_box_height is None
    assert gui.fit_info_box_height(68) == 68
    assert gui.fit_info_id_width(actual_width=1, required_width=84) == 1
    assert gui.fit_emergency_box_width(500) == 500
    assert gui.info_id_text_size == 18
    assert gui.info_name_text_size == 16


def test_destroy_embedded_finalizes_child_without_destroying_shared_app() -> None:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._stand_alone = False
    app = SimpleNamespace(destroy_calls=0, destroy=lambda: setattr(app, "destroy_calls", app.destroy_calls + 1))
    gui._app = app
    calls: list[str] = []
    gui.close = lambda: calls.append("close")
    gui.destroy_gui = lambda: calls.append("destroy_gui")
    gui._finalize_gui_resources = lambda: calls.append("finalize")

    gui.destroy_embedded()

    assert calls == ["close", "destroy_gui", "finalize"]
    assert app.destroy_calls == 0


def test_embedded_build_uses_pane_root_and_relative_popup_position(monkeypatch: pytest.MonkeyPatch) -> None:
    roots: list[tuple[str, object]] = []
    font_requests: list[tuple[str, str, bool]] = []
    pane = SimpleNamespace(tk=SimpleNamespace(winfo_rootx=lambda: 100, winfo_rooty=lambda: 200))
    app_tk = SimpleNamespace(after_idle=lambda _func: None, after=lambda *_args: None)
    app = SimpleNamespace(tk=app_tk)
    combo = SimpleNamespace(
        tk=SimpleNamespace(children={}),
        _selected=object(),
        text_size=None,
        text_bold=False,
    )
    monkeypatch.setattr(mod, "Combo", lambda root, **_kwargs: roots.append(("header", root)) or combo)
    monkeypatch.setattr(
        mod,
        "resolve_font_family",
        lambda _root, preferred, fallback, *, load_bundled: (
            font_requests.append((preferred, fallback, load_bundled)) or fallback
        ),
    )
    monkeypatch.setattr(
        mod.PdiDispatcher,
        "get",
        staticmethod(
            lambda: SimpleNamespace(subscribe_delete=lambda _target: None, subscribe_create=lambda _target: None)
        ),
    )
    gui = mod.EngineGui.__new__(mod.EngineGui)
    _initialize_selection_state(gui)
    gui._app = app
    gui._parent = pane
    gui._compact = True
    gui.title = "Engine/Train Control"
    gui.s_24 = 24
    gui.get_options = lambda: []
    gui.make_emergency_buttons = lambda root: roots.append(("emergency", root))
    gui.make_info_box = lambda root: roots.append(("info", root))
    gui.make_scope_box = lambda root: roots.append(("scope_box", root))
    gui.make_scope = lambda root: roots.append(("scope", root))
    gui._engine_buttons_future = _ImmediateExecutor.submit(None)
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui._keypad_view = SimpleNamespace(build=lambda root: roots.append(("keypad", root)))
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui._controller_view = SimpleNamespace(build=lambda root: roots.append(("controller", root)))
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui._popup = SimpleNamespace(
        is_combo_hackable=False,
        # Recorded, not ignored: this is the prewarmed overlay whose position in the pack order
        # decides whether an expanding panel can starve the scope buttons.
        get_or_create=lambda *_args: roots.append(("prewarmed_popup", pane)),
        preload_images=lambda: None,
    )
    gui._compute_engine_image_baseline = lambda: None
    gui.avail_image_height = 300
    gui.avail_image_width = 500
    gui.image_box = SimpleNamespace(tk=SimpleNamespace(config=lambda **_kwargs: None))
    gui.info_box = SimpleNamespace(
        tk=SimpleNamespace(
            winfo_rootx=lambda: 110,
            winfo_rooty=lambda: 220,
            winfo_reqheight=lambda: 30,
        )
    )
    gui._sensor_track_id = None
    gui.initial = None
    gui.power_on_path = None
    gui.power_off_path = None
    gui.turn_off_image = None
    gui.op_acc_image = None
    gui._start_accessory_overlay_prewarm = lambda: None
    gui._start_accessory_config_watcher = lambda: None

    gui.build_gui()

    assert gui.current == CabSelection(CommandScope.ENGINE, None, 1)

    assert roots == [
        ("header", pane),
        ("scope_box", pane),
        ("emergency", pane),
        ("info", pane),
        ("keypad", pane),
        ("prewarmed_popup", pane),
        ("controller", pane),
        ("scope", pane),
    ]
    assert font_requests == [("DigitalDream", "TkDefaultFont", True)]
    assert gui.digital_font == "TkDefaultFont"
    assert gui.popup_position == (10, 50)


def test_portrait_build_reserves_the_bottom_edge_before_anything_is_packed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Portrait creates the scope box first too, not last.

    pack allots parcels in creation order, so a child that expands takes its space out of what
    has not been claimed yet. Portrait used to create the scope box last, which put both it and
    the controller keypad behind the prewarmed popup overlay in that queue. Compact already
    reserved the bottom edge; this is the same reservation, ungated.
    """
    roots: list[tuple[str, object]] = []
    app_tk = SimpleNamespace(after_idle=lambda _func: None, after=lambda *_args: None)
    app = SimpleNamespace(tk=app_tk)
    combo = SimpleNamespace(tk=SimpleNamespace(children={}), _selected=object(), text_size=None, text_bold=False)
    monkeypatch.setattr(mod, "Combo", lambda root, **_kwargs: roots.append(("header", root)) or combo)
    monkeypatch.setattr(
        mod,
        "resolve_font_family",
        lambda _root, preferred, fallback, *, load_bundled: fallback,
    )
    monkeypatch.setattr(
        mod.PdiDispatcher,
        "get",
        staticmethod(
            lambda: SimpleNamespace(subscribe_delete=lambda _target: None, subscribe_create=lambda _target: None)
        ),
    )
    gui = mod.EngineGui.__new__(mod.EngineGui)
    _initialize_selection_state(gui)
    gui._app = app
    gui._parent = None
    gui._compact = False
    gui.title = "Engine/Train Control"
    gui.s_24 = 24
    gui.get_options = lambda: []
    gui.make_emergency_buttons = lambda root: roots.append(("emergency", root))
    gui.make_info_box = lambda root: roots.append(("info", root))
    gui.make_scope_box = lambda root: roots.append(("scope_box", root))
    gui.make_scope = lambda root: roots.append(("scope", root))
    gui._engine_buttons_future = _ImmediateExecutor.submit(None)
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui._keypad_view = SimpleNamespace(build=lambda root: roots.append(("keypad", root)))
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui._controller_view = SimpleNamespace(build=lambda root: roots.append(("controller", root)))
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui._popup = SimpleNamespace(
        is_combo_hackable=False,
        get_or_create=lambda *_args: roots.append(("prewarmed_popup", app)),
        preload_images=lambda: None,
    )
    gui._compute_engine_image_baseline = lambda: None
    gui.avail_image_height = 300
    gui.avail_image_width = 500
    gui.image_box = SimpleNamespace(tk=SimpleNamespace(config=lambda **_kwargs: None))
    gui.info_box = SimpleNamespace(
        tk=SimpleNamespace(winfo_rootx=lambda: 0, winfo_rooty=lambda: 100, winfo_reqheight=lambda: 30)
    )
    gui._sensor_track_id = None
    gui.initial = None
    gui.power_on_path = None
    gui.power_off_path = None
    gui.turn_off_image = None
    gui.op_acc_image = None
    gui._start_accessory_overlay_prewarm = lambda: None
    gui._start_accessory_config_watcher = lambda: None

    gui.build_gui()

    assert gui.current == CabSelection(CommandScope.ENGINE, None, 1)

    names = [name for name, _root in roots]
    assert names.index("scope_box") < names.index("prewarmed_popup")
    assert names.index("scope_box") < names.index("controller")
    assert names == [
        "header",
        "scope_box",
        "emergency",
        "info",
        "keypad",
        "prewarmed_popup",
        "controller",
        "scope",
    ]


def test_linked_car_contract_is_read_only_and_selects_through_public_transition() -> None:
    car_one = SimpleNamespace(tmcc_id=11)
    car_two = SimpleNamespace(tmcc_id=12)
    gui = mod.EngineGui.__new__(mod.EngineGui)
    _initialize_selection_state(gui)
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui._train_linked_queue = [car_one, car_two]
    gui.scope = CommandScope.TRAIN
    gui._scope_tmcc_ids = {CommandScope.TRAIN: 44, CommandScope.ENGINE: 0}
    calls: list[tuple] = []
    gui.on_scope = lambda scope: calls.append(("scope", scope))
    gui.update_component_info = lambda tmcc_id: calls.append(("select", tmcc_id))

    linked = gui.linked_car_states
    gui.select_component(CommandScope.ENGINE, 12)

    assert linked == (car_one, car_two)
    assert isinstance(linked, tuple)
    assert calls == [("scope", CommandScope.ENGINE), ("select", 12)]


def test_active_selection_only_reflects_current_scope() -> None:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui.scope = CommandScope.ENGINE
    gui._scope_tmcc_ids = {CommandScope.ENGINE: 0, CommandScope.TRAIN: 44}

    assert gui.has_active_selection is False
    gui._scope_tmcc_ids[CommandScope.ENGINE] = 9
    assert gui.has_active_selection is True


def test_missing_linked_car_states_do_not_break_train_selection() -> None:
    train = SimpleNamespace(is_deleted=False, num_train_linked=1, link_tmcc_ids=[77])
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._active_train_state = None
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui._train_linked_queue = []
    gui._state_store = SimpleNamespace(get_state=lambda *_args: None)
    gui.scope = CommandScope.TRAIN
    gui._scope_buttons = {CommandScope.ENGINE: SimpleNamespace(bg="white")}
    gui.linked_cars_btn = SimpleNamespace(enabled=True)
    calls: list[str] = []
    gui._setup_train_link_gui = lambda _state: calls.append("setup")
    gui._tear_down_link_gui = lambda: calls.append("teardown")
    gui._request_options_rebuild = lambda: None
    gui.on_new_engine = lambda *_args, **_kwargs: None

    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyTypeChecker
    gui.on_new_train(train)

    assert calls == ["teardown"]


def _admin_gui_stub(*, visible: bool):
    gui = mod.EngineGui.__new__(mod.EngineGui)
    panel = SimpleNamespace(visible=visible, holds=[], cancels=[])
    panel.begin_hold = lambda command: panel.holds.append(command) or True
    panel.cancel_hold = lambda command: panel.cancels.append(command) or True
    gui._admin_panel = panel
    return gui, panel


def test_on_admin_command_starts_the_panel_button_hold_when_visible() -> None:
    gui, panel = _admin_gui_stub(visible=True)

    # The command is NOT run here: the panel's own HoldButton runs it after its
    # hold_threshold, which is what animates the progress bar.
    assert gui.on_admin_command("SHUTDOWN") is True
    assert panel.holds == ["SHUTDOWN"]
    assert panel.cancels == []


def test_on_admin_command_release_cancels_the_hold() -> None:
    gui, panel = _admin_gui_stub(visible=True)

    gui.on_admin_command("SHUTDOWN")
    assert gui.on_admin_command("SHUTDOWN", pressed=False) is True

    assert panel.cancels == ["SHUTDOWN"]


def test_on_admin_command_refuses_to_start_when_the_panel_is_hidden() -> None:
    # The controller chord reaches this method directly, so the visibility gate has to
    # live here too -- not only in the router.
    gui, panel = _admin_gui_stub(visible=False)

    assert gui.on_admin_command("SHUTDOWN") is False
    assert panel.holds == []


def test_on_admin_command_still_cancels_when_the_panel_is_hidden() -> None:
    # A release must always be forwarded, or a hold could be left running after the
    # panel closes.
    gui, panel = _admin_gui_stub(visible=False)

    assert gui.on_admin_command("SHUTDOWN", pressed=False) is True
    assert panel.cancels == ["SHUTDOWN"]


def test_on_admin_command_rejects_an_unknown_command() -> None:
    gui, panel = _admin_gui_stub(visible=True)

    assert gui.on_admin_command("DEFENESTRATE") is False
    assert panel.holds == []


def test_admin_visible_is_false_without_a_panel() -> None:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._admin_panel = None

    assert gui.admin_visible is False
    assert gui.on_admin_command("QUIT") is False


class _ImageBoxTk:
    """Just enough Tk surface for the swipe band test."""

    def __init__(self, mapped: bool = True, rooty: int = 100, height: int = 200) -> None:
        self._mapped = mapped
        self._rooty = rooty
        self._height = height

    def winfo_ismapped(self) -> int:
        return int(self._mapped)

    def winfo_rooty(self) -> int:
        return self._rooty

    def winfo_height(self) -> int:
        return self._height


def _band_gui(mapped: bool = True) -> mod.EngineGui:
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui.image_box = SimpleNamespace(tk=_ImageBoxTk(mapped=mapped))
    # The Picture: a guizero widget wrapping a Tk one. Which of the two an event names
    # depends on how the detector was bound.
    gui.image = SimpleNamespace(tk=object())
    return gui


def test_a_press_on_the_picture_is_left_to_its_own_detector_either_binding() -> None:
    # The area detector is bound with bind_directly, so its events name the *Tk* widget, while
    # guizero's own hooks name the Picture. Matching the guizero Picture alone meant this never
    # fired for the area detector: both detectors then handled every swipe, two advances per
    # gesture, which with two engines lands you back where you started.
    gui = _band_gui()

    guizero_event = SimpleNamespace(widget=gui.image, y_root=200)
    raw_tk_event = SimpleNamespace(widget=gui.image.tk, y_root=200)

    assert gui._press_starts_in_image_band(guizero_event) is False
    assert gui._press_starts_in_image_band(raw_tk_event) is False


def test_a_press_beside_the_picture_is_claimed_by_the_area_detector() -> None:
    # The margin either side of the image belongs to the parent, and that is the whole point
    # of the area detector -- so a press there must still be accepted.
    gui = _band_gui()

    beside = SimpleNamespace(widget=object(), y_root=200)

    assert gui._press_starts_in_image_band(beside) is True


def test_a_press_below_the_image_band_is_rejected() -> None:
    # Everything under the image belongs to the controls, not to component switching.
    gui = _band_gui()

    below = SimpleNamespace(widget=object(), y_root=1000)

    assert gui._press_starts_in_image_band(below) is False


def test_nothing_is_claimed_while_the_image_box_is_unmapped() -> None:
    gui = _band_gui(mapped=False)

    assert gui._press_starts_in_image_band(SimpleNamespace(widget=object(), y_root=200)) is False


class _FakeChooser:
    def __init__(self, choosing: bool = True) -> None:
        self.choosing = choosing
        self.moves: list[int] = []
        self.committed = 0
        self.canceled = 0

    def move_choice(self, delta: int) -> None:
        self.moves.append(delta)

    def commit_edit(self) -> None:
        self.committed += 1

    def cancel_edit(self) -> None:
        self.canceled += 1


def _gui_with_chooser(chooser=None):
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._state_info = SimpleNamespace(active_chooser=chooser)
    return gui


def test_the_pane_exposes_an_open_chooser_for_the_dpad() -> None:
    # How the input router finds it: the router resolves actions against a pane, not against the
    # StateInfo overlay, so the pane has to answer for it.
    chooser = _FakeChooser()
    gui = _gui_with_chooser(chooser)

    assert gui.chooser_visible is True
    assert gui.move_chooser(forward=True) is True
    assert gui.move_chooser(forward=False) is True
    assert gui.select_chooser() is True
    assert gui.cancel_chooser() is True

    assert chooser.moves == [1, -1]
    assert chooser.committed == 1
    assert chooser.canceled == 1


def test_a_pane_with_no_chooser_reports_nothing_to_drive() -> None:
    # The router asks every pane; the one that is not showing a list must say so rather than
    # swallow the D-pad.
    gui = _gui_with_chooser(None)

    assert gui.chooser_visible is False
    assert gui.move_chooser() is False
    assert gui.select_chooser() is False
    assert gui.cancel_chooser() is False


def test_a_pane_with_no_state_info_panel_yet_is_safe_to_ask() -> None:
    # The overlay is created lazily, so this is the state at startup.
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._state_info = None

    assert gui.chooser_visible is False
    assert gui.move_chooser() is False


class _FakeConfigPanel:
    def __init__(self, visible: bool = True, answer: bool = True) -> None:
        self.visible = visible
        self._answer = answer
        self.steps: list[int] = []
        self.marked = 0
        self.reverted = 0
        self.advanced = 0
        self.backed = 0
        self.scrolls: list[int] = []

    def pad_step(self, delta: int) -> bool:
        self.steps.append(delta)
        return self._answer

    def pad_mark(self) -> bool:
        self.marked += 1
        return self._answer

    def pad_revert(self) -> bool:
        self.reverted += 1
        return self._answer

    def pad_advance(self) -> bool:
        self.advanced += 1
        return self._answer

    def pad_back(self) -> bool:
        self.backed += 1
        return self._answer

    def pad_scroll(self, pixels: int) -> bool:
        self.scrolls.append(pixels)
        return self._answer


def _gui_with_lcs_config(panel=None):
    gui = mod.EngineGui.__new__(mod.EngineGui)
    gui._lcs_config_panel = panel
    return gui


def test_the_pane_exposes_an_open_lcs_config_panel_for_the_pad() -> None:
    # Same reason the chooser is exposed above: the input router resolves actions against a
    # pane, not against the popup it happens to be showing, so the pane has to answer for it.
    # Nothing here decides what a pad key means -- that is the panel's own -- so each key is
    # handed straight over.
    panel = _FakeConfigPanel()
    gui = _gui_with_lcs_config(panel)

    assert gui.lcs_config_visible is True
    assert gui.move_lcs_config(forward=True) is True
    assert gui.move_lcs_config(forward=False) is True
    assert gui.mark_lcs_config() is True
    assert gui.revert_lcs_config() is True
    assert gui.advance_lcs_config() is True
    assert gui.back_lcs_config() is True

    # Down the page's list and back up it: the pane's forward flag is the panel's step.
    assert panel.steps == [1, -1]
    assert panel.marked == 1
    assert panel.reverted == 1
    assert panel.advanced == 1
    assert panel.backed == 1


def test_the_pane_reports_what_the_lcs_config_panel_answered() -> None:
    # Passed through rather than replaced with "there was a panel": only the panel knows
    # whether the key did anything -- a highlight already on the last row, a page with nothing
    # marked to revert -- and the answer is what the router would have to act on.
    panel = _FakeConfigPanel(answer=False)
    gui = _gui_with_lcs_config(panel)

    assert gui.move_lcs_config() is False
    assert gui.mark_lcs_config() is False
    assert gui.revert_lcs_config() is False
    assert gui.advance_lcs_config() is False
    assert gui.back_lcs_config() is False

    assert panel.steps == [1], "the panel was still asked"


def test_a_pane_whose_lcs_config_panel_is_closed_reports_nothing_to_drive() -> None:
    # The panel object outlives its showing, so its mere existence cannot be the test. A key
    # that arrived after the panel came down must find nothing to work rather than work a
    # panel nobody is looking at -- and the router reads this before it claims anything.
    panel = _FakeConfigPanel(visible=False)
    gui = _gui_with_lcs_config(panel)

    assert gui.lcs_config_visible is False
    assert gui.move_lcs_config() is False
    assert gui.mark_lcs_config() is False
    assert gui.revert_lcs_config() is False
    assert gui.advance_lcs_config() is False
    assert gui.back_lcs_config() is False

    assert panel.steps == []
    assert (panel.marked, panel.reverted, panel.advanced, panel.backed) == (0, 0, 0, 0)


def test_a_pane_that_has_never_opened_the_lcs_config_panel_is_safe_to_ask() -> None:
    # The panel is created lazily, so this is the state at startup -- and the router asks
    # every pane, not only the one that has been through this popup.
    gui = _gui_with_lcs_config(None)

    assert gui.lcs_config_visible is False
    assert gui.move_lcs_config() is False
    assert gui.mark_lcs_config() is False
    assert gui.revert_lcs_config() is False
    assert gui.advance_lcs_config() is False
    assert gui.back_lcs_config() is False


def test_the_pane_hands_the_lcs_config_panel_the_pixels_it_was_asked_for() -> None:
    # Handed over unchanged and unclamped, as the keys are: how far a page may go is the
    # panel's own business -- it is the one that knows how tall the page is and how little of
    # it the window shows -- so a pane that trimmed the figure would be second-guessing it.
    # Both directions travel the same path, up the page being the negative one.
    panel = _FakeConfigPanel()
    gui = _gui_with_lcs_config(panel)

    assert gui.scroll_lcs_config(90) is True
    assert gui.scroll_lcs_config(-90) is True

    assert panel.scrolls == [90, -90]


def test_the_pane_reports_whether_the_lcs_config_panel_page_moved() -> None:
    # Passed through for the same reason the keys' answers are: only the panel knows whether
    # the page had anywhere left to go -- one already at its end has not -- and that answer is
    # what the router would have to act on.
    panel = _FakeConfigPanel(answer=False)
    gui = _gui_with_lcs_config(panel)

    assert gui.scroll_lcs_config(90) is False

    assert panel.scrolls == [90], "the panel was still asked"


def test_a_pane_whose_lcs_config_panel_is_closed_has_no_page_to_scroll() -> None:
    # Later than any key can be: the stick and the trackpad are held rather than pressed, so a
    # report can arrive on the tick after the page came down. It must find nothing to move
    # rather than scroll a panel nobody is looking at.
    panel = _FakeConfigPanel(visible=False)
    gui = _gui_with_lcs_config(panel)

    assert gui.scroll_lcs_config(90) is False

    assert panel.scrolls == []


def test_a_pane_that_has_never_opened_the_lcs_config_panel_is_safe_to_scroll() -> None:
    # The panel is created lazily, so this is the state at startup -- and a thumb resting on a
    # stick is asked about it before any panel exists to be asked about.
    gui = _gui_with_lcs_config(None)

    assert gui.scroll_lcs_config(90) is False


class _RampRecorder:
    """Stands in for a ramp request class, recording the ramp the pane asked for."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.calls: list[tuple[int, object, CommandScope]] = []

    def __call__(self, tmcc_id: int, speed: object, scope: CommandScope):
        self.calls.append((tmcc_id, speed, scope))
        return SimpleNamespace(kind=self.name)


def _gui_with_throttle(monkeypatch: pytest.MonkeyPatch, state) -> tuple[object, _RampRecorder, _RampRecorder]:
    plain = _RampRecorder("ramp")
    dialog = _RampRecorder("ramp_dialog")
    monkeypatch.setattr(mod, "RampSpeedReq", plain)
    monkeypatch.setattr(mod, "RampSpeedDialogReq", dialog)
    monkeypatch.setattr(mod.EngineGui, "throttle_state", property(lambda _self: state))
    monkeypatch.setattr(mod.EngineGui, "submit_request", lambda _self, req: _self.submitted.append(req))
    gui = mod.EngineGui.__new__(mod.EngineGui)
    # This test substitutes lightweight state/widgets and records calls without a live Tk application.
    # noinspection PyUnresolvedReferences
    gui.submitted = []
    return gui, plain, dialog


def test_a_rail_road_speed_is_driven_by_the_threaded_ramper(monkeypatch: pytest.MonkeyPatch) -> None:
    # The pane's throttle now goes through the threaded ramper rather than the queued
    # sequence, so the next nudge of the stick retargets the ramp already in flight
    # instead of racing a schedule that cannot be recalled.
    state = SimpleNamespace(is_cab1=False, is_legacy=True, tmcc_id=12, scope=CommandScope.ENGINE)
    gui, plain, dialog = _gui_with_throttle(monkeypatch, state)

    gui.on_speed_command("SPEED_MEDIUM")

    assert plain.calls == [(12, mod.TMCC2RRSpeedsEnum.MEDIUM, CommandScope.ENGINE)]
    assert dialog.calls == []
    assert [req.kind for req in gui.submitted] == ["ramp"]


def test_a_held_rail_road_speed_button_ramps_with_its_dialog(monkeypatch: pytest.MonkeyPatch) -> None:
    # A hold pairs the tower dialog with the speed, and the dialog variant of the same
    # threaded request is what carries it.
    state = SimpleNamespace(is_cab1=False, is_legacy=True, tmcc_id=12, scope=CommandScope.TRAIN)
    gui, plain, dialog = _gui_with_throttle(monkeypatch, state)

    gui.on_speed_command("TOWER_SPEED_MEDIUM, SPEED_MEDIUM")

    assert dialog.calls == [(12, mod.TMCC2RRSpeedsEnum.MEDIUM, CommandScope.TRAIN)]
    assert plain.calls == []
    assert [req.kind for req in gui.submitted] == ["ramp_dialog"]


def test_a_cab1_engine_is_still_driven_relatively(monkeypatch: pytest.MonkeyPatch) -> None:
    # Unchanged by the switch: a CAB-1 engine has no target speed to ramp toward, so its
    # throttle stays a relative speed command and never reaches a ramp at all.
    state = SimpleNamespace(is_cab1=True, is_legacy=False, tmcc_id=8, scope=CommandScope.ENGINE)
    gui, plain, dialog = _gui_with_throttle(monkeypatch, state)

    gui.on_speed_command(3)

    assert (plain.calls, dialog.calls) == ([], [])
    assert [req.command for req in gui.submitted] == [TMCC1EngineCommandEnum.RELATIVE_SPEED]
