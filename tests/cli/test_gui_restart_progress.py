"""Preserve update/restart ordering and visible discovery progress."""

import io
import sys
from threading import Event
from unittest.mock import Mock

import pytest

from src.pytrain.cli import pytrain as module


# These tests initialize lifecycle state directly to avoid network and hardware startup.
# noinspection PyProtectedMember
@pytest.mark.parametrize("summary", [None, "Updated PyCab-Qt source and its required dependencies"])
def test_gui_update_preserves_wait_and_process_arguments_without_added_info_logging(
    bare_pytrain, monkeypatch, caplog, summary
):
    runtime = bare_pytrain
    runtime._api = True
    runtime._tmcc_buffer = Mock()
    runtime._gui_owns_admin_lifecycle = True
    runtime._gui_update_handler = Mock(return_value=summary)
    runtime._admin_action = module.TMCC1SyncCommandEnum.UPDATE
    runtime._echo = True
    runtime._debug = False
    runtime.set_gui_restart_command(
        [
            sys.executable,
            "-m",
            "cli.pycab-qt",
            "-client",
            "-controller-profile",
            "/tmp/Train Controls/profile.json",
            "-debug",
        ]
    )
    caplog.set_level("INFO", logger=module.log.name)
    events = []

    def update_gui():
        events.append("update")
        return summary

    runtime._gui_update_handler.side_effect = update_gui

    def wait_for_server(seconds):
        assert seconds == 10
        assert events == ["update"]
        events.append("wait")

    def replace_process(executable, command):
        assert events == ["update", "wait"]
        assert executable == sys.executable
        assert command == [
            sys.executable,
            "-m",
            "cli.pycab-qt",
            "-client",
            "-controller-profile",
            "/tmp/Train Controls/profile.json",
            "-echo",
        ]
        events.append("exec")

    monkeypatch.setattr(module.random, "randint", lambda low, high: 10 if (low, high) == (8, 12) else 0)
    monkeypatch.setattr(module, "sleep", wait_for_server)
    # Keep the standard-library API name verbatim.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(module.os, "execv", replace_process)
    monkeypatch.setattr(module.sys, "argv", ["pycab-qt", "-client", "-debug"])
    runtime.perform_gui_admin_action()

    runtime._gui_update_handler.assert_called_once_with()
    assert runtime.is_api is False
    assert events == ["update", "wait", "exec"]
    for message in (
        "GUI update completed",
        "Client restarting in",
        "Restart working directory",
        "Starting replacement",
    ):
        assert message not in caplog.text


# A pipe or redirected launcher uses buffered stdout rather than terminal line buffering.
# noinspection PyProtectedMember
def test_discovery_progress_is_visible_before_waiting_and_before_failure_returns(bare_pytrain, monkeypatch):
    class BufferedOutput(io.StringIO):
        delivered = ""

        def flush(self):
            self.delivered = self.getvalue()

    runtime = bare_pytrain
    runtime._headless = False
    runtime._pytrain_servers = []
    runtime._server_discovered = Mock(spec=Event)
    monkeypatch.setattr(module, "wait_for_network", lambda: True)
    monkeypatch.setattr(module, "Zeroconf", Mock())
    monkeypatch.setattr(module, "ServiceBrowser", Mock())
    output = BufferedOutput()

    def no_server_available(timeout):
        assert timeout == 0.5
        assert output.delivered.startswith("Looking for PyTrain servers")
        return False

    runtime._server_discovered.wait.side_effect = no_server_available
    with monkeypatch.context() as patch:
        patch.setattr(module.sys, "stdout", output)
        assert runtime.get_service_info() is None
    assert output.delivered == output.getvalue()
    assert output.delivered.endswith("\n")
