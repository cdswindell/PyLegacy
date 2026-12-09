"""Management actions respect node selection, synchronization, and normal shutdown."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QTest

from pytrain.cli.pytrain import PyTrain
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum as Sync
from pytrain_ui.qt import admin_controller as module


@pytest.mark.parametrize("all_nodes", [False, True])
@pytest.mark.parametrize("loading", [False, True])
def test_reload_is_disabled_during_sync_even_if_runtime_still_reports_loaded(monkeypatch, all_nodes, loading):
    app = QCoreApplication.instance() or QCoreApplication([])
    runtime = Mock(is_synchronized=Mock(return_value=True), server_version=(2, 16, 7))
    monkeypatch.setattr(module.PyTrain, "current", Mock(return_value=runtime))
    monkeypatch.setitem(vars(module), "installed_flatpak_tag", lambda: None)
    monkeypatch.setitem(vars(module), "is_steam_deck", lambda: False)
    monkeypatch.setitem(vars(module), "is_linux", lambda: False)
    monkeypatch.setitem(vars(module), "self_update_disabled", lambda: False)
    monkeypatch.setattr(
        ComponentStateStore, "get_state", Mock(return_value=SimpleNamespace(is_synchronizing=lambda: loading))
    )
    build = Mock()
    monkeypatch.setattr(module.CommandReq, "build", build)
    controller = module.AdminController(Mock())
    try:
        for _ in range(100):
            if controller.synchronized:
                break
            QTest.qWait(10)
        assert controller.databaseLoading is loading
        assert controller.databaseStatus == ("Reloading…" if loading else "Loaded")
        assert controller.canRun("RESYNC", all_nodes) is (not loading)
        if loading:
            controller.run("RESYNC", all_nodes)
            app.processEvents()
            build.assert_not_called()
    finally:
        controller.close()


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("all_nodes", [False, True])
def test_quit_respects_node_selection_and_normal_shutdown(monkeypatch, server, all_nodes):
    app = QCoreApplication.instance() or QCoreApplication([])
    runtime = Mock(is_server=server)
    monkeypatch.setattr(module.PyTrain, "current", Mock(return_value=runtime))
    monkeypatch.setitem(vars(module), "installed_flatpak_tag", lambda: None)
    monkeypatch.setitem(vars(module), "is_steam_deck", lambda: False)
    monkeypatch.setitem(vars(module), "is_linux", lambda: False)
    monkeypatch.setitem(vars(module), "self_update_disabled", lambda: False)
    monkeypatch.setitem(
        vars(module), "Thread", lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args))
    )
    build = Mock()
    monkeypatch.setattr(module.CommandReq, "build", build)
    controller = module.AdminController(Mock())
    exit_requested = Mock()
    controller.exitRequested.connect(exit_requested)
    try:
        assert controller.canRun("QUIT", all_nodes)
        controller.run("QUIT", all_nodes)
        app.processEvents()
        if server:
            runtime.request_gui_server_action.assert_called_once_with(Sync.QUIT, broadcast=all_nodes)
            build.assert_not_called()
            runtime.request_local_quit.assert_not_called()
            exit_requested.assert_called_once_with()
        elif all_nodes:
            build.assert_called_once_with(Sync.QUIT)
            build.return_value.send.assert_called_once_with()
            runtime.request_local_quit.assert_not_called()
            exit_requested.assert_not_called()
        else:
            runtime.request_local_quit.assert_called_once_with()
            runtime.request_gui_server_action.assert_not_called()
            build.assert_not_called()
            exit_requested.assert_called_once_with()
        assert controller.status == ""
    finally:
        controller.close()


def test_local_quit_requests_teardown_without_dispatch(monkeypatch):
    runtime = object.__new__(PyTrain)
    request = Mock()
    monkeypatch.setattr(runtime, "_request_admin_exit", request)
    runtime.request_local_quit()
    request.assert_called_once_with(Sync.QUIT, source="local")
