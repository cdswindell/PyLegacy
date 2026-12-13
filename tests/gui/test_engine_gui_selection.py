"""EngineGui publishes committed targets while worker polling avoids Tk."""

import os
from queue import Queue
from types import SimpleNamespace
from threading import Event, get_ident, Thread
from unittest.mock import Mock

import pytest

from src.pytrain import cab_selection
from src.pytrain.gui.guizero_base import GuiZeroBase
from src.pytrain.protocol.constants import CommandScope
from src.pytrain.selection import CabSelection, CabSelectionMonitor

# Reuse the deterministic GUI shell to exercise the real transition methods without a window.
# noinspection PyProtectedMember
from tests.gui.test_engine_gui_transitions import _new_engine, DummyState


@pytest.fixture
def gui():
    engine = _new_engine()
    engine.monitor_state = Mock()
    vars(engine).update(
        _selection_monitor=CabSelectionMonitor(),
        _selection_ready=True,
        _selection_owner_thread=get_ident(),
        _message_queue=Queue(),
    )
    return engine


def test_gui_publishes_only_ready_committed_selection_and_suppresses_state_refresh(gui):
    vars(gui)["_selection_ready"] = False
    observed = []
    gui.subscribe(observed.append)
    gui.update_component_info(39)
    assert observed == []
    vars(gui)["_selection_ready"] = True
    gui.update_component_info(39)
    first = gui.current
    assert first == CabSelection(CommandScope.ENGINE, 39, 1)
    assert gui.selection is first
    gui.update_component_info(39)
    assert observed == [first]
    gui.update_component_info(0)
    assert observed[-1] == CabSelection(CommandScope.ENGINE, None, 2)


def test_combined_scope_and_id_selection_emits_no_intermediate_recent(gui):
    observed = []
    gui.subscribe(observed.append)
    gui.clear_throttle = Mock()
    gui.select_component(CommandScope.TRAIN, 8)
    assert observed == [CabSelection(CommandScope.TRAIN, 8, 1)]
    assert gui.scope == CommandScope.TRAIN
    gui.select_component(CommandScope.ENGINE, 39)
    assert observed[-1] == CabSelection(CommandScope.ENGINE, 39, 2)
    assert len(observed) == 2


def test_inactive_other_gui_cannot_overwrite_instance_or_standalone_selection(gui):
    cab_selection.begin_session()
    try:
        cab_selection.report_selection("SWITCH", 4)
        gui.update_component_info(39)
        other = _new_engine(CommandScope.TRAIN)
        vars(other).update(
            _selection_monitor=CabSelectionMonitor(), _selection_ready=True, _selection_owner_thread=get_ident()
        )
        other.update_component_info(8)
        assert (gui.current.scope, gui.current.tmcc_id) == (CommandScope.ENGINE, 39)
        assert (other.current.scope, other.current.tmcc_id) == (CommandScope.TRAIN, 8)
        assert (cab_selection.current.scope, cab_selection.current.tmcc_id) == (CommandScope.SWITCH, 4)
    finally:
        cab_selection.close()


def test_gui_subscribers_run_on_owner_thread_and_workers_only_queue_publication(gui):
    observed = []
    owner = get_ident()
    gui.subscribe(lambda target: observed.append((get_ident(), target)))
    vars(gui)["_scope_tmcc_ids"][CommandScope.ENGINE] = 39
    # Invoke the internal publication hook as a worker would; it must queue owner work.
    # noinspection PyProtectedMember
    thread = Thread(target=gui._publish_selection)
    thread.start()
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert observed == []
    action, _arguments = vars(gui)["_message_queue"].get_nowait()
    action()
    assert observed == [(owner, CabSelection(CommandScope.ENGINE, 39, 1))]
    assert gui.wait_for_selection_change(0, timeout=0) is gui.current


def test_gui_close_releases_subscribers_even_when_shutdown_is_requested_elsewhere(gui, monkeypatch):
    shutdown = Mock()
    monkeypatch.setattr(GuiZeroBase, "close", shutdown)
    callback = Mock()
    gui.subscribe(callback)
    gui.update_component_info(39)
    gui.close()
    gui.update_component_info(40)
    callback.assert_called_once_with(CabSelection(CommandScope.ENGINE, 39, 1))
    assert gui.current == CabSelection(revision=1)
    assert gui.wait_for_selection_change(0, timeout=0) is None
    shutdown.assert_called_once_with()


@pytest.mark.parametrize("address", [True, -1, 0, 10000])
def test_invalid_selection_does_not_change_gui_or_notify_subscribers(gui, address):
    callback = Mock()
    gui.subscribe(callback)
    with pytest.raises(ValueError, match="TMCC ID"):
        gui.select_component(CommandScope.ENGINE, address)
    assert gui.current == CabSelection()
    callback.assert_not_called()


def test_deleted_selection_notifies_clear_after_cache_reselection(gui):
    state = DummyState(39)
    vars(gui)["_state_store"] = type(
        "Store", (), {"get_state": staticmethod(lambda _scope, address, *_args: state if address == 39 else None)}
    )()
    observed = []
    gui.subscribe(observed.append)
    gui.update_component_info(39)
    # Exercise the production delete callback after its worker has cleared the record.
    # noinspection PyProtectedMember
    gui._rebuild_state_caches(state)
    assert observed == [CabSelection(CommandScope.ENGINE, 39, 1), CabSelection(CommandScope.ENGINE, None, 2)]


def test_train_linked_engine_target_matches_the_existing_active_engine_state(gui):
    linked = DummyState(39)
    train = DummyState(8, scope=CommandScope.TRAIN)
    records = {(CommandScope.ENGINE, 39): linked, (CommandScope.TRAIN, 8): train}
    vars(gui)["_state_store"] = type(
        "Store", (), {"get_state": staticmethod(lambda scope, address, *_args: records.get((scope, address)))}
    )()
    gui.clear_throttle = Mock()
    gui.select_component(CommandScope.TRAIN, 8)
    assert gui.active_engine_state is train
    assert (gui.current.scope, gui.current.tmcc_id) == (CommandScope.TRAIN, 8)
    gui.select_component(CommandScope.ENGINE, 39)
    assert gui.active_engine_state is linked
    assert (gui.current.scope, gui.current.tmcc_id) == (CommandScope.ENGINE, 39)


@pytest.mark.skipif(os.getenv("PYTRAIN_TK_NATIVE") != "1", reason="Native Tk event loop is explicitly opt-in")
def test_native_tk_selection_callback_runs_on_owner_while_worker_polls(gui):
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    selected = Event()
    observed = []
    worker_snapshots = []
    owner = get_ident()

    def changed(target):
        observed.append((get_ident(), target))
        selected.set()
        root.after_idle(root.quit)

    gui.subscribe(changed)

    def poll():
        if selected.wait(timeout=3):
            worker_snapshots.append(gui.current)

    worker = Thread(target=poll)
    worker.start()
    try:
        root.after(0, lambda: gui.update_component_info(39))
        root.after(3000, root.quit)
        root.mainloop()
        worker.join(timeout=3)
    finally:
        root.destroy()
    assert not worker.is_alive()
    assert observed == [(owner, CabSelection(CommandScope.ENGINE, 39, 1))]
    assert worker_snapshots == [gui.current]


@pytest.mark.parametrize("flag", ["-buttons", "-buttons_file"])
def test_legacy_pycab_buttons_parser(flag):
    pytest.importorskip("guizero")
    from src.pytrain.cli.pycab import PyCabCli

    assert PyCabCli.command_parser().parse_args([flag]).buttons_file == "buttons.py"
    assert PyCabCli.command_parser().parse_args([flag, "custom.py"]).buttons_file == "custom.py"
    assert PyCabCli.command_parser().parse_args([]).buttons_file is None


def test_standalone_buttons_load_after_sync_before_gui_and_close_after_failure(monkeypatch):
    pytest.importorskip("guizero")
    from src.pytrain.cli import pycab as module

    command = Mock(spec=module.PyCabGuiCmd)
    command.pytrain = Mock()
    command.pytrain._exit_requested = False
    vars(command).update(_scope=CommandScope.ENGINE, _gui=None)
    order = []
    command.wait_for_sync.side_effect = lambda: order.append("sync")

    def load(filename, runtime):
        assert filename == "custom.py" and runtime is command.pytrain
        order.append("buttons")
        return SimpleNamespace(join=lambda: order.append("loaded"))

    monkeypatch.setattr(module, "ButtonsFileLoader", load)
    monkeypatch.setattr(module, "PyCabPanelGui", Mock(side_effect=RuntimeError("construction failed")))
    # Force construction to be the first failure, after the completed buttons file.
    # noinspection PyProtectedMember
    command._cli = SimpleNamespace(
        args=SimpleNamespace(buttons_file="custom.py"),
        gui_width=600,
        gui_height=900,
        scale_by=1.0,
        is_full_screen=False,
    )
    with pytest.raises(RuntimeError, match="construction failed"):
        module.PyCabGuiCmd.send(command)
    assert order == ["sync", "buttons", "loaded"]
    command.pytrain.shutdown.assert_called_once_with()
    with pytest.raises(RuntimeError, match="closed"):
        cab_selection.subscribe(Mock())
