#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import abc
import ipaddress
import logging
import sched
import socket
import sys
import threading
import time
import uuid
from ipaddress import IPv4Address, IPv6Address
from queue import Empty, Queue
from threading import Condition, Event, Lock, Thread

from ..db.component_state import ComponentState
from ..pdi.pdi_req import PdiReq
from ..protocol.command_def import CommandDefEnum
from ..protocol.command_req import CommandReq
from ..protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum

if sys.version_info >= (3, 11):
    from typing import Any, Dict, Set

import serial
from serial.serialutil import SerialException

from ..protocol.constants import (
    DEFAULT_ADDRESS,
    DEFAULT_BAUDRATE,
    DEFAULT_PORT,
    DEFAULT_PULSE,
    DEFAULT_QUEUE_SIZE,
    DEFAULT_SER2_THROTTLE_DELAY,
    DEFAULT_SERVER_PORT,
    DEFAULT_VALID_BAUDRATES,
    PROGRAM_NAME,
    CommandScope,
)

log = logging.getLogger(__name__)


class CommBuffer(abc.ABC):
    from ..db.component_state import ComponentState

    __metaclass__ = abc.ABCMeta

    _instance = None
    _lock = Lock()

    def __new__(cls, *args, **kwargs):
        """
        Provides singleton functionality. We only want one instance
        of this class in a process
        """
        with cls._lock:
            if CommBuffer._instance is None:
                CommBuffer._instance = super(CommBuffer, cls).__new__(cls)
                CommBuffer._instance._initialized = False
            return CommBuffer._instance

    @staticmethod
    def parse_server(
        server: str | IPv4Address | IPv6Address | None, port: str | int, server_port: int = 0
    ) -> tuple[IPv4Address | IPv6Address | None, str | int]:
        if server is not None:
            try:
                if isinstance(server, str):
                    server = ipaddress.ip_address(socket.gethostbyname(server))
                if server_port > 0:
                    port = server_port
                elif isinstance(port, str) and not port.isnumeric():
                    port = str(DEFAULT_SERVER_PORT)
            except Exception as e:
                log.error(f"Failed to resolve {server}: {e}")
                log.exception(e)
                raise e
        return server, port

    @classmethod
    def build(
        cls,
        queue_size: int = DEFAULT_QUEUE_SIZE,
        baudrate: int = DEFAULT_BAUDRATE,
        port: str | int = DEFAULT_PORT,
        server: IPv4Address | IPv6Address | str | None = None,
        ser2=False,
    ) -> CommBufferSingleton | CommBufferProxy:
        if cls._instance:
            return cls._instance
        """
        We only want one or the other of these buffers per process
        """
        server, port = cls.parse_server(server, port)
        if server is None:
            return CommBufferSingleton(queue_size=queue_size, baudrate=baudrate, port=str(port), ser2=ser2)
        else:
            return CommBufferProxy(server, int(port))

    @classmethod
    def get(cls) -> CommBuffer:
        if cls._instance is None:
            raise AttributeError("CommBuffer has not been initialized")
        return cls._instance

    @classmethod
    def stop(cls) -> None:
        with cls._lock:
            if cls._instance is not None:
                cls._instance.shutdown()

    @classmethod
    def is_built(cls) -> bool:
        return cls._instance is not None

    # noinspection PyProtectedMember
    @classmethod
    def cancel_delayed_requests(
        cls,
        motive: Any = DEFAULT_ADDRESS,
        scope: CommandScope | None = None,
        requests: set[CommandDefEnum] | None = None,
    ) -> None:
        if cls.is_built():
            from ..db.engine_state import EngineState

            if isinstance(motive, EngineState):
                scope = motive.scope
                tmcc_id = motive.tmcc_id
            elif isinstance(motive, int):
                tmcc_id = motive
            else:
                raise ValueError(f"Invalid motive: {motive}")
            # Cancel delayed requests for the given tmcc_id/scope/request set
            cls._instance._cancel_delayed_requests(tmcc_id, scope, requests)

    @classmethod
    def is_server(cls) -> bool:
        if not cls.is_built():
            raise ValueError("CommBuffer is not built")
        return isinstance(cls._instance, CommBufferSingleton)

    @classmethod
    def is_client(cls) -> bool:
        return isinstance(cls._instance, CommBufferProxy)

    @classmethod
    def no_ser2(cls) -> bool:
        return True

    @classmethod
    def server_port(cls) -> int | None:
        return None

    @classmethod
    def server_ip(cls) -> str | None:
        return None

    def _cancel_delayed_requests_on_enqueue(self, request: CommandReq, delay_handler: DelayHandler) -> None:
        from ..db.engine_state import CANCEL_PENDINGS_ON_ENQUEUE
        from ..protocol.sequence.ramped_speed_req import CANCELABLE_REQUESTS

        """
        Cancel any pending requests if the command we're about to send/enqueue
        would cause pending requests to be canceled when it was received.
        """
        if delay_handler.has_scheduled and request and request.scope in {CommandScope.ENGINE, CommandScope.TRAIN}:
            if request.command in CANCEL_PENDINGS_ON_ENQUEUE:
                log.debug(f"Canceling pending requests for {request.command} due to enqueue")
                self._cancel_delayed_requests(request.tmcc_id, request.scope, CANCELABLE_REQUESTS)

    @abc.abstractmethod
    def _cancel_delayed_requests(
        self,
        tmcc_id: int,
        scope: CommandScope | None = None,
        requests: set[CommandDefEnum] | None = None,
    ) -> None: ...

    @abc.abstractmethod
    def enqueue_command(
        self,
        command: bytes | CommandReq | PdiReq,
        delay: float = 0,
        was_delayed: bool = False,
    ) -> None:
        """
        Enqueue the command to send to the Lionel LCS SER2
        """
        ...

    @abc.abstractmethod
    def update_state(self, state: ComponentState | CommandReq | PdiReq | bytes) -> None:
        """
        Update all nodes with the state change
        """
        ...

    @abc.abstractmethod
    def shutdown(self, immediate: bool = False) -> None: ...

    @abc.abstractmethod
    def register(self, port: int = DEFAULT_SERVER_PORT) -> None: ...

    @abc.abstractmethod
    def disconnect(self, port: int = DEFAULT_SERVER_PORT) -> None: ...

    @abc.abstractmethod
    def sync_state(self, port: int = DEFAULT_SERVER_PORT) -> None: ...

    @abc.abstractmethod
    def start_heart_beat(self, port: int = DEFAULT_SERVER_PORT): ...

    @abc.abstractmethod
    def join(self) -> None: ...

    @property
    @abc.abstractmethod
    def num_queued_requests(self) -> int: ...

    @property
    @abc.abstractmethod
    def server_version(self) -> tuple[int, int, int]: ...

    @property
    @abc.abstractmethod
    def base3_address(self) -> str: ...

    @base3_address.setter
    @abc.abstractmethod
    def base3_address(self, value: str) -> None: ...

    @property
    @abc.abstractmethod
    def session_id(self) -> uuid.UUID: ...


class CommBufferSingleton(CommBuffer, Thread):
    def __init__(
        self,
        queue_size: int = DEFAULT_QUEUE_SIZE,
        baudrate: int = DEFAULT_BAUDRATE,
        port: str = DEFAULT_PORT,
        ser2: bool = False,
    ) -> None:
        if self._initialized:
            return
        else:
            self._initialized = True
        if baudrate not in DEFAULT_VALID_BAUDRATES:
            raise ValueError(f"Invalid baudrate: {baudrate}")
        super().__init__(daemon=True, name=f"{PROGRAM_NAME} TMCC Command Buffer")
        self._baudrate = baudrate
        self._port = port
        self._queue_size = queue_size
        self._ser2 = ser2
        queue_size = queue_size or DEFAULT_QUEUE_SIZE
        assert queue_size > 0
        self._queue = Queue(queue_size)
        self._base3_address = None
        self._shutdown_signalled = False
        self._last_output_at = 0  # used to throttle writes to LCS SER2
        # if there is no Ser2, send commands via Base 3
        from ..pdi.base3_buffer import Base3Buffer

        self._base3: Base3Buffer | None = None
        self._use_base3 = False
        self._tmcc_dispatcher = None
        self._uuid: uuid.UUID = uuid.uuid4()  # uniquely identify this instance of the server

        # start the consumer threads
        self._scheduler = DelayHandler(self)
        self.start()

    @property
    def num_queued_requests(self) -> int:
        return self._scheduler.queued_requests

    def _cancel_delayed_requests(
        self,
        tmcc_id: int,
        scope: CommandScope | None = None,
        requests: set[CommandDefEnum] | None = None,
    ) -> None:
        self._scheduler.cancel_delayed_requests(tmcc_id, scope, requests)

    def update_state(self, state: ComponentState | CommandReq | PdiReq | bytes) -> None:
        """
        Force a state update through the system. Used to handle
        non-Lionel actors, like automatic train control blocks.
        """
        from ..pdi.constants import PDI_EOP, PDI_SOP
        from ..pdi.pdi_listener import PdiDispatcher
        from .command_listener import CommandDispatcher

        # if we got a state, remember it, otherwise, we have to
        # parse the byte stream and convert
        if isinstance(state, ComponentState):
            state = state.as_bytes
            if isinstance(state, list):
                state = b"".join(state)

        state_cmds = []
        if isinstance(state, bytes):
            # this is the hard one, the byte stream could be a mixture of PDI and TMCC
            # commands; we have to go thru and dispatch to the correct listener. With
            # that said, as a simplification, we will assume that the methods that call
            # this function are not mixed modal and the byte stream will either be a
            # CommandReq or a PdiReq
            # TODO: parse mixed modal stream
            if state[0] == PDI_SOP and state[-1] == PDI_EOP:
                state_cmds.append(PdiReq.from_bytes(state))
            else:
                state_cmds.append(CommandReq.from_bytes(state))
        elif isinstance(state, CommandReq):
            state_cmds.append(state)
        elif isinstance(state, PdiReq):
            state_cmds.append(state)
        else:
            raise AttributeError(f"Invalid state: {state!r}")
        from ..protocol.multibyte.multibyte_constants import PyTrainCommandEnum

        for state_cmd in state_cmds:
            if isinstance(state_cmd, CommandReq) and isinstance(state_cmd.command, PyTrainCommandEnum):
                # Route forwarded administrative requests to SYNC for policy-checked
                # execution; do not treat them as device updates or rebroadcast them.
                CommandDispatcher.get().publish(CommandScope.SYNC, state_cmd)
            elif isinstance(state_cmd, CommandReq):
                CommandDispatcher.get().offer(state_cmd)
            elif isinstance(state_cmd, PdiReq):
                PdiDispatcher.get().offer(state_cmd)

    def start_heart_beat(self, port: int = DEFAULT_SERVER_PORT):
        raise NotImplementedError

    @property
    def server_version(self) -> tuple[int, int, int]:
        from .. import get_version_tuple

        return get_version_tuple()

    @property
    def base3_address(self) -> str:
        return self._base3_address

    @base3_address.setter
    def base3_address(self, value: str) -> None:
        self._base3_address = value

    @property
    def session_id(self) -> uuid.UUID:
        return self._uuid

    @staticmethod
    def _current_milli_time() -> int:
        """
        Return the current time, in milliseconds past the "epoch"
        """
        return round(time.monotonic() * 1000)

    @property
    def port(self) -> str:
        return self._port

    @property
    def baudrate(self) -> int:
        return self._baudrate

    @property
    def is_ser2(self) -> bool:
        return self._ser2

    @property
    def is_use_base3(self) -> bool:
        return self._use_base3

    @is_use_base3.setter
    def is_use_base3(self, value: bool) -> None:
        from ..pdi.base3_buffer import Base3Buffer
        from .command_listener import CommandDispatcher

        self._use_base3 = value
        if value is True and self._base3 is None:
            with self._lock:
                if self._base3 is None:
                    self._base3 = Base3Buffer.get()
                if self._tmcc_dispatcher is None:
                    self._tmcc_dispatcher = CommandDispatcher.get()

    def enqueue_command(
        self,
        command: bytes | CommandReq | PdiReq,
        delay: float = 0,
        was_delayed: bool = False,
    ) -> None:
        from ..pdi.constants import PDI_SOP
        from ..protocol.multibyte.pytrain_command_req import PyTrainCommandReq

        if isinstance(command, PyTrainCommandReq) or (
            isinstance(command, bytes) and PyTrainCommandReq.is_command_frame(command)
        ):
            # Even raw administrative packets must never enter either hardware queue.
            self.update_state(command)
            return

        if command:
            if delay > 0:
                self._scheduler.schedule(delay, command)
            else:
                if log.isEnabledFor(logging.DEBUG):
                    if isinstance(command, bytes):
                        log.debug(f"Enqueue command 0x{command.hex()} (server, delayed: {was_delayed})")
                    else:
                        log.debug(f"Enqueue command {command} (server, delayed: {was_delayed})")
                if isinstance(command, CommandReq) or isinstance(command, PdiReq):
                    if isinstance(command, CommandReq) and not was_delayed:
                        self._cancel_delayed_requests_on_enqueue(request=command, delay_handler=self._scheduler)
                    command = command.as_bytes
                if command[0] == PDI_SOP:
                    # send to Base 3 if one is available
                    if self._base3:
                        self._base3.send(command)
                    else:
                        log.error(f"Request to send packet to Base 3, but no Base 3 available: {command.hex()}")
                else:
                    self._queue.put(command)

    def shutdown(self, immediate: bool = False) -> None:
        if immediate:
            with self._queue.mutex:
                self._queue.queue.clear()
                self._queue.all_tasks_done.notify_all()
                self._queue.unfinished_tasks = 0
        self._shutdown_signalled = True

    def join(self) -> None:
        super().join()

    def register(self, port: int = DEFAULT_SERVER_PORT) -> None:
        pass  # noop; used to register client

    def disconnect(self, port: int = DEFAULT_SERVER_PORT) -> None:
        pass  # noop; used to disconnect client

    def sync_state(self, port: int = DEFAULT_SERVER_PORT) -> None:
        pass  # noop; used by client to request server state

    def run(self) -> None:
        # if the queue is not empty AND _shutdown_signaled is False, then exit
        while self._queue is not None and not self._queue.empty() or not self._shutdown_signalled:
            data = None
            try:
                data = self._queue.get(block=True, timeout=0.25)
                if self.is_use_base3 is True or self.is_ser2 is False:
                    self.base3_send(data)
                else:
                    self.ser2_send(data)
            except Empty:
                pass
            except Exception as e:
                log.error(f"Error sending {data.hex() if isinstance(data, bytes) else data}")
                log.exception(e)
            finally:
                if data is not None:
                    self._queue.task_done()

    def ser2_send(self, data):
        try:
            with serial.Serial(self.port, self.baudrate) as ser:
                millis_since_last_output = self._current_milli_time() - self._last_output_at
                if millis_since_last_output < DEFAULT_SER2_THROTTLE_DELAY:
                    time.sleep((DEFAULT_SER2_THROTTLE_DELAY - millis_since_last_output) / 1000.0)
                # Write the command byte sequence
                ser.write(data)
                self._last_output_at = self._current_milli_time()
                # inform Base 3 of state change, if available
                from ..pdi.base3_buffer import Base3Buffer

                Base3Buffer.sync_state(data)
        except SerialException as se:
            # TODO: handle serial errors
            log.exception(se)

    def base3_send(self, data: bytes):
        from ..pdi.base3_buffer import Base3Buffer
        from ..pdi.constants import PdiCommand
        from ..pdi.pdi_req import TmccReq

        tmcc_cmd = CommandReq.from_bytes(data)
        if tmcc_cmd.is_noop:
            # noop commands are not sent to the base, but they do
            # convey state that must be sent to clients
            self._tmcc_dispatcher.offer(tmcc_cmd)
            Base3Buffer.sync_state(data, tmcc_cmd=tmcc_cmd)
        else:
            if tmcc_cmd.uses_d4_address:
                pdi_cmd = TmccReq(tmcc_cmd, PdiCommand.TMCC4_TX)
            else:
                pdi_cmd = TmccReq(tmcc_cmd, PdiCommand.TMCC_TX)
            if self._base3 is not None:
                self._base3.send(pdi_cmd.as_bytes)
            else:
                raise ValueError("Base3 buffer is not initialized")
            # also inform CommandDispatcher to update system state
            if self.is_ser2 is False or tmcc_cmd.is_force_state_update:
                self._tmcc_dispatcher.offer(tmcc_cmd)


COMM_ERROR_CODES: Dict[int, str] = {
    48: "ADDRESS IN USE",
    60: "TIMEOUT",
    61: "REFUSED",
    64: "HOST DOWN",
    65: "NO ROUTE",
    113: "NO ROUTE",
    120: "CONN ERR",
}


class CommBufferProxy(CommBuffer):
    """
    Allows a Raspberry Pi to "slave" to another so only one serial connection is needed
    """

    from ..db.component_state import ComponentState

    @classmethod
    def server_port(cls) -> int:
        # noinspection PyProtectedMember
        if cls.is_built() is True and cls.is_client() is True:
            # noinspection PyProtectedMember
            return cls._instance._port
        raise AttributeError("CommBufferProxy must be built first")

    # noinspection PyProtectedMember
    @classmethod
    def server_ip(cls) -> str:
        if cls.is_built() is True and cls.is_client() is True and cls._instance._ephemeral_port:
            return cls._instance._ephemeral_port[0]
        raise AttributeError("CommBufferProxy must be built first")

    def __init__(self, server: IPv4Address | IPv6Address | None = None, port: int = DEFAULT_SERVER_PORT) -> None:
        if self._initialized:
            return
        else:
            self._initialized = True
        super().__init__()
        self._scheduler = DelayHandler(self)
        self._server = server
        self._port = port
        self._ephemeral_port = None
        self._client_port = None
        self._base3_address = None
        self._server_version = None
        self._uuid: uuid.UUID = uuid.uuid4()
        self._server_version_available = Event()
        self._heartbeat_bytes = None
        self._heart_beat_thread = None

    @property
    def num_queued_requests(self) -> int:
        return self._scheduler.queued_requests

    def _cancel_delayed_requests(
        self,
        tmcc_id: int,
        scope: CommandScope | None = None,
        requests: set[CommandDefEnum] | None = None,
    ) -> None:
        self._scheduler.cancel_delayed_requests(tmcc_id, scope, requests)

    def start_heart_beat(self, port: int = DEFAULT_SERVER_PORT):
        self._heartbeat_bytes = CommandReq(TMCC1SyncCommandEnum.KEEP_ALIVE).as_bytes
        self._heartbeat_bytes += int(self.client_port & 0xFFFF).to_bytes(2, byteorder="big")
        self._heartbeat_bytes += self.session_id.bytes
        self._heart_beat_thread = ClientHeartBeat(self, self._heartbeat_bytes)

    @property
    def server_version(self) -> tuple[int, int, int]:
        return self._server_version

    @property
    def base3_address(self) -> str:
        return self._base3_address

    @base3_address.setter
    def base3_address(self, value: str) -> None:
        pass

    @property
    def session_id(self) -> uuid.UUID:
        return self._uuid

    @property
    def client_port(self) -> int:
        return self._client_port

    def server_version_available(self) -> Event:
        return self._server_version_available

    def enqueue_command(
        self,
        command: bytes | CommandReq | PdiReq,
        delay: float = 0,
        was_delayed: bool = False,
        max_retries: int = 90,
    ) -> None:
        if delay > 0:
            self._scheduler.schedule(delay, command)
        else:
            if log.isEnabledFor(logging.DEBUG):
                if isinstance(command, bytes):
                    command_bytes = command
                    if command_bytes != self._heartbeat_bytes:
                        log.debug(f"Enqueue command 0x{command_bytes.hex()} (client, delayed: {was_delayed})")
                else:
                    log.debug(f"Enqueue command {command} (client, delayed: {was_delayed})")
            retries = 0
            if isinstance(command, CommandReq) or isinstance(command, PdiReq):
                if isinstance(command, CommandReq) and not was_delayed:
                    self._cancel_delayed_requests_on_enqueue(request=command, delay_handler=self._scheduler)
                command = command.as_bytes
            while True:
                # Sends command with exponential backoff retry up to 90 attempts
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                        s.settimeout(5.0)
                        s.connect((str(self._server), self._port))
                        s.settimeout(None)
                        s.sendall(command)
                        resp = s.recv(32)  # response contains Base 3 Addr as well as the server version
                        if self._server_version is None and len(resp) >= 3:
                            self._server_version = (resp[0], resp[1], resp[2])
                            self._server_version_available.set()
                        resp = resp[3:] if len(resp) > 3 else resp
                        if self._base3_address is None:
                            self._base3_address = resp.decode("utf-8", "ignore")
                        if self._ephemeral_port is None:
                            self._ephemeral_port = s.getsockname()
                    return
                except OSError as oe:
                    if retries < max_retries:
                        retries += 1
                        if retries % 5 == 0:
                            errno = oe.errno
                            e_msg = (
                                COMM_ERROR_CODES.get(errno, f"UNKNOWN ({errno})")
                                if errno is not None
                                else f"UNKNOWN ({oe})"
                            )
                            log.info(f"Looking for {PROGRAM_NAME} server at {self._server}... [{e_msg}]")
                        if not isinstance(oe, TimeoutError):
                            time.sleep(1)
                        continue
                    raise oe

    def update_state(self, state: ComponentState | CommandReq | PdiReq | bytes) -> None:
        """
        Allow a state update to be sent to server and all clients.
        Implemented to support automatic train control Blocks
        but could support other IPC state updates that are not of
        Lionel origin in the future.
        """
        from .enqueue_proxy_requests import SENDING_STATE_REQUEST

        # Normalizes state input and enqueues serialized update packets
        if state:
            if isinstance(state, ComponentState) or isinstance(state, CommandReq) or isinstance(state, PdiReq):
                state_bytes = state.as_bytes
            elif isinstance(state, bytes):
                state_bytes = state
            else:
                raise ValueError(f"Invalid state: {state}")
            if isinstance(state_bytes, bytes):
                state_bytes = [state_bytes]
            else:
                raise ValueError(f"Invalid state bytes format: {state}: {type(state_bytes)}")
            for packet in state_bytes:
                self.enqueue_command(SENDING_STATE_REQUEST + packet)

    def register(self, port: int = DEFAULT_SERVER_PORT) -> None:
        from ..comm.enqueue_proxy_requests import EnqueueProxyRequests

        self._client_port = port
        while True:
            from .. import get_version_tuple

            self.enqueue_command(
                EnqueueProxyRequests.register_request(
                    port,
                    self.session_id,
                    get_version_tuple(),
                )
            )
            return

    def disconnect(self, port: int | None = None) -> None:
        port = self._client_port if port is None else port
        try:
            from ..comm.enqueue_proxy_requests import EnqueueProxyRequests

            if self._heart_beat_thread:
                self._heart_beat_thread.shutdown()
            self.enqueue_command(
                EnqueueProxyRequests.disconnect_request(port, self.session_id),
                max_retries=0,
            )
        except OSError as exc:
            log.debug(f"Server unavailable during client disconnect: {exc}")

    def sync_state(self, port: int | None = None) -> None:
        """
        Called at client start-up to retrieve the current state from the server
        """
        port = self._client_port if port is None else port
        try:
            from ..comm.enqueue_proxy_requests import EnqueueProxyRequests

            # noinspection PyTypeChecker
            self.enqueue_command(EnqueueProxyRequests.sync_state_request(port, self.session_id))
        except ConnectionError as ce:
            raise ce

    def shutdown(self, immediate: bool = False) -> None:
        pass

    def join(self):
        pass


class DelayHandler(Thread):
    """
    Handle delayed (scheduled) requests. Implementation uses Python's lightweight
    sched module to keep a list of requests to issue in the future. We use
    threading.Event.wait() as the sleep function, as it is interruptable. This
    allows us to schedule requests in any order and still have them fire at the
    appropriate time.
    """

    def __init__(self, buffer: CommBuffer, purge_frequency: float = 5 * 60) -> None:
        super().__init__(daemon=True, name=f"{PROGRAM_NAME} Command Delay Handler")
        self._buffer = buffer
        self._cv = Condition()
        self._ev = Event()
        self._event_cache: dict[tuple[int, CommandScope], Set[TrackedEvent]] = {}
        self._scheduler = sched.scheduler(time.monotonic, self._ev.wait)
        self._have_scheduled_requests = False
        self._purge_frequency = purge_frequency
        self.start()

    @property
    def has_scheduled(self) -> bool:
        return bool(self._scheduler.queue)

    @property
    def queued_requests(self) -> int:
        return len(self._scheduler.queue)

    def run_x(self) -> None:
        while True:
            with self._cv:
                while self._scheduler.empty():
                    self._cv.wait()
            # run the scheduler outside the cv lock; otherwise,
            # we couldn't schedule more commands
            self._ev.clear()
            self._scheduler.run()

    def run(self) -> None:
        while True:
            with self._cv:
                while self._scheduler.empty():
                    self._cv.wait()

            while True:
                with self._cv:
                    if self._scheduler.empty():
                        break

                    next_deadline = self._scheduler.queue[0].time
                    now = time.monotonic()
                    timeout = max(0.0, next_deadline - now)

                # Wait until either:
                # - a new event is scheduled/canceled
                # - or the next event is due
                triggered = self._ev.wait(timeout)
                self._ev.clear()

                if triggered:
                    # queue changed; recompute next deadline
                    continue

                # deadline reached; run only due events
                self._scheduler.run(blocking=False)

    def schedule(self, delay: float, command: bytes | CommandReq | PdiReq) -> None:
        with self._cv:
            evt = TrackedEvent(
                self._scheduler,
                delay=delay,
                priority=1,
                lock=self._cv,
                action=self._buffer.enqueue_command,
                arguments=(command,),
                kwargs={"was_delayed": True},
            )
            # associate the event with the tmcc id and scope, so we can cancel it later if needed
            if isinstance(command, bytes):
                command = CommandReq.from_bytes(command)
            self._cache_event(command, evt)

            # start purge events jobs, if this is the first scheduled request
            if not self._have_scheduled_requests:
                self._have_scheduled_requests = True
                self._scheduler.enter(self._purge_frequency, 2, self.purge_inactive_events)

            # this interrupts the running scheduler
            self._ev.set()
            # and this notifies the main thread to restart, as there is a new
            # request in the sched queue
            self._cv.notify()

    def _cache_event(self, command: CommandReq | PdiReq, event: TrackedEvent):
        # method is called under the cv lock in schedule()
        tmcc_id = command.tmcc_id
        scope = command.scope
        ce = self._event_cache.get((tmcc_id, scope), None)
        if ce is None:
            ce = set()
            self._event_cache[(tmcc_id, scope)] = ce
        # remember the request; we sometimes filter based on command enum
        event.request = command
        ce.add(event)

    def cancel_delayed_requests(
        self, tmcc_id: int, scope: CommandScope | None = None, requests: set[CommandDefEnum] | None = None
    ) -> None:
        with self._cv:
            deleted = 0
            # Retrieves cached events based on scope and identifier
            if tmcc_id == 99 and scope is None:
                ce = set().union(*self._event_cache.values())
            elif tmcc_id == 99 and scope in {CommandScope.ENGINE, CommandScope.TRAIN}:
                ce = set()
                for k in [k for k, v in self._event_cache.items() if k[1] in {CommandScope.ENGINE, CommandScope.TRAIN}]:
                    ce |= self._event_cache[k]
            elif scope is not None:
                ce = self._event_cache.get((tmcc_id, scope), None)
            else:
                raise ValueError(f"Invalid scope: {scope!r}")
            if ce:
                to_delete = set()
                for event in ce:
                    if hasattr(event, "request") and isinstance(event.request, CommandReq):
                        from ..protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
                        from ..protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum

                        # don't cancel numeric requests or requests that are not in the given set'
                        if event.request.command in {
                            TMCC1EngineCommandEnum.NUMERIC,
                            TMCC1EngineCommandEnum.RESET,
                            TMCC2EngineCommandEnum.NUMERIC,
                            TMCC2EngineCommandEnum.RESET,
                        } or (requests and event.request.command not in requests):
                            continue
                    to_delete.add(event)
                    event.cancel()
                deleted += len(to_delete)
                ce.difference_update(to_delete)
                log.debug(f"Cancelled {deleted} delayed requests for TMCC {tmcc_id} scope {scope}")

    def purge_inactive_events(self, reschedule: bool = True):
        with self._cv:
            deleted = 0
            for ce in self._event_cache.values():
                to_delete = set()
                for event in ce:
                    if event.has_run() or event.was_canceled():
                        to_delete.add(event)
                deleted += len(to_delete)
                ce.difference_update(to_delete)
        log.debug(f"Purged {deleted} inactive events...")
        # reschedule, if delay is > 0
        if reschedule:
            self._scheduler.enter(self._purge_frequency, 2, self.purge_inactive_events)


class TrackedEvent:
    def __init__(self, scheduler, delay, priority, lock, action, arguments=(), kwargs=None):
        self.scheduler = scheduler
        self.delay = delay
        self.priority = priority
        self._lock = lock if lock else threading.Lock()
        self.action = action
        self.arguments = arguments
        self.kwargs = kwargs or {}
        self.request = None

        self._ran = False
        self._canceled = False

        # wrap action so we can track execution
        def wrapper() -> None:
            do_action = False
            with lock:
                if self.was_canceled():
                    log.debug(f"Event {self} was canceled before it ran.")
                elif self.has_run():
                    log.warning(f"Event {self} already ran, ignoring.")
                else:
                    self._ran = do_action = True
            if do_action:
                return action(*arguments, **self.kwargs)
            else:
                return None

        self._event = scheduler.enter(delay, priority, wrapper)

    def __repr__(self):
        status = "pending" if self.is_pending() else "ran" if self._ran else "canceled" if self._canceled else "unknown"
        return (
            f"<TrackedEvent status={status!r} "
            f"delay={self.delay:.3f} priority={self.priority} "
            f"action={self.action.__name__ if hasattr(self.action, '__name__') else self.action!r} "
            f"arguments={(self.arguments if self.arguments else 'None')!r} "
            f"at {hex(id(self))}>"
        )

    # ---- Status helpers ----
    def is_pending(self):
        return self._event in self.scheduler.queue

    def has_run(self):
        return self._ran

    def was_canceled(self):
        return self._canceled and not self._ran

    # ---- Control helpers ----
    def cancel(self):
        if not self._ran:
            try:
                self.scheduler.cancel(self._event)
                self._canceled = True
            except ValueError:
                pass  # already run or removed

    # ---- Properties ----
    @property
    def event(self) -> sched.Event:
        return self._event


class ClientHeartBeat(Thread):
    def __init__(self, tmcc_buffer: CommBufferProxy, heartbeat: bytes | None = None) -> None:
        from ..protocol.command_req import CommandReq

        super().__init__(daemon=True, name=f"{PROGRAM_NAME} Client Heart Beat")
        self._tmcc_buffer = tmcc_buffer
        self._client_port = tmcc_buffer.client_port
        if heartbeat:
            self._heartbeat_bytes = heartbeat
        else:
            self._heartbeat_bytes = CommandReq(TMCC1SyncCommandEnum.KEEP_ALIVE).as_bytes
            self._heartbeat_bytes += int(self._client_port & 0xFFFF).to_bytes(2, byteorder="big")
            self._heartbeat_bytes += tmcc_buffer.session_id.bytes
        self._ev = threading.Event()
        self._is_running = True
        self.start()

    def shutdown(self) -> None:
        self._is_running = False
        self._ev.set()

    def run(self) -> None:
        while self._is_running:
            self._ev.wait(DEFAULT_PULSE)
            if self._is_running:
                self._tmcc_buffer.enqueue_command(self._heartbeat_bytes)
