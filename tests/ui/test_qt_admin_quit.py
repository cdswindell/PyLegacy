"""Quit targets the local application unless All nodes is selected."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication

from pytrain.cli.pytrain import PyTrain
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum as Sync
from pytrain_ui.qt import admin_controller as module


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("all_nodes", [False, True])
def test_quit_respects_node_selection_and_normal_shutdown(monkeypatch, server, all_nodes):
    app = QCoreApplication.instance() or QCoreApplication([])
    runtime = Mock(is_server=server)
    monkeypatch.setattr(module.PyTrain, "current", Mock(return_value=runtime))
    monkeypatch.setattr(module, "installed_flatpak_tag", lambda: None)
    monkeypatch.setattr(module, "is_steam_deck", lambda: False)
    monkeypatch.setattr(module, "is_linux", lambda: False)
    monkeypatch.setattr(module, "self_update_disabled", lambda: False)
    monkeypatch.setattr(module, "Thread", lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args)))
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
