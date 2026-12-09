"""Accessory delivery, confirmation, release, and closing never wait on Qt."""

import os
import subprocess
import sys
from threading import Event, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import ComponentStateDict
from pytrain.gui.controller.lcs_device_registry import ASC2
from pytrain.gui.controller.lcs_id_map import LcsOccupant
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Asc2Action, PdiCommand
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import accessory_controller as module
from pytrain_ui.qt.accessory_controller import AccessoryCatalogController
from tests.ui.test_qt_accessory_commands import add_descriptor, install_configured_accessories, occupy
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD


def wait_for(app, predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        app.processEvents()
        sleep(0.002)
    assert predicate()


@pytest.fixture
def accessory(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    states = ComponentStateDict(CommandScope.ACC)
    for initial_address in (24, 25):
        states[initial_address].update(Asc2Req(initial_address, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=0))
    monkeypatch.setattr(module.ComponentStateStore, "get", lambda: SimpleNamespace(get_all=lambda _scope: []))
    monkeypatch.setattr(module.ComponentStateStore, "get_state", lambda _scope, address, **_kwargs: states.get(address))
    monkeypatch.setattr(module.ConfiguredAccessorySet, "from_file", lambda: SimpleNamespace(configured_all=list))
    monkeypatch.setitem(vars(module), "occupants", lambda **_kwargs: [])
    monkeypatch.setitem(vars(module), "occupants_of", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(CommandDispatcher, "is_built", lambda: False)
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    controller = AccessoryCatalogController()
    yield controller, app, states
    controller.close()
    app.processEvents()


@pytest.mark.parametrize(
    "entry",
    ["bpc", "asc", "hold", "pulse", "read", "write", "command", "configured_pulse", "sensor"],
)
def test_every_accessory_delivery_entry_returns_while_transport_is_blocked(accessory, monkeypatch, entry):
    controller, app, states = accessory
    entered, release, done = Event(), Event(), Event()
    requests = []
    threads = []
    expected_count = 2 if entry == "hold" else 1
    expected_address = 25 if entry == "configured_pulse" else 24

    def send(request, **_kwargs):
        threads.append(get_ident())
        requests.append(request)
        if len(requests) == 1:
            entered.set()
            assert release.wait(2)
        if len(requests) == expected_count:
            done.set()

    monkeypatch.setattr(PdiReq, "send", send)
    monkeypatch.setattr(CommandReq, "send", send)
    if entry in {"pulse", "read", "write"}:
        states[24].update(Asc2Req(24, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=1))
        key = add_descriptor(controller, monkeypatch, "ASC2")
        if entry == "pulse":
            assert controller.pulseUncoupler(key, 3)
        elif entry == "read":
            assert controller.requestUncouplerRelays(key)
        else:
            assert controller.setUncouplerRelays(key, 1, 1)
    elif entry in {"bpc", "asc", "hold"}:
        kind = "BPC2" if entry == "bpc" else "ASC2"
        occupy(monkeypatch, (kind, "acc_8"))
        add_descriptor(controller, monkeypatch, kind)
        if entry == "hold":
            controller.holdQuickAction(24, True)
        else:
            controller.quickAction("ON", 24, kind)
    elif entry == "command":
        install_configured_accessories(
            controller, monkeypatch, {"gui": "culvert", "instance_id": "test", "tmcc_id": 24}
        )
        assert controller.activateConfiguredOperation("configured:test", "action", "on")
    elif entry == "configured_pulse":
        states[24].update(Asc2Req(24, PdiCommand.ASC2_RX, Asc2Action.CONTROL1, values=1))
        install_configured_accessories(
            controller, monkeypatch, {"gui": "fire", "instance_id": "test", "tmcc_ids": {"power": 24, "alarm": 25}}
        )
        assert controller.activateConfiguredOperation("configured:test", "alarm", "fire")
    else:
        key = add_descriptor(controller, monkeypatch, "SENSOR")
        controller.setSensorSequence(key, 6)
    try:
        assert entered.wait(1)
        assert not done.is_set()
        if entry == "hold":
            controller.holdQuickAction(24, False)
        app.processEvents()
        assert not release.is_set()
        release.set()
        wait_for(app, done.is_set)
        assert len(requests) == expected_count
        assert all(thread != get_ident() for thread in threads)
        assert all(
            (getattr(request, "tmcc_id", None) or getattr(request, "address", None)) == expected_address
            for request in requests
        )
        if entry == "hold":
            assert [request.values for request in requests] == [1, 0]
    finally:
        release.set()


def prepare_relays(controller, states, monkeypatch):
    states[24].update(Asc2Req(24, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=1))
    occupant = LcsOccupant(24, ASC2, ASC2.mode_for_pdi_mode(1), 1, scope=CommandScope.ACC)
    monkeypatch.setitem(vars(module), "occupants", lambda **_kwargs: [occupant])
    monkeypatch.setitem(vars(module), "occupants_of", lambda address, **_kwargs: [occupant] if address == 24 else [])
    controller.reload()
    return next(row["key"] for row in controller.rows if row["kind"] == "ASC2")


def test_relay_confirmation_timeout_starts_only_after_delivery(accessory, monkeypatch):
    controller, app, states = accessory
    key = prepare_relays(controller, states, monkeypatch)
    clock = Mock(return_value=100.0)
    monkeypatch.setitem(vars(module), "monotonic", clock)
    entered, release = Event(), Event()

    def send(_request):
        entered.set()
        assert release.wait(2)

    monkeypatch.setattr(PdiReq, "send", send)
    try:
        assert controller.setUncouplerRelays(key, 1, 1)
        assert entered.wait(1)
        clock.return_value = 1000.0
        # Exercise elapsed-time handling without waiting on a real timeout.
        # noinspection PyProtectedMember
        controller._expire_relay_requests()
        assert controller.operatingView(key)["relayPendingMask"] == 1
        assert controller.operatingView(key)["relayStatus"] == "Sending relay command…"
        release.set()
        wait_for(app, lambda: controller.operatingView(key)["relayStatus"].startswith("Waiting"))
        clock.return_value = 1001.0
        # noinspection PyProtectedMember
        controller._expire_relay_requests()
        assert controller.operatingView(key)["relayPendingMask"] == 1
        clock.return_value = 1003.0
        # noinspection PyProtectedMember
        controller._expire_relay_requests()
        assert controller.operatingView(key)["relayPendingMask"] == 0
        assert "not confirmed" in controller.operatingView(key)["relayStatus"]
    finally:
        release.set()


def test_early_readback_and_delivery_failure_do_not_leave_pending_relays(accessory, monkeypatch):
    controller, app, states = accessory
    key = prepare_relays(controller, states, monkeypatch)
    entered, release, delivered = Event(), Event(), Event()

    def send(_request):
        entered.set()
        assert release.wait(2)
        delivered.set()

    monkeypatch.setattr(PdiReq, "send", send)
    try:
        assert controller.setUncouplerRelays(key, 1, 1)
        assert entered.wait(1)
        # Deliver the real device-response entry point before its send acknowledgment.
        # noinspection PyProtectedMember
        controller._pdi_command(Asc2Req(24, PdiCommand.ASC2_RX, Asc2Action.CONTROL2, values=1, valids=1))
        assert controller.operatingView(key)["relayPendingMask"] == 0
        release.set()
        wait_for(app, delivered.is_set)
        app.processEvents()
        assert controller.operatingView(key)["relayStatus"] == ""
        monkeypatch.setattr(PdiReq, "send", Mock(side_effect=OSError("device unavailable")))
        assert controller.setUncouplerRelays(key, 0, 1)
        wait_for(app, lambda: controller.operatingView(key)["relayPendingMask"] == 0)
        assert "device unavailable" in controller.operatingView(key)["relayStatus"]
    finally:
        release.set()


def test_close_releases_a_held_output_without_joining_its_blocked_on_request(accessory, monkeypatch):
    controller, app, _states = accessory
    occupy(monkeypatch, ("ASC2", "acc_8"))
    entered, release, off = Event(), Event(), Event()
    release_threads = []

    def send(request):
        if request.values:
            entered.set()
            assert release.wait(2)
        else:
            release_threads.append(get_ident())
            off.set()

    monkeypatch.setattr(PdiReq, "send", send)
    try:
        controller.holdQuickAction(24, True)
        assert entered.wait(1)
        controller.close()
        assert not release.is_set()
        assert off.wait(1), "A held output's release must not wait for the ordinary sender"
        assert len(release_threads) == 1 and release_threads[0] != get_ident()
        app.processEvents()
    finally:
        release.set()


# Real two-pane navigation must continue while a BPC2 request waits for transport.
# noinspection SpellCheckingInspection
ACCESSORY_DELIVERY_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event
from PySide6.QtQml import QQmlEngine
from pytrain.pdi.pdi_req import PdiReq
applications = []
def factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    entered, release, finished = Event(), Event(), Event()
    def checks():
        window = next(w for w in app.allWindows() if w.isVisible())
        try:
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.left
            controller = pane.controllers["accessoryCatalogController"]
            row = next(row for row in controller.rows if row["kind"]=="BPC2" and row["primaryTmccId"]==60)
            pane.evaluate('window.changeScope("ACCESSORY",false)')
            pane.workspace.setProperty("activeAccessoryKey",row["key"])
            pane.workspace.setProperty("accessoryOperatingVisible",True)
            QTest.qWait(40)
            def send(_request, **_kwargs):
                entered.set()
                assert release.wait(8)
                finished.set()
            with patch.object(PdiReq,"send",send):
                controller.quickAction("ON",60,"BPC2")
                wait_until(entered.is_set)
                assert not finished.is_set()
                back = visual_named(pane.workspace,"accessoryBackButton")
                assert back is not None and back.isVisible()
                QTest.mouseClick(window,Qt.LeftButton,pos=back.mapToScene(back.boundingRect().center()).toPoint())
                assert not pane.workspace.property("accessoryOperatingVisible")
                other = visual_named(deck.right.workspace,"scopeButton-ROUTE")
                QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                assert deck.right.workspace.property("activeScope")=="ROUTE"
                assert not finished.is_set() and not window.grabWindow().isNull()
                release.set()
                wait_until(finished.is_set)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            window.close()
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_accessory_back_and_opposite_pane_work_during_blocked_power_delivery():
    result = subprocess.run(
        [sys.executable, "-c", ACCESSORY_DELIVERY_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
