"""Preserve Launch Pad command mappings, feedback, and best-effort lifecycle."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QTimer

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum as Engine
from pytrain_ui.qt import launch_controller as module
from pytrain_ui.qt.launch_controller import LaunchPadController


@pytest.fixture
def launch(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    state = SimpleNamespace(is_deleted=False, is_aux2=False)
    monkeypatch.setattr(
        ComponentStateStore, "get_state", lambda _scope, address, create=False: state if address == 39 else None
    )
    dispatcher = Mock()
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=dispatcher))
    sent = []
    monkeypatch.setattr(CommandReq, "send", lambda packet, **kwargs: sent.append((packet, kwargs)))
    controller = LaunchPadController(39, 4, request_sender=lambda request, **kwargs: request.send(**kwargs))
    yield controller, sent, dispatcher, app, state
    controller.close()


def test_launch_only_subscribes_to_its_engine_and_track_power_precedes_startup(launch):
    controller, sent, dispatcher, _, _ = launch
    dispatcher.subscribe.assert_called_once()
    assert dispatcher.subscribe.call_args.args[1:] == (CommandScope.ENGINE, 39)
    controller.togglePower()
    assert controller.model["powered"]
    assert [(packet.scope, packet.tmcc_id) for packet, _ in sent] == [(CommandScope.ACC, 4), (CommandScope.ENGINE, 39)]
    assert sent[1][0].command is Engine.START_UP_IMMEDIATE
    assert sent[1][1] == {"delay": 0.5}
    controller.togglePower()
    assert sent[-1][0].command is Engine.SHUTDOWN_IMMEDIATE
    assert not controller.model["powered"]


@pytest.mark.parametrize(
    "action,command,data",
    [
        ("left", Engine.NUMERIC, 6),
        ("right", Engine.NUMERIC, 3),
        ("engineer", Engine.NUMERIC, 2),
        ("tower", Engine.NUMERIC, 7),
        ("siren", Engine.BLOW_HORN_ONE, 0),
        ("klaxon", Engine.RING_BELL, 0),
        ("lights", Engine.AUX2_ON, 0),
    ],
)
def test_launch_controls_preserve_existing_addresses_and_commands(launch, action, command, data):
    controller, sent, _, _, _ = launch
    controller.operate(action)
    assert sent == []
    controller.togglePower()
    sent.clear()
    controller.operate(action)
    assert len(sent) == 1
    packet, kwargs = sent[0]
    assert (packet.command, packet.tmcc_id, packet.data) == (command, 39, data)
    assert kwargs["repeat"] == (2 if action in {"left", "right"} else 1)


def test_external_launch_feedback_starts_countdown_and_abort_resets(launch):
    controller, sent, _, app, _ = launch
    controller.commandReceived.emit(CommandReq.build(Engine.REAR_COUPLER, 39))
    app.processEvents()
    assert controller.model["powered"]
    assert controller.model["running"]
    assert controller.model["countdown"] == "-00:15"
    controller.abort()
    assert sent[-1][0].command is Engine.RESET_ONLY
    assert not controller.model["running"]
    assert controller.model["message"] == "** Launch Aborted **"


def test_launch_sequence_is_submitted_to_worker_and_failure_returns_to_gui(launch, monkeypatch):
    controller, _, _, app, _ = launch
    worker = Mock()
    monkeypatch.setitem(vars(module), "Thread", worker)
    monkeypatch.setattr(CommandReq, "as_action", Mock(side_effect=OSError("offline")))
    controller.togglePower()
    controller.launch()
    assert controller.model["running"]
    worker.return_value.start.assert_called_once_with()
    assert worker.call_args.kwargs["daemon"]
    worker.call_args.kwargs["target"]()
    app.processEvents()
    assert not controller.model["running"]
    assert controller.model["message"] == "offline"


def test_launch_shutdown_ignores_late_feedback_and_retries_failed_unsubscribe(launch, caplog):
    controller, _, dispatcher, app, _ = launch
    dispatcher.unsubscribe.side_effect = RuntimeError("cleanup failed")
    controller.close()
    assert "continuing shutdown" in caplog.text
    controller.commandReceived.emit(CommandReq.build(Engine.REAR_COUPLER, 39))
    app.processEvents()
    assert not controller.model["running"]
    dispatcher.unsubscribe.side_effect = None
    controller.close()
    assert dispatcher.unsubscribe.call_count == 2


@pytest.mark.parametrize("address,track", [(0, None), (100, None), (39, 0), (39, 100)])
def test_invalid_launch_addresses_are_rejected(address, track):
    with pytest.raises(ValueError):
        LaunchPadController(address, track)


@pytest.mark.parametrize("halt_command", ["HALT", "SYSTEM_HALT"])
def test_halt_broadcast_stops_launch_without_sending_another_command(launch, halt_command):
    from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum
    from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2HaltCommandEnum

    controller, sent, _, app, _ = launch
    controller.commandReceived.emit(CommandReq.build(Engine.REAR_COUPLER, 39))
    app.processEvents()
    command = TMCC1HaltCommandEnum.HALT if halt_command == "HALT" else TMCC2HaltCommandEnum.HALT
    controller.commandReceived.emit(CommandReq.build(command))
    app.processEvents()
    assert not controller.model["running"]
    assert sent == []


def test_external_gantry_retract_preserves_startup_lights_and_klaxon(launch):
    controller, sent, _, app, _ = launch
    for command in (CommandReq.build(Engine.START_UP_IMMEDIATE, 39), CommandReq.build(Engine.NUMERIC, 39, data=6)):
        controller.commandReceived.emit(command)
        app.processEvents()
    assert controller.model["powered"]
    assert controller.model["klaxon"]
    assert sent[-1][0].command is Engine.AUX2_ON
    controller.close()
    assert not controller.model["running"]


def test_siren_uses_the_original_eleven_second_window_without_extending_on_repeated_commands(launch, monkeypatch):
    controller, _, _, app, _ = launch
    monkeypatch.setitem(vars(module), "monotonic", Mock(side_effect=[0, 2, 4]))
    packet = CommandReq.build(Engine.BLOW_HORN_ONE, 39)
    controller.commandReceived.emit(packet)
    app.processEvents()
    timer = next(item for item in controller.findChildren(QTimer) if item.interval() == 11000)
    assert controller.model["siren"]
    timer.start(1000)
    controller.commandReceived.emit(packet)
    app.processEvents()
    assert timer.interval() == 1000, "Repeated feedback must not extend an active siren cycle"
    timer.timeout.emit()
    assert not controller.model["siren"]
    controller.commandReceived.emit(packet)
    app.processEvents()
    assert controller.model["siren"]
    assert timer.interval() == 11000


def test_klaxon_toggles_on_commands_and_gantry_retraction_expires_after_four_seconds(launch, monkeypatch):
    controller, _, _, app, _ = launch
    monkeypatch.setitem(vars(module), "monotonic", Mock(side_effect=[0, 2, 4, 6]))
    for command in (CommandReq.build(Engine.START_UP_IMMEDIATE, 39), CommandReq.build(Engine.NUMERIC, 39, data=6)):
        controller.commandReceived.emit(command)
        app.processEvents()
    assert controller.model["klaxon"]
    timer = next(item for item in controller.findChildren(QTimer) if item.interval() == 4000)
    timer.timeout.emit()
    assert not controller.model["klaxon"]
    for expected in (True, False):
        controller.commandReceived.emit(CommandReq.build(Engine.RING_BELL, 39))
        app.processEvents()
        assert controller.model["klaxon"] is expected


def test_launch_worker_preserves_order_and_close_cancels_queued_timer_work(launch, monkeypatch):
    from threading import Event, get_ident

    _controller, _, _, app, _ = launch
    entered, release, delivered = Event(), Event(), Event()
    packets = []

    def send(request, **kwargs):
        packets.append((request, kwargs, get_ident()))
        if len(packets) == 1:
            entered.set()
            assert release.wait(2)
        if len(packets) == 4:
            delivered.set()

    monkeypatch.setattr(CommandReq, "send", send)
    background = LaunchPadController(39, 4)
    try:
        background.togglePower()
        assert entered.wait(1)
        background.operate("left")
        background.operate("siren")
        app.processEvents()
        assert len(packets) == 1
        release.set()
        assert delivered.wait(1)
        assert [packet.command for packet, _, _ in packets] == [
            module.Aux.AUX1_OPT_ONE,
            Engine.START_UP_IMMEDIATE,
            Engine.NUMERIC,
            Engine.BLOW_HORN_ONE,
        ]
        assert packets[1][1] == {"delay": 0.5} and packets[2][1] == {"repeat": 2}
        assert all(thread != get_ident() for _, _, thread in packets)
        background.commandReceived.emit(CommandReq.build(Engine.REAR_COUPLER, 39))
        app.processEvents()
        assert background.property("model")["running"]
        background.close()
        assert not background.property("model")["running"]
        assert all(not timer.isActive() for timer in background.findChildren(QTimer))
        background.operate("left")
        assert len(packets) == 4
    finally:
        release.set()
        background.close()


def test_launch_close_and_abort_ui_return_while_first_delivery_is_blocked(launch, monkeypatch):
    from threading import Event

    _controller, _, _, app, _ = launch
    entered, release, done = Event(), Event(), Event()

    def send(_request, **_kwargs):
        entered.set()
        assert release.wait(2)
        done.set()

    monkeypatch.setattr(CommandReq, "send", send)
    background = LaunchPadController(39, 4)
    try:
        background.togglePower()
        assert entered.wait(1)
        background.commandReceived.emit(CommandReq.build(Engine.REAR_COUPLER, 39))
        app.processEvents()
        background.abort()
        assert not background.property("model")["running"]
        background.close()
        app.processEvents()
        assert not done.is_set()
    finally:
        release.set()
        assert done.wait(1)
        background.close()
