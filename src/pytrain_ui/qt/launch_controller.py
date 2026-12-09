"""Launch Pad commands and countdown without a legacy GUI or per-state watcher."""

from __future__ import annotations

from contextlib import nullcontext
import logging
from threading import Thread
from time import monotonic

from PySide6.QtCore import QObject, Property, Qt, QTimer, Signal, Slot

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum as Aux
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum as Engine

from .command_sender import QueuedCommandSender
from .snapshot_loader import SnapshotLoader

log = logging.getLogger(__name__)


class LaunchPadController(QObject):
    changed = Signal()
    commandReceived = Signal(object)
    failed = Signal(str)

    def __init__(
        self, tmcc_id: int = 39, track_id: int | None = None, *, request_sender=None, background_refresh=False
    ):
        super().__init__()
        if not 1 <= tmcc_id <= 99 or (track_id is not None and not 1 <= track_id <= 99):
            raise ValueError("Launch Pad and track addresses must be between 1 and 99")
        self._owned_sender = QueuedCommandSender(coalesce_throttles=False) if request_sender is None else None
        self._request_sender = request_sender or self._owned_sender.submit
        self._id = tmcc_id
        self._track = track_id
        self._closed = False
        self._live_state = self._read_live() if background_refresh else None
        self._live_loader = (
            SnapshotLoader(self._read_live, self, publish_intermediate=True) if background_refresh else None
        )
        if self._live_loader is not None:
            self._live_loader.ready.connect(self._apply_live)
        self._powered = False
        self._running = False
        self._counter = 0
        self._message = ""
        self._siren = False
        self._klaxon = False
        self._last_command = None
        self._last_at = 0.0
        self._sequence_at = None
        self._dispatcher = CommandDispatcher.get()
        self.commandReceived.connect(self._receive, Qt.ConnectionType.QueuedConnection)
        self.failed.connect(self._failure, Qt.ConnectionType.QueuedConnection)
        self._dispatcher.subscribe(self._command, CommandScope.ENGINE, tmcc_id)
        self._subscribed = True
        self._timer = QTimer(self)
        self._timer.setInterval(1090)
        self._timer.timeout.connect(self._tick)
        self._siren_timer = QTimer(self)
        self._siren_timer.setSingleShot(True)
        self._siren_timer.timeout.connect(self._siren_off)
        self._klaxon_timer = QTimer(self)
        self._klaxon_timer.setSingleShot(True)
        self._klaxon_timer.timeout.connect(self._klaxon_off)
        self._lights_timer = QTimer(self)
        self._lights_timer.setSingleShot(True)
        self._lights_timer.timeout.connect(self._lights_off)

    def _send(self, command, data=0, **kwargs):
        if not self._closed:
            self._request_sender(CommandReq.build(command, self._id, data=data), **kwargs)

    @Property(int, constant=True)
    def tmccId(self) -> int:
        return self._id

    def _read_live(self):
        state = ComponentStateStore.get_state(CommandScope.ENGINE, self._id, create=False)
        with getattr(state, "synchronizer", nullcontext()):
            return state is not None and not state.is_deleted, bool(state and state.is_aux2)

    @Slot(object)
    def _apply_live(self, values):
        if not self._closed and values != self._live_state:
            self._live_state = values
            self.changed.emit()

    @Property("QVariantMap", notify=changed)
    def model(self) -> dict:
        available, lights = self._live_state if self._live_state is not None else self._read_live()
        count = abs(self._counter)
        return {
            "title": "Pad 39A" if self._id == 39 else f"Pad {self._id}",
            "available": available,
            "powered": self._powered,
            "lights": lights,
            "siren": self._siren,
            "klaxon": self._klaxon,
            "running": self._running,
            "prefix": "Launch" if self._counter < 0 else "T-Minus",
            "countdown": f"{'+' if self._counter < 0 else '-'}{count // 60:02d}:{count % 60:02d}",
            "message": self._message,
        }

    def _command(self, command):
        self.commandReceived.emit(command)

    def applyStateChanges(self, changes):
        if not self._closed and any(
            change.scope == CommandScope.ENGINE and change.address == self._id for change in changes
        ):
            if self._live_loader is not None:
                self._live_loader.refresh()
            else:
                self.changed.emit()

    def _start(self, seconds=80):
        self._powered = True
        self._running = True
        self._counter = seconds
        self._message = "All Systems Nominal"
        self._timer.start()
        self.changed.emit()

    @Slot()
    def launch(self):
        if self._closed or self._running or not self.model["available"] or not self._powered:
            return
        self._start()

        def send_sequence():
            try:
                if not self._closed:
                    action = CommandReq.build(Engine.AUX1_OPTION_ONE, self._id).as_action(duration=3.25)
                    if not self._closed:
                        action()
            except Exception as exc:
                log.exception("Unable to start launch sequence")
                if not self._closed:
                    self.failed.emit(str(exc))

        Thread(target=send_sequence, name="PyTrain launch sequence", daemon=True).start()

    @Slot()
    def abort(self):
        if self._closed:
            return
        self._send(Engine.RESET_ONLY)
        self._abort()

    def _abort(self):
        self._message = "** Self Destruct **" if self._running and self._counter < 0 else "** Launch Aborted **"
        self._running = False
        self._timer.stop()
        self.changed.emit()

    @Slot()
    def togglePower(self):
        if self._closed or not self.model["available"]:
            return
        self._powered = not self._powered
        self._running = False
        self._timer.stop()
        self._counter = 0
        self._message = ""
        if self._powered:
            if self._track:
                self._request_sender(CommandReq.build(Aux.AUX1_OPT_ONE, self._track))
            self._send(Engine.START_UP_IMMEDIATE, delay=0.5)
        else:
            if self.model["lights"]:
                self._send(Engine.AUX2_OFF, repeat=2)
            self._send(Engine.SHUTDOWN_IMMEDIATE)
            self._klaxon = False
        self.changed.emit()

    @Slot(str)
    def operate(self, action):
        if self._closed or not self._powered:
            return
        commands = {
            "lights": (Engine.AUX2_OFF if self.model["lights"] else Engine.AUX2_ON, 0),
            "siren": (Engine.BLOW_HORN_ONE, 0),
            "klaxon": (Engine.RING_BELL, 0),
            "left": (Engine.NUMERIC, 6),
            "right": (Engine.NUMERIC, 3),
            "engineer": (Engine.NUMERIC, 2),
            "tower": (Engine.NUMERIC, 7),
        }
        if action in commands:
            command, data = commands[action]
            self._send(command, data, repeat=2 if action in {"left", "right"} else 1)

    @Slot(object)
    def _receive(self, request):
        if self._closed:
            return
        now = monotonic()
        command = request.command
        if request.is_halt or request.is_system_halt:
            self._abort()
            return
        if command == Engine.AUX1_OPTION_ONE:
            if self._sequence_at is None or now - self._last_at > 5:
                self._sequence_at = now
            elif now - self._sequence_at > 3.1 and not self._running:
                self._start()
                self._send(Engine.NUMERIC, 6)
                self._send(Engine.BLOW_HORN_ONE)
                self._sequence_at = None
        else:
            self._sequence_at = None
            if request != self._last_command or now - self._last_at >= 1:
                if command == Engine.REAR_COUPLER:
                    self._start(15)
                elif command == Engine.FRONT_COUPLER:
                    self._start(0)
                elif command == Engine.NUMERIC and request.data in {3, 6}:
                    self._powered = True
                    if self._last_command and self._last_command.command != Engine.AUX1_OPTION_ONE:
                        self._send(Engine.AUX2_ON)
                        self._klaxon = True
                        if request.data == 6:
                            self._klaxon_timer.start(4000)
                            self._lights_timer.start(6000)
                elif command == Engine.NUMERIC and request.data == 5:
                    self._powered = False
                    self._running = False
                    self._timer.stop()
                elif command == Engine.RESET_ONLY or command == Engine.NUMERIC and request.data == 0:
                    if self._running:
                        self._abort()
                elif command == Engine.BLOW_HORN_ONE:
                    if not self._siren:
                        self._siren = True
                        self._siren_timer.start(11000)
                elif command == Engine.RING_BELL:
                    self._klaxon = not self._klaxon
                elif command == Engine.START_UP_IMMEDIATE:
                    self._powered = True
                elif command == Engine.SHUTDOWN_IMMEDIATE:
                    self._powered = False
                    self._running = False
                    self._timer.stop()
        self._last_command, self._last_at = request, now
        self.changed.emit()

    def _tick(self):
        self._counter -= 1
        if self._counter <= -30:
            self._counter = 0
            self._running = False
            self._timer.stop()
        self.changed.emit()

    def _siren_off(self):
        self._siren = False
        self.changed.emit()

    def _klaxon_off(self):
        self._klaxon = False
        self.changed.emit()

    def _lights_off(self):
        if not self._closed:
            self._send(Engine.AUX2_OFF)

    @Slot(str)
    def _failure(self, message):
        if not self._closed:
            self._abort()
            self._message = message or "Unable to send the launch sequence"
            self.changed.emit()

    def close(self):
        self._closed = True
        if self._live_loader is not None:
            self._live_loader.close()
        self._running = False
        self._timer.stop()
        self._siren_timer.stop()
        self._klaxon_timer.stop()
        self._lights_timer.stop()
        if self._owned_sender is not None:
            self._owned_sender.close()
        if self._subscribed:
            try:
                self._dispatcher.unsubscribe(self._command, CommandScope.ENGINE, self._id)
            except Exception as exc:
                log.warning("Unable to unsubscribe Launch Pad; continuing shutdown: %s", exc)
            else:
                self._subscribed = False
