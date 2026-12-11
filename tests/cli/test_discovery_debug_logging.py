"""Explain discovery failures without changing service-selection behavior."""

import logging
from threading import Event
from unittest.mock import Mock

import pytest
from zeroconf import ServiceInfo, ServiceStateChange

from src.pytrain.cli import pytrain as module


# Initialize discovery state directly to avoid starting sockets or train hardware.
# noinspection PyProtectedMember
@pytest.fixture
def diagnostic_runtime(bare_pytrain, monkeypatch):
    runtime = bare_pytrain
    runtime._headless = False
    runtime._pytrain_servers = []
    runtime._server_discovered = Mock(spec=Event)
    runtime._server_discovered.wait.side_effect = [False] * 480
    monkeypatch.setattr(module, "wait_for_network", lambda: True)
    service = Mock()
    monkeypatch.setattr(module, "Zeroconf", Mock(return_value=service))
    monkeypatch.setattr(module, "ServiceBrowser", Mock())
    return runtime, service


def advertisement(properties):
    return ServiceInfo(
        module.SERVICE_TYPE,
        module.SERVICE_NAME,
        parsed_addresses=["192.0.2.10"],
        port=5110,
        server="layout.local.",
        properties=properties,
    )


# Callback state is the contract under test; bypass unrelated runtime startup.
# noinspection PyProtectedMember
@pytest.mark.parametrize("resolved", [False, True])
def test_debug_callback_explains_lookup_and_retains_added_service(diagnostic_runtime, caplog, resolved):
    runtime, service = diagnostic_runtime
    info = advertisement({"Base3": "1", "Ser2": "0"}) if resolved else None
    service.get_service_info.return_value = info
    caplog.set_level(logging.DEBUG, logger=module.log.name)
    runtime.on_service_state_change(service, module.SERVICE_TYPE, module.SERVICE_NAME, ServiceStateChange.Added)
    assert "state changed: ServiceStateChange.Added" in caplog.text
    assert "Zeroconf resolving added service" in caplog.text
    assert f"resolved={resolved}" in caplog.text
    service.get_service_info.assert_called_once_with(module.SERVICE_TYPE, module.SERVICE_NAME)
    assert runtime._pytrain_servers == ([info] if resolved else [])
    if resolved:
        assert "192.0.2.10" in caplog.text
        assert "Base3" in caplog.text
        runtime._server_discovered.set.assert_called_once_with()
    else:
        assert "no resolved details; no candidate recorded" in caplog.text
        runtime._server_discovered.set.assert_not_called()


# The held functional fix must not enter this logging-only change.
# noinspection PyProtectedMember
@pytest.mark.parametrize("state", [ServiceStateChange.Updated, ServiceStateChange.Removed])
def test_debug_reports_events_ignored_by_existing_policy(diagnostic_runtime, caplog, state):
    runtime, service = diagnostic_runtime
    caplog.set_level(logging.DEBUG, logger=module.log.name)
    runtime.on_service_state_change(service, module.SERVICE_TYPE, module.SERVICE_NAME, state)
    assert "ignored by current Added-only policy" in caplog.text
    service.get_service_info.assert_not_called()
    assert runtime._pytrain_servers == []
    runtime._server_discovered.set.assert_not_called()


# Inspect the bounded wait without a real four-minute network timeout.
# noinspection PyProtectedMember
@pytest.mark.parametrize(
    "properties,reason,selected",
    [
        ({"Base3": "1", "Ser2": "1"}, "combined Base3/SER2 server", True),
        ({"Base3": "1", "Ser2": "0"}, "after Base3-only preference wait", True),
        ({"Base3": "0", "Ser2": "1"}, "not selectable: no Base3 capability", False),
    ],
)
def test_debug_explains_selection_without_changing_policy(diagnostic_runtime, caplog, properties, reason, selected):
    runtime, _ = diagnostic_runtime
    runtime._pytrain_servers = [advertisement(properties)]
    runtime._server_discovered.wait.side_effect = [True] + [False] * 479
    caplog.set_level(logging.DEBUG, logger=module.log.name)
    assert runtime.get_service_info() == (("192.0.2.10", 5110) if selected else None)
    assert reason in caplog.text
    assert "Zeroconf candidate" in caplog.text
    assert "properties=" in caplog.text
    assert "Zeroconf discovery finished: elapsed=" in caplog.text
    if selected:
        assert "Zeroconf connecting to selected server 192.0.2.10:5110" in caplog.text
    else:
        assert "selected=None candidates=1 polls_remaining=0" in caplog.text
        assert runtime._server_discovered.wait.call_count == 480


def test_debug_distinguishes_no_advertisements_from_rejected_candidates(diagnostic_runtime, caplog):
    runtime, _ = diagnostic_runtime
    caplog.set_level(logging.DEBUG, logger=module.log.name)
    assert runtime.get_service_info() is None
    assert "Python=" in caplog.text and "zeroconf=" in caplog.text and "platform=" in caplog.text
    assert "IPv4-only" in caplog.text and "discovery budget=240s" in caplog.text
    assert "selected=None candidates=0 polls_remaining=0" in caplog.text
    assert len(caplog.records) < 10, "Do not flood the log on each discovery poll"


# Diagnostic address formatting must not interfere with recording a service.
# noinspection PyProtectedMember
@pytest.mark.parametrize("level", [logging.DEBUG, logging.INFO])
def test_unavailable_debug_addresses_do_not_change_callback_behavior(diagnostic_runtime, caplog, level):
    runtime, service = diagnostic_runtime
    info = Mock(server="layout.local.", port=5110, properties={})
    info.parsed_addresses.side_effect = RuntimeError("diagnostic formatting failed")
    service.get_service_info.return_value = info
    caplog.set_level(level, logger=module.log.name)
    runtime.on_service_state_change(service, module.SERVICE_TYPE, module.SERVICE_NAME, ServiceStateChange.Added)
    assert runtime._pytrain_servers == [info]
    runtime._server_discovered.set.assert_called_once_with()
    if level == logging.DEBUG:
        assert "addresses=unavailable" in caplog.text
    else:
        info.parsed_addresses.assert_not_called()


@pytest.mark.parametrize("available", [False, True])
def test_startup_enables_debug_before_discovery_even_when_no_server_is_found(pytrain_startup, caplog, available):
    # Apply the real handler-level change when startup invokes activation.
    # Setting DEBUG before construction would hide the startup-order bug.
    pytrain_startup.debug.side_effect = lambda: module.set_log_level(logging.DEBUG)
    module.log.setLevel(logging.NOTSET)
    caplog.set_level(logging.INFO)
    observations = []

    def discover():
        observations.append(module.log.isEnabledFor(logging.DEBUG))
        module.log.debug("Startup discovery diagnostic reached")
        return ("192.0.2.10", 5110) if available else None

    pytrain_startup.discovery.side_effect = discover
    if available:
        pytrain_startup.initialize(["-api", "-client", "-debug"])
    else:
        with pytest.raises(RuntimeError, match="No PyTrain server"):
            pytrain_startup.initialize(["-api", "-client", "-debug"])
    assert observations == [True]
    pytrain_startup.debug.assert_called_once_with()
    assert "Startup discovery diagnostic reached" in caplog.text


# Simulate polling time rather than making the regression wait four minutes.
# noinspection PyProtectedMember
@pytest.mark.parametrize("alive", [False, True])
@pytest.mark.parametrize("level", [logging.INFO, logging.DEBUG])
def test_discovery_heartbeat_is_periodic_and_browser_status_is_debug_only(
    diagnostic_runtime, monkeypatch, caplog, alive, level
):
    runtime, _ = diagnostic_runtime
    browser = Mock()
    browser.is_alive.return_value = alive
    monkeypatch.setattr(module, "ServiceBrowser", Mock(return_value=browser))
    clock = [0.0]
    monkeypatch.setattr(module, "timer", lambda: clock[0])

    def poll(timeout):
        clock[0] += timeout
        return False

    runtime._server_discovered.wait.side_effect = poll
    caplog.set_level(level, logger=module.log.name)
    assert runtime.get_service_info() is None
    assert runtime._server_discovered.wait.call_count == 480
    heartbeats = [record.getMessage() for record in caplog.records if "discovery still running" in record.getMessage()]
    if level == logging.DEBUG:
        assert len(heartbeats) == 23, "Emit once per ten seconds, not once per half-second poll"
        assert "elapsed=10.0s" in heartbeats[0]
        assert "elapsed=230.0s" in heartbeats[-1]
        assert all(f"browser_alive={alive}" in message and "candidates=0" in message for message in heartbeats)
        assert browser.is_alive.call_count == len(heartbeats)
    else:
        assert heartbeats == []
        browser.is_alive.assert_not_called()
    browser.cancel.assert_called_once_with()
