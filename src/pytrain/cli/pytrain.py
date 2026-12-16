#!/usr/bin/env python3

#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import argparse
import logging.config
import os
import random
import readline
import signal
import socket
import subprocess
import sys
from argparse import SUPPRESS, ArgumentError, ArgumentParser
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Lock, Thread, current_thread, get_native_id, main_thread
from time import sleep
from timeit import default_timer as timer
from typing import Any, Dict, List, Tuple, cast

from zeroconf import IPVersion, ServiceBrowser, ServiceInfo, ServiceStateChange, Zeroconf
from zeroconf import __version__ as zeroconf_version

from .cache import CacheCli
from .clear import ClearCli
from ..comm.comm_buffer import CommBuffer, CommBufferSingleton
from ..comm.command_observer import CommandObserver
from ..comm.command_listener import CommandDispatcher, CommandListener, Subscriber, Message
from ..comm.enqueue_proxy_requests import EnqueueProxyRequests
from ..db.cache_sync import CacheSyncManager, default_cache_sync_port
from ..db.client_state_listener import ClientStateListener
from ..db.component_state_store import ComponentStateStore
from ..db.engine_discovery_service import EngineDiscoveryService
from ..db.engine_state import EngineState
from ..db.prod_info import ProdInfo
from ..db.startup_state import StartupState
from ..db.sync_state import SyncState
from ..pdi.amc2_req import Amc2Req, Direction
from ..pdi.asc2_req import Asc2Req
from ..pdi.base_req import BaseReq
from ..pdi.constants import PDI_SOP, Asc2Action, D4Action, PdiCommand
from ..pdi.d4_req import D4Req
from ..pdi.pdi_listener import PdiListener
from ..pdi.pdi_req import AllReq, PdiReq, TmccReq
from ..pdi.pdi_state_store import PdiStateStore
from ..protocol.command_def import CommandDefEnum
from ..protocol.multibyte.pytrain_command_req import PyTrainCommandReq
from ..protocol.multibyte.multibyte_constants import PyTrainCommandEnum
from ..protocol.command_req import CommandReq
from ..protocol.constants import (
    BROADCAST_TOPIC,
    DEFAULT_BASE_PORT,
    DEFAULT_BAUDRATE,
    DEFAULT_PORT,
    DEFAULT_QUEUE_SIZE,
    DEFAULT_SERVER_PORT,
    DEFAULT_VALID_BAUDRATES,
    PROGRAM_NAME,
    SERVICE_NAME,
    SERVICE_TYPE,
    CommandScope,
    Mixins,
)
from ..protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum
from ..protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
from ..utils.update_policy import consume_startup_update_attempt, record_startup_update_attempt, self_update_disabled
from ..utils.argument_parser import PyTrainArgumentParser, StripPrefixesHelpFormatter
from ..utils.dual_logging import set_log_level
from ..utils.host_info import is_steam_deck
from ..utils.ip_tools import find_base_address, get_ip_address, wait_for_network
from ..utils.singleton import singleton
from .acc import AccCli
from .amc2 import Amc2Cli
from .asc2 import Asc2Cli
from .bpc2 import Bpc2Cli
from .csv_export import CsvCli
from .dialogs import DialogsCli
from .effects import EffectsCli
from .engine import EngineCli
from .halt import HaltCli
from .lighting import LightingCli
from .reindex import ReindexCli
from .validate import ValidateCli
from .route import RouteCli
from .sounds import SoundEffectsCli
from .switch import SwitchCli

DEFAULT_BUTTONS_FILE: str = "buttons.py"
DEFAULT_REPLAY_FILE: str = "replay.txt"
DEFAULT_HISTORY_FILE: str = f".{PROGRAM_NAME.lower()}.history"
# Dependency lists a source (git) install updates against. See
# PyTrain.requirements_file for which one is used.
REQUIREMENTS: str = "requirements.txt"
REQUIREMENTS_NO_GPIO: str = "requirements-nogpio.txt"

ADMIN_COMMAND_TO_ACTION_MAP: dict[str, CommandDefEnum] = {
    "quit": TMCC1SyncCommandEnum.QUIT,
    "reboot": TMCC1SyncCommandEnum.REBOOT,
    "restart": TMCC1SyncCommandEnum.RESTART,
    "resync": TMCC1SyncCommandEnum.RESYNC,
    "resync_repair": PyTrainCommandEnum.RESYNC,
    "shutdown": TMCC1SyncCommandEnum.SHUTDOWN,
    "update": TMCC1SyncCommandEnum.UPDATE,
    "upgrade": TMCC1SyncCommandEnum.UPGRADE,
}
ACTION_TO_ADMIN_COMMAND_MAP: Dict[CommandDefEnum, str] = {v: k for k, v in ADMIN_COMMAND_TO_ACTION_MAP.items()}


@singleton
class PyTrain:
    _current: "PyTrain | None" = None

    @classmethod
    def current(cls, raise_exception: bool = True) -> "PyTrain | None":
        if cls._current is None and raise_exception is True:
            pn = PROGRAM_NAME
            raise RuntimeError(f"{pn}.current() called before {pn} was created")
        return cls._current

    def __init__(
        self,
        cmd_line: List[str] | None = None,
        *,
        gui_admin_close: Callable[[], None] | None = None,
        gui_owns_admin_lifecycle: bool = False,
    ) -> None:
        from .. import get_version
        from ..utils.logging_manager import LoggingManager

        if not LoggingManager.initialize():
            raise RuntimeError("Failed to initialize PyTrain logging")

        if cmd_line:
            args = self.command_line_parser_ex().parse_args(cmd_line)
        else:
            args = self.command_line_parser_ex().parse_args()
        self._args = args
        self._buttons_file = args.buttons_file
        self._replay_file = args.replay_file
        self._baudrate = args.baudrate
        self._port = args.port
        self._force_sync = args.force_sync
        self._no_d4 = args.no_d4
        self._listener: CommandListener | ClientStateListener
        self._receiver = None
        # self._state_store = None
        self._debug = args.debug
        if self._debug:
            self._enable_debug()
        log.debug("%s args: %s", PROGRAM_NAME, args)
        self._echo = args.echo
        self._headless = args.headless
        self._ser2 = args.ser2
        self._no_wait = args.no_wait
        self._cache_sync_enabled = args.no_cache_sync is False
        self._cache_sync_port = args.cache_sync_port or default_cache_sync_port(args.server_port)
        self._server_cache_sync_capable: bool | None = None
        self._server_cache_sync_port = self._cache_sync_port
        self._cache_sync_manager = None
        self._cache_sync_started = False
        self._service_info = None
        self._api = False
        self._api_thread = None
        self._gui_admin_close = gui_admin_close
        self._gui_owns_admin_lifecycle = gui_owns_admin_lifecycle
        self._zeroconf = None
        self._pytrain_servers: List[ServiceInfo] = []
        self._server_discovered = Event()
        self._command_processor_available = Event()
        self._server, self._port = CommBuffer.parse_server(args.server, args.port, args.server_port)
        self._client = args.client
        self._received_admin_cmds = set()
        self._admin_state_lock = Lock()
        self._exit_requested = False
        self._shutdown_started = False
        self._api_exit_notified = False
        self._lifecycle_phase = "running"
        self._buttons_loader: ButtonsFileLoader | None = None
        self._startup_gui: Callable[[], int] | None = None
        self._client_ip = None
        self._server_ips = None
        self._admin_action: CommandDefEnum | None = None
        self._base_addr = self._base_port = None
        self._dispatcher = None
        self._started_at = timer()
        self._exit_status = None
        self._flatpak_local_restart = False
        self._version = get_version()
        self._shutdown_lock = Lock()

        #
        # PyTrain servers need to communicate with either a Base 3 or an LCS Ser 2 (or both).
        # Unless we are running as a client, make sure one of those 2 devices is specified
        # noinspection unreachable-code
        if args.base is not None:
            if isinstance(args.base, list) and len(args.base):
                base = args.base[0]
            else:
                log.info("Looking for Lionel Base on local network...")
                base = find_base_address()
                if base is None:
                    raise AttributeError(f"{PROGRAM_NAME} could not find a Lionel Base on the local network")
            base_pieces = base.split(":")
            self._base_addr = args.base = base_pieces[0]
            self._base_port = base_pieces[1] if len(base_pieces) > 1 else DEFAULT_BASE_PORT
            self._client = False  # disable client mode
        elif self._server is None and args.client is True and args.ser2 is False:
            # use avahi/zeroconf to locate a PyTrain server on the local network,
            # raise exception and exit if none found
            info = self.get_service_info()
            if info is None:
                raise RuntimeError(f"No {PROGRAM_NAME} server(s) found on the local network, exiting")
            self._server, self._port = info
            self._server_ips = {self._server}
        elif self._server is not None:
            self._server_ips = {self._server}
        else:
            if args.ser2 is False:
                raise AttributeError(f"{PROGRAM_NAME} requires either an LCS SER2 and/or Base 2/3 connection")
            else:
                self._client = False
            self._base_addr = self._base_port = None

        # Based on the arguments, we are either connecting to an LCS Ser 2 or a named PyTrain server
        self._tmcc_buffer = CommBuffer.build(
            baudrate=self._baudrate, port=self._port, server=self._server, ser2=self._ser2 is True
        )

        # Resolve the effective role before enabling startup database repairs.
        self._repair = args.repair and self.is_server
        if args.repair and self.is_client:
            log.warning("-repair is only supported on servers; ignoring it on this client")

        listeners = []
        self._pdi_buffer = None
        if isinstance(self.tmcc_buffer, CommBufferSingleton):
            # Remember the Base 3 address on the comm buffer; it is an object that both
            # clients and servers both have
            self._tmcc_buffer.base3_address = self._base_addr
            self._tmcc_listener = CommandListener.build(
                baudrate=self._baudrate,
                port=str(self._port),
                ser2_receiver=self._ser2,
                base3_receiver=self._base_addr is not None,
                server_port=self._args.server_port,
            )
            listeners.append(self._tmcc_listener)

            # listen for client connections; build *after* CommandListener.build
            log.info(f"Listening for client requests on port {self._args.server_port}...")
            self._receiver = EnqueueProxyRequests(self.tmcc_buffer, self._args.server_port)

            if self._base_addr is not None and self._base_port is not None:
                log.info(f"Listening for Lionel Base broadcasts on {self._base_addr}:{self._base_port}...")
                self._pdi_buffer = PdiListener.build(self._base_addr, int(self._base_port))
                listeners.append(self._pdi_buffer)
                self._tmcc_buffer.is_use_base3 = True

            if self._ser2 is True:
                log.info("Listening for Lionel LCS Ser2 broadcasts...")

            if self._pdi_buffer or self._ser2 is False:
                log.info(f"Sending commands directly to Lionel Base at {self._base_addr}:{self._base_port}...")
            else:
                log.info(f"Sending commands directly to Lionel LCS Ser2 on {self._port} {self._baudrate} baud...")
        else:
            log.info(f"Sending commands to {PROGRAM_NAME} server at {self._server}:{self._port}...")
            self._tmcc_listener = ClientStateListener.build()
            listeners.append(self._tmcc_listener)
            log.info(f"Listening for state updates on port {self._tmcc_listener.port}...")
            self._client_ip: str = self._tmcc_buffer.server_ip()

        # register listeners
        self._is_ser2 = args.ser2 is True
        self._is_base = self._base_addr is not None
        self._state_store: ComponentStateStore = ComponentStateStore(
            listeners=tuple(listeners),
            is_base=self._is_base,
            is_ser2=self._is_ser2,
        )
        assert self._state_store is not None
        if self._args.echo:
            self._enable_echo()

        log.info("Registering listeners...")
        self._state_store.listen_for(CommandScope.BASE)
        self._state_store.listen_for(CommandScope.ENGINE)
        self._state_store.listen_for(CommandScope.TRAIN)
        self._state_store.listen_for(CommandScope.SWITCH)
        self._state_store.listen_for(CommandScope.ROUTE)
        self._state_store.listen_for(CommandScope.ACC)
        self._state_store.listen_for(CommandScope.IRDA)
        self._state_store.listen_for(CommandScope.SYNC)
        self._state_store.listen_for(CommandScope.BLOCK)

        # Subscribe this instance of PyTrain to sync updates so we can receive
        # Update and Reboot command directives from clients
        self._tmcc_listener.subscribe(cast(Subscriber, cast(object, self)), CommandScope.SYNC)

        # Command dispatcher should be built by now, the "get" call will
        # throw an exception if it is not
        self._dispatcher = CommandDispatcher.get()

        # load roster, only if server
        self._pdi_state_store = PdiStateStore()
        if self._pdi_buffer is not None:
            self._get_system_state(is_startup=True)
            self._engine_discovery = EngineDiscoveryService(self._on_engine_discovery)
            self._engine_discovery.start()

        # a bit of a hack, but remember on the class this instance of PyTrain is the current one
        PyTrain._current = self

        # Start the command line processor; run as a thread if we're serving the REST api
        self._initialized = True
        self._command_processor_ev = Event()
        if args.api is True:
            self._api = True
            self._command_queue = Queue(DEFAULT_QUEUE_SIZE)
            self._api_thread: Thread | None = Thread(target=self.run, daemon=True)
            self._api_thread.start()
        else:
            self._command_queue = None
            self.run()

    def _load_client_state(self):
        server = f" at: {self._server}" if self._server_ips else ""
        if not self._no_wait:  # wait for roster download
            cycle = 0
            cursor = {0: "|", 1: "/", 2: "-", 3: "\\"}
            if not self._headless:
                print(
                    f"Loading layout state from {PROGRAM_NAME} server{server}... {cursor[cycle]}",
                    end="\r",
                    flush=True,
                )
            sync_state = self._state_store.get_state(CommandScope.SYNC, 99)
            if isinstance(sync_state, SyncState):
                while not sync_state.is_synchronized():
                    cycle += 1
                    if not self._headless:
                        print(
                            f"Loading layout state from {PROGRAM_NAME} server{server}... {cursor[cycle % 4]}",
                            end="\r",
                            flush=True,
                        )
                    sleep(0.10)
                print(f"Loading layout state from {PROGRAM_NAME} server{server}......Done", flush=True)
            else:
                print("", flush=True)
        else:
            log.info(f"Loading layout state {PROGRAM_NAME} from server{server}...")

    def set_gui_update_handler(self, update: Callable[[], object]) -> None:
        """Let a GUI package own native updates after normal runtime teardown."""
        if not callable(update):
            raise TypeError("The GUI update handler must be callable")
        self._gui_update_handler = update

    def set_gui_restart_command(self, command: List[str]) -> None:
        """Preserve the GUI host's interpreter/module/script launch form on restart."""
        if not command or not command[0] or any(not isinstance(arg, str) for arg in command):
            raise ValueError("A GUI restart command needs an executable and string arguments")
        self._gui_restart_command = list(command)

    def register_startup_gui(self, run: Callable[[], int], close: Callable[[], None]) -> None:
        """Register one main-thread GUI from a startup script without importing a UI package.

        API hosts own their main thread and must launch their presentation explicitly.
        The normal buttons loader only registers callbacks; run() invokes the GUI after
        the complete script has loaded, using the already initialized runtime.
        """
        if not callable(run) or not callable(close):
            raise TypeError("GUI run and close callbacks must be callable")
        if self._api:
            raise RuntimeError("A buttons-file GUI requires normal PyTrain startup, not API mode")
        if getattr(self, "_startup_gui", None) is not None or self._gui_admin_close is not None:
            raise RuntimeError("A GUI is already registered for this PyTrain runtime")
        self._startup_gui = run
        self._gui_admin_close = close
        self._gui_owns_admin_lifecycle = True

    def run(self) -> None:
        startup_gui_ran = False
        processed_replay = False
        try:
            self._start_cache_sync()

            # register server so clients can connect without IP addr
            if self.is_server:
                self._zeroconf = Zeroconf()
                self._service_info = self.register_service(
                    self._ser2 is True,
                    self._base_addr is not None,
                    self._args.server_port,
                    self._cache_sync_enabled
                    and self._cache_sync_manager is not None
                    and self._cache_sync_manager.available,
                    self._cache_sync_port,
                )

            if self._headless:
                log.info("Not accepting keyboard input; background mode")
            # signal that we can now accept commands and process admin requests
            self._command_processor_available.set()

            # Load client state. Must be done before button file is processed
            if self.is_client:
                assert isinstance(self._tmcc_listener, ClientStateListener)
                attempted_update = consume_startup_update_attempt()
                needs_update = self._tmcc_listener.update_client_if_needed() and not self_update_disabled()
                if needs_update and not attempted_update and record_startup_update_attempt():
                    self(CommandReq(TMCC1SyncCommandEnum.UPDATE))
                    if getattr(self, "_gui_owns_admin_lifecycle", False) and self.admin_exit_requested:
                        return
                    if getattr(self, "_gui_admin_close", None) is not None and self._shutdown_started:
                        return
                else:
                    if needs_update:
                        log.warning(
                            "Startup update did not obtain a newer usable client; continuing with installed "
                            "PyTrain %s (server %s). No further automatic update will be attempted "
                            "during this startup.",
                            self._version,
                            self._tmcc_buffer.server_version,
                        )
                        # The listener deferred these while an update was pending.
                        # Resume them before waiting for the initial roster.
                        self._tmcc_buffer.sync_state()
                        self._tmcc_buffer.start_heart_beat()
                    self._load_client_state()

            # process startup script; need state loaded before doing this
            if self._buttons_file:
                self._buttons_loader = ButtonsFileLoader(self._buttons_file, self)
                assert self._buttons_loader is not None
                self._buttons_loader.join()

            startup_gui = getattr(self, "_startup_gui", None)
            if callable(startup_gui):
                if current_thread() is not main_thread():
                    raise RuntimeError("The startup GUI must run on the Python main thread")
                startup_gui_ran = True
                try:
                    if not self.admin_exit_requested:
                        startup_gui()
                finally:
                    try:
                        self.shutdown()
                    except Exception as exc:
                        log.warning("Error stopping GUI runtime, continuing shutdown: %s", exc)
                return

            # print opening line
            log.info(f"{PROGRAM_NAME} {'Server' if self.is_server else 'Client'} {self._version}")

            if self._headless is False:
                # provide limited command line recall and editing
                readline.set_auto_history(True)
            while True:
                try:
                    if processed_replay is False and self._replay_file:
                        processed_replay = True
                        if os.path.isfile(self._replay_file):
                            log.info(f"Replaying commands from {self._replay_file}...")
                            with open(self._replay_file, "r") as f:
                                for line in f:
                                    try:
                                        self._handle_command(line)
                                    except SystemExit:
                                        pass
                                    except ArgumentError:
                                        pass
                        else:
                            log.warning(f'Replay file "{self._replay_file}" not found, continuing...')
                    elif self._api:
                        cmd = None
                        try:
                            if self._command_queue is not None:
                                cmd = self._command_queue.get(block=True)
                                self._handle_command(cmd)
                            else:
                                raise RuntimeError("Command queue not created")
                        except Empty:
                            pass
                        finally:
                            if cmd and self._command_queue:
                                self._command_queue.task_done()
                    elif self._headless:
                        signal.pause()  # essentially puts the job into the background
                    else:
                        ui: str = input(">> ")
                        self._handle_command(ui)
                except SystemExit:
                    pass
                except ArgumentError:
                    pass
        except KeyboardInterrupt:
            self.shutdown()
        finally:
            with self._admin_state_lock:
                self._shutdown_started = True
                self._lifecycle_phase = "final-cleanup"
            if self._headless is False and self._api is False:
                readline.write_history_file(DEFAULT_HISTORY_FILE)
            # Teardown is best effort; retained ownership allows retry, not an exit veto.
            try:
                self.shutdown_service()
            except Exception as e:
                log.warning(f"Error closing zeroconf, continuing shutdown: {e}")
            try:
                self.shutdown_cache()
            except Exception as e:
                log.warning(f"Error closing cache sync manager, continuing shutdown: {e}")
            if self._cache_sync_manager is not None:
                log.warning("Cache sync cleanup is incomplete")

            # print closing line
            log.info(f"{PROGRAM_NAME} exiting...")
            if startup_gui_ran and self.admin_exit_requested:
                self.perform_gui_admin_action()

        if not getattr(self, "_gui_owns_admin_lifecycle", False):
            self.perform_deferred_admin_action()

    @property
    def admin_exit_requested(self) -> bool:
        with self._admin_state_lock:
            return self._exit_requested

    def perform_gui_admin_action(self) -> None:
        """Run the recorded action on the standalone GUI thread after teardown."""
        self._api = False
        self.perform_deferred_admin_action()

    def perform_deferred_admin_action(self) -> None:
        """Execute the action recorded during shutdown (also used by GUI hosts)."""
        api_status: PyTrainExitStatus | None = None
        if self._admin_action in ACTION_TO_ADMIN_COMMAND_MAP:
            aa = cast(TMCC1SyncCommandEnum, self._admin_action)
            if aa != TMCC1SyncCommandEnum.RESYNC:
                with self._admin_state_lock:
                    self._lifecycle_phase = "deferred-action"
                self._log_admin_exit("Entering deferred action", aa, source="run")
                try:
                    if aa == TMCC1SyncCommandEnum.UPGRADE:
                        self.upgrade()
                    elif aa == TMCC1SyncCommandEnum.UPDATE:
                        gui_update = getattr(self, "_gui_update_handler", None)
                        if getattr(self, "_gui_owns_admin_lifecycle", False) and gui_update is not None:
                            gui_update()
                            # GUI clients need the same server restart grace period as headless clients.
                            self.relaunch(PyTrainExitStatus.UPDATE)
                        else:
                            self.update()
                    elif aa == TMCC1SyncCommandEnum.RESTART:
                        if self._flatpak_local_restart:
                            # run() has completed normal teardown; ask the host
                            # Steam launcher to start a new Flatpak instance.
                            raise SystemExit(42)
                        self.restart()
                    elif aa == TMCC1SyncCommandEnum.REBOOT:
                        self.reboot()
                    elif aa == TMCC1SyncCommandEnum.SHUTDOWN:
                        self.reboot(reboot=False)
                    elif aa == TMCC1SyncCommandEnum.QUIT:
                        api_status = PyTrainExitStatus.QUIT
                except PyTrainExitException as exc:
                    if not self.is_api:
                        raise
                    api_status = exc.reason

        if self.is_api and api_status is not None:
            self._notify_api_exit(api_status)

    def queue_command(self, cmd: str) -> None:
        if cmd:
            if self._api and self._command_queue:
                self._command_queue.put(cmd)
            else:
                self._handle_command(cmd)

    @property
    def exit_status(self) -> PyTrainExitStatus:
        return self._exit_status

    @property
    def tid(self) -> int:
        return get_native_id()

    @property
    def store(self) -> ComponentStateStore | None:
        return self._state_store

    @property
    def pdi_listener(self) -> PdiListener | ClientStateListener | CommandListener | None:
        if self.is_server and self._pdi_buffer is not None:
            return self._pdi_buffer
        else:
            return self._tmcc_listener

    @property
    def pdi_dispatcher(self) -> PdiListener | CommBuffer:
        if self.is_server and self._pdi_buffer is not None:
            return self._pdi_buffer
        else:
            return self._tmcc_buffer

    @property
    def command_dispatcher(self) -> CommandDispatcher | None:
        return self._dispatcher

    @property
    def tmcc_buffer(self) -> CommBuffer:
        return self._tmcc_buffer

    @property
    def base3_ip_addr(self) -> str | None:
        if self.is_server:
            return self._base_addr
        elif self.is_client:
            return self._tmcc_buffer.base3_address if self._tmcc_buffer else None
        return None

    def command_line_parser_ex(self) -> ArgumentParser:
        from .. import is_package

        parser = PyTrainArgumentParser(add_help=False)
        parser.add_argument(
            "-version",
            action="version",
            version=self.version,
            help="Show version and exit",
        )

        ptp = cast(PyTrainArgumentParser, self.command_line_parser())
        ptp.remove_args(["-version"])
        prog = "pytrain" if is_package() else "pytrain.py"
        return PyTrainArgumentParser(
            prog=prog,
            add_help=False,
            description="Send TMCC and Legacy-formatted commands to a Lionel Base 3 and/or LCS Ser2",
            parents=[
                parser,
                ptp,
            ],
        )

    @classmethod
    def command_line_parser(cls) -> ArgumentParser:
        from .. import get_version, is_package

        prog = "pytrain" if is_package() else "pytrain.py"
        parser = PyTrainArgumentParser(
            prog=prog,
            description="Send TMCC and Legacy-formatted commands to a Lionel Base 3 and/or LCS Ser2",
        )
        mode_group = parser.add_mutually_exclusive_group()
        mode_group.add_argument(
            "-base",
            nargs="*",
            type=str,
            help="Connect to Lionel Base 2/3 or LCS Wi-Fi at IP address (Server mode)",
        )
        mode_group.add_argument(
            "-client",
            action="store_true",
            help=f"Connect to an available {PROGRAM_NAME} server (Client mode)",
        )
        mode_group.add_argument(
            "-server",
            action="store",
            help=f"Connect to {PROGRAM_NAME} server at IP address (Client mode)",
        )
        parser.set_defaults(client=True)
        server_opts = parser.add_argument_group("Client/Server options")
        server_opts.add_argument(
            "-server_port",
            type=int,
            default=DEFAULT_SERVER_PORT,
            help=f"Server port that remote clients connect to (default: {DEFAULT_SERVER_PORT})",
        )
        server_opts.add_argument(
            "-cache_sync_port",
            type=int,
            default=None,
            help=f"{PROGRAM_NAME} cache sync port (default: server_port + 100)",
        )
        ser2_opts = parser.add_argument_group("LCS Ser2 options")
        ser2_opts.add_argument(
            "-baudrate",
            action="store",
            type=int,
            choices=DEFAULT_VALID_BAUDRATES,
            default=DEFAULT_BAUDRATE,
            help=f"Baud Rate ({DEFAULT_BAUDRATE})",
        )
        ser2_opts.add_argument(
            "-port",
            action="store",
            default=DEFAULT_PORT,
            help=f"Serial port for LCS Ser2 connection ({DEFAULT_PORT})",
        )
        ser2_opts.add_argument("-ser2", action="store_true", help="Send or receive TMCC commands from an LCS Ser2")
        misc_opts = parser.add_argument_group("Miscellaneous options")
        misc_opts.add_argument("-api", action="store_true", help=SUPPRESS)
        misc_opts.add_argument(
            "-buttons_file",
            type=str,
            nargs="?",
            const=DEFAULT_BUTTONS_FILE,
            help=f"Load button definitions at start up (default: {DEFAULT_BUTTONS_FILE})",
        )
        misc_opts.add_argument("-debug", action="store_true", help="Enable debug logging")
        misc_opts.add_argument("-echo", action="store_true", help="Echo received TMCC/PDI commands to console")
        misc_opts.add_argument(
            "-headless", action="store_true", help="Do not prompt for user input (run in background),"
        )
        misc_opts.add_argument("-force_sync", action="store_true", help=argparse.SUPPRESS)
        misc_opts.add_argument("-no_cache_sync", action="store_true", help="Disable cache file synchronization")
        misc_opts.add_argument(
            "-repair", action="store_true", help="Repair unset train assignments at startup (server only)"
        )
        misc_opts.add_argument("-no_d4", action="store_true", help="Do not load 4-digit engines and trains")
        misc_opts.add_argument("-no_wait", action="store_true", help="Do not wait for roster download")
        misc_opts.add_argument(
            "-replay_file",
            type=str,
            nargs="?",
            const=DEFAULT_REPLAY_FILE,
            help=f"Replay {PROGRAM_NAME} commands at start up (default: {DEFAULT_REPLAY_FILE})",
        )
        misc_opts.add_argument(
            "-version",
            action="version",
            version=f"{cls.__qualname__} {get_version()}",
            help="Show version and exit",
        )
        return parser

    @property
    def version(self) -> str:
        """
        Return version string. If running, also show client/server status,
        server version, and server IP
        """
        from .. import get_version

        try:
            ver = f"{PROGRAM_NAME} {'Client' if self.is_client else 'Server'} {self._version}"
            if self.is_client is True and self._server:
                s_ver = self._tmcc_buffer.server_version
                ver += f"; Server v{'.'.join([str(x) for x in s_ver])} @{self._server}"
            if self._tmcc_buffer.base3_address:
                ver += f"; Base 3 @{self._tmcc_buffer.base3_address}"
            return ver
        except AttributeError:
            pass

        ver = f"{self.__class__.__qualname__} {get_version()}"
        return ver

    def __call__(self, message: Message) -> None:
        """
        Callback specified in the Subscriber protocol used to send events to listeners
        """
        try:
            if self._echo:
                log.info(f"{datetime.now().strftime('%H:%M:%S.%f')[:-3]} {message}")
        except Exception as e:
            log.exception(f"Failed to echo command to console: {e}")

        # Make sure main loop (run) has been entered; we have to be in that loop
        # to process admin commands from clients. This is mainly to support
        # upgrading clients that are behind the server version.
        if self.is_client:
            self._command_processor_available.wait()

        if message.command in ACTION_TO_ADMIN_COMMAND_MAP:
            if isinstance(message, PyTrainCommandReq):
                self._handle_pytrain_command(message)
                return
            if isinstance(message.command, PyTrainCommandEnum):
                log.warning("Synthetic administrative commands require the variable-command envelope")
                return
            if message.command == TMCC1SyncCommandEnum.RESYNC:
                if self.is_server:
                    self._get_system_state()
                return
            if message.command in (TMCC1SyncCommandEnum.UPDATE, TMCC1SyncCommandEnum.RESTART):
                from ..utils.flatpak_updates import (
                    check_flatpak_update,
                    installed_flatpak_tag,
                    request_flatpak_update,
                )

                installed_tag = installed_flatpak_tag()
                if installed_tag is not None:
                    if message.command == TMCC1SyncCommandEnum.UPDATE:
                        # Only the host launcher can replace a Flatpak. Check the
                        # published release before asking it to restart.
                        try:
                            update = check_flatpak_update(installed_tag)
                        except Exception as exc:
                            log.warning("Cannot check for a PyCab Flatpak update; restarting unchanged: %s", exc)
                        else:
                            if update.available:
                                log.info(
                                    "PyCab Flatpak update available: %s -> %s", installed_tag, update.available_tag
                                )
                                try:
                                    request_flatpak_update()
                                except OSError as exc:
                                    log.error("Unable to request PyCab Flatpak update; restarting unchanged: %s", exc)
                            else:
                                log.info("PyCab Flatpak %s is current; restarting", installed_tag)
                    else:
                        log.info("Restarting PyCab Flatpak after propagated RESTART")
                    self.request_local_restart()
                    return
            if message.command == TMCC1SyncCommandEnum.UPDATE and self_update_disabled():
                # Other distributor-managed installations must never run pip/git.
                log.info("Ignoring propagated UPDATE in distributor-managed installation")
                return
            self._request_admin_exit(message.command, source="callback")

    def _request_admin_exit(self, command: CommandDefEnum, *, source: str, local_flatpak_restart: bool = False) -> None:
        """Claim an admin exit once, then use the existing API/SIGINT shutdown path."""
        if not self._claim_admin_exit(command, source=source):
            return
        if local_flatpak_restart and command == TMCC1SyncCommandEnum.RESTART:
            with self._admin_state_lock:
                self._flatpak_local_restart = True
        if self.is_client and command == TMCC1SyncCommandEnum.QUIT:
            log.info("Client exiting...")
        gui_close = getattr(self, "_gui_admin_close", None)
        if gui_close is not None:
            # Qt owns teardown on its event-loop thread. The legacy GUI
            # callback still expects the runtime to have stopped.
            if not getattr(self, "_gui_owns_admin_lifecycle", False):
                self.shutdown()
            gui_close()
            return
        if self._api_thread:
            self.shutdown()
        if self.is_api:
            if self._cache_sync_manager is not None:
                log.warning("Cache sync cleanup is incomplete")
            status = PyTrainExitStatus.by_name(command.name, raise_exception=False)
            if status is not None:
                self._notify_api_exit(status)
                return
        self._log_admin_exit("Sending internal SIGINT", command, source=source)
        os.kill(os.getpid(), signal.SIGINT)

    def _notify_api_exit(self, status: PyTrainExitStatus) -> None:
        """Publish exit status once and notify the API host process.

        Accepting an exit request is separate from host notification. Notification follows
        attempted teardown and any applicable deferred action, even when cache ownership
        remains for an explicit retry. Only one notification is delivered per PyTrain lifecycle.
        """
        with self._admin_state_lock:
            if self._api_exit_notified:
                self._log_admin_exit("Suppressed API exit notification", self._admin_action, source="api")
                return
            self._api_exit_notified = True
            self._exit_status = status
        self._log_admin_exit(
            f"Sending API exit notification status={status.name}",
            self._admin_action,
            source="api",
        )
        os.kill(os.getpid(), signal.SIGINT)

    # noinspection unresolved-references
    def _log_admin_exit(self, event: str, command: CommandDefEnum | None, *, source: str) -> None:
        if log.isEnabledFor(logging.DEBUG):
            log.debug(
                "%s action=%s source=%s selected=%s phase=%s pid=%s pytrain=%#x thread=%s",
                event,
                command.name if command else None,
                source,
                self._admin_action.name if self._admin_action else None,
                self._lifecycle_phase,
                os.getpid(),
                id(self),
                current_thread().name,
            )

    def broadcast_update_to_other_nodes(self) -> None:
        """Propagate UPDATE without claiming a local exit or running pip/git."""
        cmd = CommandReq(TMCC1SyncCommandEnum.UPDATE)
        if self.is_server:
            if self._dispatcher is None:
                raise RuntimeError("No dispatcher available to broadcast UPDATE")
            self._dispatcher.signal_clients(cmd)
        else:
            self._tmcc_buffer.enqueue_command(cmd.as_bytes)

    def request_gui_server_quit(self) -> None:
        """Broadcast GUI server QUIT (compatibility entry point)."""
        self.request_gui_server_action(TMCC1SyncCommandEnum.QUIT)

    def request_gui_server_action(self, command: TMCC1SyncCommandEnum, *, broadcast: bool = True) -> None:
        """Record a GUI-hosted server action; the Tk owner closes the window afterward."""
        if not self.is_server:
            raise RuntimeError("GUI server admin action requires server mode")
        if not self._claim_admin_exit(command, source="local"):
            return
        try:
            if broadcast:
                assert self._dispatcher is not None
                self._dispatcher.signal_clients(CommandReq(command))
        except BaseException:
            with self._admin_state_lock:
                if not self._shutdown_started:
                    previous_action, previously_received = self._admin_exit_previous
                    self._exit_requested = False
                    self._admin_action = previous_action
                    if not previously_received:
                        self._received_admin_cmds.discard(command)
            raise

    def request_local_quit(self) -> None:
        """Exit this runtime through normal teardown without notifying other nodes."""
        self._request_admin_exit(TMCC1SyncCommandEnum.QUIT, source="local")

    def request_local_restart(self) -> None:
        """Request a local restart through the normal shutdown lifecycle.

        This intentionally bypasses command dispatch: the connected server and
        other clients must not receive a RESTART command.
        """
        from ..utils.flatpak_updates import installed_flatpak_tag

        if installed_flatpak_tag() is None:
            raise RuntimeError("Local Flatpak restart requires a PyCab Flatpak installation")
        self._request_admin_exit(TMCC1SyncCommandEnum.RESTART, source="flatpak-local", local_flatpak_restart=True)

    def _claim_admin_exit(self, command: CommandDefEnum, *, source: str) -> bool:
        with self._admin_state_lock:
            if self._exit_requested or self._shutdown_started:
                self._log_admin_exit("Suppressed admin exit", command, source=source)
                return False
            if source == "local":
                self._admin_exit_previous = (self._admin_action, command in self._received_admin_cmds)
            self._exit_requested = True
            self._admin_action = command
            self._received_admin_cmds.add(command)
            self._log_admin_exit("Accepted admin exit", command, source=source)
            return True

    def __repr__(self) -> str:
        sc = "Server" if self.is_server else "Client"
        return f"<{PROGRAM_NAME} {sc} {timedelta(seconds=timer() - self._started_at)}>"

    @property
    def is_server(self) -> bool:
        return isinstance(self._tmcc_buffer, CommBufferSingleton)

    @property
    def is_client(self) -> bool:
        return not self.is_server

    @property
    def server_version(self) -> tuple[int, int, int] | None:
        """Return the version announced by the connected server."""
        return self._tmcc_buffer.server_version if self.is_client else None

    @property
    def is_api(self) -> bool:
        return self._api

    @property
    def is_api_active(self) -> bool:
        return self._api is True and self._command_queue is not None and self._api_thread is not None

    def is_synchronized(self) -> bool:
        state = self._state_store.get_state(CommandScope.SYNC, 99, False)
        return state.is_synchronized() if state else False

    @staticmethod
    def _on_engine_discovery(tmcc_id: int) -> None:
        """Record an unknown engine trigger until Base 3 retrieval is implemented."""
        log.info("Engine %s requires Base 3 discovery", tmcc_id)

    def shutdown(self):
        """Attempt every subsystem's teardown despite ordinary failures; let cancellation propagate."""
        with self._admin_state_lock:
            self._shutdown_started = True
            self._lifecycle_phase = "shutdown"
        self._log_admin_exit("Full teardown entered", self._admin_action, source="shutdown")
        try:
            discovery = getattr(self, "_engine_discovery", None)
            if discovery is not None:
                discovery.stop()
                self._engine_discovery = None
            CommandObserver.stop()
        except Exception as e:
            log.warning(f"Error closing engine discovery, continuing shutdown: {e}")
        try:
            self.shutdown_service()
        except Exception as e:
            log.warning(f"Error closing zeroconf, continuing shutdown: {e}")
        try:
            self.shutdown_cache()
        except Exception as e:
            log.warning(f"Error closing cache sync manager, continuing shutdown: {e}")
        try:
            if self._api is True and self._command_queue is not None:
                with self._command_queue.mutex:
                    self._command_queue.queue.clear()
                    self._command_queue.all_tasks_done.notify_all()
                    self._command_queue.unfinished_tasks = 0
                    self._command_queue = None
        except Exception as e:
            log.warning(f"Error disconnecting API, continuing shutdown: {e}")
        try:
            if self.is_client and self._tmcc_listener.port:
                self._tmcc_buffer.disconnect(int(self._tmcc_listener.port))
        except Exception as e:
            log.warning(f"Error disconnecting client, continuing shutdown: {e}")
        try:
            CommBuffer.stop()
        except Exception as e:
            log.warning(f"Error closing command buffer, continuing shutdown: {e}")
        try:
            CommandListener.stop()
        except Exception as e:
            log.warning(f"Error closing TMCC listener, continuing shutdown: {e}")
        try:
            PdiListener.stop()
        except Exception as e:
            log.warning(f"Error closing PDI listener, continuing shutdown: {e}")
        try:
            ComponentStateStore.reset()
        except Exception as e:
            log.warning(f"Error closing state store, continuing shutdown: {e}")
        try:
            gpio_module = sys.modules.get(f"{__package__.rsplit('.', 1)[0]}.gpio.gpio_handler")
            if gpio_module is not None:
                gpio_module.GpioHandler.reset_all()
        except Exception as e:
            log.warning(f"Error closing GPIO, continuing shutdown: {e}")
        if self._cache_sync_manager is None:
            self._log_admin_exit("Full teardown completed", self._admin_action, source="shutdown")

    # noinspection PyUnreachableCode
    def do_admin_cmd(self, command: CommandDefEnum, args: List[str] | None = None):
        if isinstance(command, PyTrainCommandEnum):
            if args not in (None, [], ["server"]):
                raise ValueError("Synthetic administrative commands can only target the server")
            request = PyTrainCommandReq.create(command)
            remote = args == ["server"] or not request.can_execute(is_server=self.is_server)
            if remote and self.is_client:
                self._tmcc_buffer.update_state(request)
                log.info("Requested server administrative command: %s", ACTION_TO_ADMIN_COMMAND_MAP[command])
            else:
                self._handle_pytrain_command(request)
            return
        cmd = CommandReq(command)
        # special case to see if we want to operate on a different client node
        if self._server_ips and args and args[0] not in self._server_ips and args[0] != "me":
            # point to point; command will execute on the specified node
            arg_parts = args[0].split(":")
            addr = arg_parts[0] if len(arg_parts) > 0 else None
            port = int(arg_parts[1]) if len(arg_parts) > 1 else self._port
            log.info(f"Sending {command.name} request to {addr}:{port}...")
            if self._dispatcher:
                self._dispatcher.signal_clients(cmd, client=addr, port=int(port))
            return

        # if we're a client, send command to all instances on the client host
        if args and args[0] == "me" and self.is_client:
            # If the client is on the server node, send command to the server
            assert self._client_ip is not None
            assert self._server_ips is not None
            if self._client_ip in self._server_ips:
                with self._admin_state_lock:
                    if not self._exit_requested and not self._shutdown_started:
                        self._admin_action = command
                log.info(f"Sending {command.name} to {PROGRAM_NAME} server...")
                self._tmcc_buffer.enqueue_command(cmd.as_bytes)
            else:
                log.info(f"Sending {command.name} to all clients on this system ({self._client_ip})...")
                self._tmcc_buffer.enqueue_command(cmd.as_bytes + self._client_ip.encode())
            return
        if command == TMCC1SyncCommandEnum.RESYNC:
            if self.is_server:
                self._get_system_state()
            else:
                self._tmcc_buffer.enqueue_command(cmd.as_bytes)
            return

        if not self._claim_admin_exit(command, source="local"):
            return
        dispatched = False
        try:
            if self.is_server:
                # if server, signal all clients as well as the server
                assert self._dispatcher is not None
                self._dispatcher.signal_clients(cmd)
            else:
                # send command to server, it will send it to all clients
                # then will execute it on the server itself
                self._tmcc_buffer.enqueue_command(cmd.as_bytes)
            dispatched = True
        finally:
            if not dispatched:
                with self._admin_state_lock:
                    if not self._shutdown_started:
                        previous_action, previously_received = self._admin_exit_previous
                        self._exit_requested = False
                        self._admin_action = previous_action
                        if not previously_received:
                            self._received_admin_cmds.discard(command)
                        self._log_admin_exit("Rolled back admin exit", command, source="local")
        if self.is_server and command == TMCC1SyncCommandEnum.QUIT:
            # A GUI callback may run outside the main thread. Raising
            # KeyboardInterrupt there does not terminate the server process.
            # Clients have already been notified; request local shutdown via
            # the same process-level signal used by propagated admin exits.
            self._log_admin_exit("Sending internal SIGINT", command, source="local")
            os.kill(os.getpid(), signal.SIGINT)
            return
        raise KeyboardInterrupt()

    @staticmethod
    def decode_command(param: List[str]) -> tuple[bytes, CommandReq | PdiReq | None]:
        try:
            param = "".join(param).lower().strip()
            if param.startswith("0x"):
                param = param[2:]
            param = param.replace(":", "")
            byte_str = bytes.fromhex(param)
            if byte_str and byte_str[0] == PDI_SOP:
                cmd = PdiReq.from_bytes(byte_str)
            else:
                cmd = CommandReq.from_bytes(byte_str)
            print(f"0x{byte_str.hex()} --> {cmd}")
            return byte_str, cmd
        except Exception as e:
            log.info(e)
        return bytes(), None

    def send_command(self, param: List[str]) -> None:
        byte_str, cmd = self.decode_command(param)
        if cmd:
            cmd.send()

    def _validate_cli_target(self, request: CommandReq | PdiReq | None) -> None:
        """Require a confirmed database record before CLI control of a 4D target.

        Two-digit commands, known pseudo train aliases, and engine address
        programming remain allowed. Parsing, discovery, and the raw send verb
        do not call this guard.
        """
        if isinstance(request, TmccReq) and request.pdi_command in {PdiCommand.TMCC_TX, PdiCommand.TMCC4_TX}:
            request = request.tmcc_command
        if not isinstance(request, CommandReq) or request.scope not in {CommandScope.ENGINE, CommandScope.TRAIN}:
            return
        if not request.uses_d4_address:
            return
        if request.scope == CommandScope.ENGINE and request.command == TMCC2EngineCommandEnum.SET_ADDRESS:
            return
        self._validate_cli_address(request.scope, request.address)

    def _validate_cli_address(self, scope: CommandScope, address: int) -> None:
        """Reject absent, stale, or placeholder records without creating state."""
        state = self._state_store.get_state(scope, address, False)
        if (
            not isinstance(state, EngineState)
            or state.address != address
            or state.is_deleted
            or not state.is_comp_data_record
            or state.is_comp_data_empty
            or not state.is_d4
            or state.record_no is None
            or not 0 <= state.record_no < 0xFFFF
        ):
            raise ValueError(f"{scope.label} TMCC ID {address} not found")

    def reboot(self, reboot: bool = True) -> None:
        if reboot:
            msg = "rebooting"
        else:
            msg = "shutting down"
        log.info(f"{'Server' if self.is_server else 'Client'} {msg}...")
        # are we running in API mode? if so, send signal
        if self.is_api:
            self._exit_status = PyTrainExitStatus.REBOOT if reboot is True else PyTrainExitStatus.SHUTDOWN
            raise PyTrainExitException(PyTrainExitStatus.REBOOT if reboot is True else PyTrainExitStatus.SHUTDOWN)
        command = self.power_command(reboot)
        result = subprocess.run(command, check=False)
        if result.returncode:
            # Nothing downstream can report this: the caller expects the machine to go
            # away, so a failure is otherwise indistinguishable from success.
            verb = "reboot" if reboot else "shut down"
            log.error(f"Failed to {verb}: `{' '.join(command)}` exited {result.returncode}")

    @staticmethod
    def power_command(reboot: bool) -> list[str]:
        """Command that reboots or powers this machine off.

        The Steam Deck runs PyTrain inside an active local desktop session, where logind
        authorizes reboot and power-off through polkit (allow_active=yes on
        org.freedesktop.login1.reboot / .power-off). So it needs neither sudo nor a
        password, and nothing has to be added to /etc for a SteamOS update to revert. It
        also has no working alternative: the deck account ships with no password, and
        PyTrain launched from Steam has no tty for sudo to prompt on, so sudo shutdown
        fails silently there.

        Caveat: this relies on an *active session*. Run as a systemd system service (see
        installation/pytrain.service.template) there is no session, polkit answers
        "challenge", and this would fail -- a sudoers drop-in or a polkit rule would be
        needed for that case.

        Everywhere else this is unchanged: the Pi's passwordless-sudo shutdown.
        """
        if is_steam_deck():
            return ["systemctl", "reboot" if reboot else "poweroff"]
        command = ["sudo", "shutdown"]
        if reboot:
            command.append("-r")
        command.append("now")
        return command

    def restart(self) -> None:
        try:
            log.info(f"{'Server' if self.is_server else 'Client'} restarting...")
        except KeyboardInterrupt:
            pass
        self.relaunch(PyTrainExitStatus.RESTART)

    def update(self, do_inform: bool = True, relaunch: bool = True) -> None:
        """Update PyTrain in place, then relaunch it so the new code is what runs.

        Pass relaunch=False when the caller has its own way of restarting and this
        method's relaunch would preempt it -- upgrade() does exactly that, because the
        reboot it issues afterward *is* the relaunch.
        """
        if self_update_disabled():
            log.warning("PyTrain self-update is disabled; install a newer application package instead.")
            return

        from .. import PROGRAM_PACKAGE, installed_package, is_package

        if do_inform:
            log.info(f"{'Server' if self.is_server else 'Client'} updating...")
        # API hosts own the update lifecycle; do not modify their environment.
        if self.is_api:
            self._exit_status = PyTrainExitStatus.UPDATE
            raise PyTrainExitException(PyTrainExitStatus.UPDATE)
        # always update pip
        subprocess.run([sys.executable, "-m", "pip", "install", "-U", "pip"], cwd=os.getcwd(), check=False)

        if is_package():
            # update from Pypi; the Steam Deck runs a distribution of its own
            # (pytrain-ogr-nogpio), so update whichever one is actually installed
            package = installed_package() or PROGRAM_PACKAGE
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "-U", "--no-cache-dir", package], cwd=os.getcwd(), check=False
            )
        else:
            # update from GitHub
            subprocess.run(["git", "pull"], cwd=os.getcwd(), check=False)
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "-r", self.requirements_file], cwd=os.getcwd(), check=False
            )
        if relaunch:
            self.relaunch(PyTrainExitStatus.UPDATE)

    @property
    def requirements_file(self) -> str:
        """Requirements file this install updates against.

        The Steam Deck has no GPIO hardware, so it uses the GPIO-free list; the Pi
        packages in the default list either fail to build or are dead weight there.
        Falls back to the default if that file is missing, so an update never aborts on
        a checkout that predates it.
        """
        if is_steam_deck() and Path(os.getcwd(), REQUIREMENTS_NO_GPIO).is_file():
            return REQUIREMENTS_NO_GPIO
        return REQUIREMENTS

    def upgrade(self) -> None:
        if self_update_disabled():
            log.warning("PyTrain self-update/upgrade is disabled in this installation.")
            return
        # The Steam Deck keeps SteamOS updated itself, and its root filesystem is
        # immutable, so apt and rpi-eeprom-update are both meaningless and unavailable
        # there. Skipping the OS half degrades upgrade() to a PyTrain update, the same
        # way it already behaves off Linux.
        upgrade_os = sys.platform == "linux" and not is_steam_deck()
        role = "Server" if self.is_server else "Client"
        log.info(f"{role} {'upgrading and rebooting' if upgrade_os else 'updating'}...")
        # In API mode PyTrain performs no destructive action itself: it records an exit
        # status and hands control back to the host, the same as reboot(), update() and
        # relaunch() do. Checked before anything runs, not after.
        if self.is_api:
            self._exit_status = PyTrainExitStatus.UPGRADE
            raise PyTrainExitException(PyTrainExitStatus.UPGRADE)
        # PyTrain updates first, while the machine is still up. `sudo reboot` returns as
        # soon as systemd accepts the shutdown job rather than blocking until the machine
        # goes down. Anything sequenced after it races the teardown -- and a pip
        # install killed partway leaves a half-written package behind with nothing in the
        # log to say why. When the reboot follows, it is this path's relaunch, so update()
        # must not relaunch as well.
        self.update(do_inform=False, relaunch=not upgrade_os)
        if upgrade_os:
            subprocess.run(["sudo", "apt", "update"], check=False)
            sleep(1)
            subprocess.run(["sudo", "apt", "upgrade", "-y"], check=False)
            sleep(1)
            subprocess.run(["sudo", "apt", "autoremove", "-y"], check=False)
            sleep(1)
            subprocess.run(["sudo", "rpi-eeprom-update", "-a"], check=False)
            log.info(f"{role} upgrade complete; rebooting...")
            sleep(2)
            subprocess.run(["sudo", "reboot"], check=False)

    def relaunch(self, exit_status: PyTrainExitStatus, delay: bool = True) -> None:
        # if we're a client, we need to give the server time to respond; otherwise, we
        # will connect to it as it is shutting down
        if self.is_client is True and delay is True:
            sleep(random.randint(8, 12))
        # are we running in API mode? if so, send signal
        if self.is_api:
            self._exit_status = exit_status
            raise PyTrainExitException(exit_status)
        # are we a service or run from the commandline?
        gui_relaunch = getattr(self, "_gui_owns_admin_lifecycle", False)
        if not gui_relaunch and self.is_service:
            # restart service
            service = f"pytrain_{'server' if self.is_server else 'client'}.service"
            subprocess.run(["sudo", "systemctl", "restart", service], check=False)
        else:
            # rerun commandline pgm
            if self._echo is True and "-echo" not in sys.argv:
                sys.argv.append("-echo")
            elif self._echo is False and "-echo" in sys.argv:
                sys.argv.remove("-echo")

            if self._debug is True and "-debug" not in sys.argv:
                sys.argv.append("-debug")
            elif self._debug is False and "-debug" in sys.argv:
                sys.argv.remove("-debug")
            if gui_relaunch:
                command = list(getattr(self, "_gui_restart_command", None) or [sys.executable, *sys.argv])
                for flag, enabled in (("-echo", self._echo), ("-debug", self._debug)):
                    if enabled is True and flag not in command:
                        command.append(flag)
                    elif enabled is False:
                        command = [argument for argument in command if argument != flag]
                os.execv(command[0], command)
            else:
                os.execv(sys.argv[0], sys.argv)

    @property
    def is_service(self) -> bool:
        from .. import is_linux

        if not is_linux():
            return False
        service = f"pytrain_{'server' if self.is_server else 'client'}.service"
        stat = subprocess.run(["systemctl", "is-active", "--quiet", service], check=False)
        return stat.returncode == 0

    def _start_cache_sync(self) -> None:
        if self._cache_sync_started:
            return
        self._cache_sync_started = True
        if not self._cache_sync_enabled:
            log.info("Cache sync disabled")
            return
        if self.is_client and self._server_cache_sync_capable is False:
            log.info("Cache sync disabled: server did not advertise cache sync support")
            return
        self._cache_sync_manager = CacheSyncManager.build(
            enabled=True,
            is_server=self.is_server,
            sync_port=self._cache_sync_port,
            server_ip=str(self._server) if self.is_client and self._server is not None else None,
            server_sync_port=self._server_cache_sync_port,
            server_advertised_sync=self._server_cache_sync_capable,
            clients_provider=EnqueueProxyRequests.clients if self.is_server else None,
        )

    def register_service(
        self,
        ser2,
        base3,
        server_port,
        cache_sync: bool = False,
        cache_sync_port: int | None = None,
    ) -> ServiceInfo:
        port = server_port
        properties = {
            "version": f"{self.version}",
            "Ser2": "1" if ser2 is True else "0",
            "Base3": "1" if base3 is True else "0",
            "CacheSync": "1" if cache_sync is True else "0",
            "CacheSyncPort": str(cache_sync_port or default_cache_sync_port(server_port)),
        }
        self._server_ips = server_ips = get_ip_address()
        hostname = socket.gethostname()
        hostname = hostname if hostname.endswith(".local") else hostname + ".local"

        # Create the ServiceInfo object
        info = ServiceInfo(
            SERVICE_TYPE,
            SERVICE_NAME,
            addresses=[socket.inet_aton(x) for x in server_ips],
            port=port,
            properties=properties,
            server=hostname,
        )
        # register this machine as serving PyTrain, allowing clients to connect for state updates
        self._zeroconf.register_service(info, allow_name_change=True)
        log.info(f"{PROGRAM_NAME} Service registered successfully!")
        return info

    def update_service(self, update: Dict[str, Any]) -> None:
        self._zeroconf.unregister_service(self._service_info)
        for prop, value in update.items():
            self._service_info.properties[prop.encode("utf-8")] = str(value).encode("utf-8")
        self._zeroconf.register_service(self._service_info)

    @staticmethod
    def cache_sync_properties(info: ServiceInfo) -> tuple[bool, int]:
        cache_sync = False
        cache_sync_port = default_cache_sync_port(info.port)
        for prop, value in info.properties.items():
            decoded_prop = prop.decode("utf-8")
            decoded_value = value.decode("utf-8") if value is not None else None
            if decoded_prop == "CacheSync":
                cache_sync = decoded_value == "1"
            elif decoded_prop == "CacheSyncPort" and decoded_value:
                try:
                    cache_sync_port = int(decoded_value)
                except ValueError:
                    log.debug("Ignoring invalid CacheSyncPort service property: %s", decoded_value)
        return cache_sync, cache_sync_port

    def get_service_info(self) -> Tuple[str, int] | None:
        """
        Attempts to discover PyTrain Servers on the local network.

        This function uses the Zeroconf protocol to discover services and attempts to
        find a suitable server by listening for services, checking specific properties
        on the discovered services, and maintaining certain conditions on the discovery
        process. It listens for a specified type of service, evaluates certain service
        properties, and prioritizes servers based on the presence of certain features.

        The function runs in a loop until either the desired server is found or the
        waiting period expires. It manages the process of server selection, considering
        a particular set of criteria to return the best match.

        Errors occurring during the discovery process are logged, and any services
        found meeting the criteria are returned.

        Returns:
            A tuple containing the address (as a string) and the port (as an integer) of
            the discovered service, if found and meeting criteria, or None if no suitable
            service was discovered within the waiting period.
        """
        started = timer()
        log.debug(
            "Zeroconf discovery starting: pid=%d host=%s platform=%s Python=%s zeroconf=%s service=%s IPv4-only",
            os.getpid(),
            socket.gethostname(),
            sys.platform,
            sys.version.split()[0],
            zeroconf_version,
            SERVICE_TYPE,
        )
        # use poling to see if network is up/loaded at the OS level
        if not wait_for_network():
            log.warning("Network not ready for mDNS (no IPv4 address yet).")
            return None

        z = Zeroconf(ip_version=IPVersion.V4Only)
        an_info = None
        base3_info = None
        browser = None
        waiting = 480
        try:
            # listens for services on a background thread
            browser = ServiceBrowser(z, [SERVICE_TYPE], handlers=[self.on_service_state_change])
            found_at = -1
            log.debug("Zeroconf browser started: discovery budget=240s; Base3-only preference wait>15s")
            cursor = {0: "|", 1: "\\", 2: "-", 3: "/"}
            last_progress = timer()
            if self._headless:
                log.info(f"Looking for {PROGRAM_NAME} Servers...")
            while waiting > 0 and an_info is None:
                print(f"Looking for {PROGRAM_NAME} servers {cursor[waiting % 4]}", end="\r", flush=True)
                waiting -= 1
                if log.isEnabledFor(logging.DEBUG):
                    now = timer()
                    if now - last_progress >= 10:
                        log.debug(
                            "Zeroconf discovery still running: elapsed=%.1fs polls_remaining=%d "
                            "candidates=%d browser_alive=%s",
                            now - started,
                            waiting,
                            len(self._pytrain_servers),
                            browser.is_alive(),
                        )
                        last_progress = now
                if self._server_discovered.wait(0.5):
                    self._server_discovered.clear()
                    if log.isEnabledFor(logging.DEBUG):
                        log.debug(
                            "Zeroconf evaluating %d candidate(s); %d polls remain", len(self._pytrain_servers), waiting
                        )

                    for info in self._pytrain_servers:
                        is_ser2 = False
                        is_base3 = False
                        for prop, value in info.properties.items():
                            decoded_prop = prop.decode("utf-8")
                            decoded_value = value.decode("utf-8") if value is not None else None
                            if decoded_prop == "Ser2":
                                is_ser2 = decoded_value == "1"
                            elif decoded_prop == "Base3":
                                is_base3 = decoded_value == "1"
                        if log.isEnabledFor(logging.DEBUG):
                            log.debug(
                                "Zeroconf candidate %s: server=%s port=%s Base3=%s Ser2=%s properties=%r",
                                getattr(info, "name", "<unnamed>"),
                                info.server,
                                info.port,
                                is_base3,
                                is_ser2,
                                info.properties,
                            )
                        if not is_base3:
                            if log.isEnabledFor(logging.DEBUG):
                                log.debug(
                                    "Zeroconf candidate %s is not selectable: no Base3 capability",
                                    getattr(info, "name", "<unnamed>"),
                                )
                        if is_base3:
                            base3_info = info
                        if is_ser2 is True and is_base3 is True:
                            waiting = 0
                            an_info = info
                            if log.isEnabledFor(logging.DEBUG):
                                log.debug(
                                    "Zeroconf selected %s immediately: combined Base3/SER2 server",
                                    getattr(info, "name", "<unnamed>"),
                                )
                            break
                if an_info:
                    # if an_info is non-null, we found a suitable server with both a Base and a Ser2
                    break
                if base3_info:
                    # if we found a server with a Base 3, and more than
                    # 15 seconds have passed, return it
                    if found_at < 0:
                        found_at = waiting
                        if log.isEnabledFor(logging.DEBUG):
                            log.debug(
                                "Zeroconf holding Base3-only candidate %s while waiting for combined server",
                                getattr(base3_info, "name", "<unnamed>"),
                            )
                    elif ((found_at - waiting) / 2) > 15:
                        an_info = base3_info
                        if log.isEnabledFor(logging.DEBUG):
                            log.debug(
                                "Zeroconf selected %s after Base3-only preference wait",
                                getattr(an_info, "name", "<unnamed>"),
                            )
                        break
        except Exception as e:
            log.debug("Zeroconf discovery raised an exception", exc_info=True)
            log.warning(e)
        finally:
            log.debug(
                "Zeroconf discovery finished: elapsed=%.3fs selected=%s candidates=%d polls_remaining=%d",
                timer() - started,
                getattr(an_info, "name", "<unnamed>") if an_info else None,
                len(self._pytrain_servers),
                waiting,
            )
            if self._headless:
                if an_info:
                    log.info(f"Found {PROGRAM_NAME} Server at {an_info.server} on port {an_info.port}")
                else:
                    log.info(f"No {PROGRAM_NAME} Server found on local network")
            else:
                print(flush=True)
            try:
                if browser is not None:
                    browser.cancel()  # polite shutdown
            finally:
                z.close()

        if an_info:
            self._server_cache_sync_capable, self._server_cache_sync_port = self.cache_sync_properties(an_info)
            assert an_info.port  # Port can't be None
            address = an_info.parsed_addresses()[0]
            log.debug("Zeroconf connecting to selected server %s:%s", address, an_info.port)
            return address, an_info.port
        else:
            return None

    def on_service_state_change(
        self,
        zeroconf: Zeroconf,
        service_type: str,
        name: str,
        state_change: ServiceStateChange,
    ):
        if log.isEnabledFor(logging.DEBUG):
            log.debug(f"Service {name} of type {service_type} state changed: {state_change}")
        if state_change is ServiceStateChange.Added:
            lookup_started = timer()
            log.debug("Zeroconf resolving added service %s", name)
            info = zeroconf.get_service_info(service_type, name)
            log.debug(
                "Zeroconf service lookup finished: name=%s resolved=%s elapsed=%.3fs",
                name,
                info is not None,
                timer() - lookup_started,
            )
            # Recording the discovered server must never depend on the log level: a debug
            # guard that gates behavior costs a client the full 480 x wait(0.5) = 240 second
            # search in _find_server, followed by "No PyTrain Server found on local network",
            # long before anyone suspects logging. Keep the debug line inside its own guard.
            if info:
                if log.isEnabledFor(logging.DEBUG):
                    log.debug(f"Discovered {PROGRAM_NAME} Server {name} on {info.server} on port {info.port} ({name})")
                    try:
                        addresses = info.parsed_addresses()
                    except Exception:
                        # Diagnostics must not prevent recording a discovered service.
                        addresses = "unavailable"
                    log.debug(
                        "Zeroconf resolved service %s: addresses=%s properties=%r", name, addresses, info.properties
                    )
                self._pytrain_servers.append(info)
                self._server_discovered.set()
            else:
                log.debug("Zeroconf service %s has no resolved details; no candidate recorded", name)
        else:
            log.debug("Zeroconf event %s for %s ignored by current Added-only policy", state_change, name)

    def shutdown_service(self):
        if self._service_info and self._zeroconf:
            self._zeroconf.unregister_service(self._service_info)
            self._zeroconf.close()
            self._service_info = self._zeroconf = None

    def publish_accessory_config(self, content: bytes, **options) -> dict:
        """Publish and back up each node's active config; call from a worker.

        Returns server acceptance and per-node receipts. This does not reload
        in-memory accessories. Optional expected_hash compares server bytes.
        """
        if self._cache_sync_manager is None:
            return {"status": "unavailable", "accepted": False, "nodes": {}}
        return self._cache_sync_manager.publish_accessory_config(content, **options)

    def invalidate_cache_file(self, cache: str, path: str, **options) -> dict:
        """Invalidate one relative cache path and wait for per-node receipts.

        Call from a worker. Notified derived-cache writers may regenerate a new
        generation; disconnected nodes reconcile on their next server sync.
        """
        if self._cache_sync_manager is None:
            return {"status": "unavailable", "accepted": False, "nodes": {}}
        return self._cache_sync_manager.invalidate_cache_file(cache, path, **options)

    def shutdown_cache(self):
        with self._shutdown_lock:
            if self._cache_sync_manager is not None:
                CacheSyncManager.stop()
                self._cache_sync_manager = None

    def parse_cli(self, command_line: str) -> CommandReq | str | None:
        """
        Parse a command line to determine ig it's a valid command, if so,
        return the command. If not, return an informative error message
        """
        # get the first token and check it for pytrain-specific command
        token = command_line.split()[0] if command_line else None
        if token is None:
            return "No command specified."
        # is token an admin command?
        if token.lower() in ADMIN_COMMAND_TO_ACTION_MAP:
            return f"Unrecognized command: {token}"

        # call _handle_command to do the command parsing
        return self._handle_command(command_line, parse_only=True)

    @staticmethod
    def _is_int(s: str) -> bool:
        try:
            int(s)
            return True
        except ValueError:
            return False

    @staticmethod
    def _admin_enum(admin_cmd: str) -> CommandDefEnum:
        if admin_cmd and admin_cmd.lower() in ADMIN_COMMAND_TO_ACTION_MAP:
            return cast(CommandDefEnum, ADMIN_COMMAND_TO_ACTION_MAP.get(admin_cmd.lower()))
        raise ValueError(f"Unrecognized admin command: {admin_cmd}")

    # noinspection unreachable-code
    def _handle_command(self, ui: str, parse_only: bool = False) -> str | CommandReq | None:
        """
        Parse the user's input, reusing the individual CLI command parsers.
        If a valid command is specified, send it to the Lionel LCS SER2.
        """
        if ui is None:
            return "No command specified."
        ui = ui.strip()
        if ui:
            # display help if user enters '?'
            if ui == "?":
                ui = "h"
            # the argparse library requires the argument string to be presented as a list
            original_ui_parts = ui.split()
            ui_parts = ui.lower().split()
            if ui_parts[0]:
                # parse the first token
                ui_parser = None
                try:
                    # if the keyboard input starts with a valid command, args.command
                    # is set to the corresponding CLI command class or the verb 'quit'
                    command_parser = self._command_parser()
                    if parse_only and isinstance(command_parser, PyTrainArgumentParser):
                        command_parser.clear_exit_on_error()
                    args = command_parser.parse_args(["-" + ui_parts[0]])
                    if parse_only is False and args.command == "quit":
                        # if server, signal clients to disconnect
                        if self.is_server and self._dispatcher:
                            self._dispatcher.signal_clients()
                        elif self.is_client and len(ui_parts) > 1 and ui_parts[1] == "server":
                            # signal server to quit
                            log.info(f"Sending Quit request to {PROGRAM_NAME} server...")
                            cmd = CommandReq(self._admin_enum("quit"))
                            self._tmcc_buffer.enqueue_command(cmd.as_bytes)
                            return None
                        # Local quit: claim so teardown guards and the API host handoff
                        # see a committed QUIT. Remaining nodes keep running for clients.
                        self._claim_admin_exit(self._admin_enum("quit"), source="local")
                        raise KeyboardInterrupt()
                    elif parse_only is False and args.command == "resync":
                        self._handle_resync(ui_parts[1:])
                        return None
                    elif parse_only is False and args.command in ADMIN_COMMAND_TO_ACTION_MAP:
                        self.do_admin_cmd(self._admin_enum(args.command), ui_parts[1:])
                        return None
                    elif parse_only is False and args.command == "help":
                        self._command_parser().parse_args(["-help"])
                    if parse_only is False and args.command == "db":
                        self._do_db(ui_parts[1:])
                        return None
                    if parse_only is False and args.command == "info":
                        self._get_engine_info(ui_parts[1:])
                        return None
                    if parse_only is False and args.command == "decode":
                        self.decode_command(ui_parts[1:])
                        return None
                    if parse_only is False and args.command == "send":
                        self.send_command(ui_parts[1:])
                        return None
                    if parse_only is False and args.command == "pdi":
                        try:
                            self._do_pdi(ui_parts[1:])
                        except Exception as e:
                            log.warning(e)
                        return None
                    if parse_only is False and args.command == "debug":
                        self._handle_debug(ui_parts)
                        return None
                    if parse_only is False and args.command == "echo":
                        self._handle_echo(ui_parts)
                        return None
                    if parse_only is False and args.command == "uptime":
                        print(timedelta(seconds=timer() - self._started_at))
                        return None
                    if parse_only is False and args.command == "version":
                        print(self.version)
                        return None
                    if args.command == CacheCli:
                        # Cache filenames can be case-sensitive on disk, so preserve the user's
                        # filename token while still allowing case-insensitive cache verbs.
                        ui_parts = original_ui_parts
                        ui_parts[0] = ui_parts[0].lower()
                        if len(ui_parts) > 1:
                            ui_parts[1] = ui_parts[1].lower()
                    #
                    # we're done with the admin/special commands, now do train stuff
                    ui_parser = args.command.command_parser()
                    ui_parser.remove_args(["base", "baudrate", "client", "port", "server"])
                    # very hacky; should turn into a method to reduce complexity of this section
                    # if the user entered "tr...", treat this as a train command
                    # normally, this is done by adding the "-train" token after the tmcc_id but
                    # before any subparsers
                    is_train_cmd = is_engine_cmd = False
                    if "train".startswith(ui_parts[0].strip().lower()) and len(ui_parts) > 2:
                        has_train_arg = False
                        for token in ui_parts[2:]:
                            if token.startswith("-"):
                                if "-train".startswith(token.lower()):
                                    is_train_cmd = has_train_arg = True
                                    break
                            else:
                                break  # we're into a subparser
                        if not has_train_arg:
                            is_train_cmd = True
                            ui_parts.insert(2, "-train")
                    elif "engine".startswith(ui_parts[0].strip().lower()) and len(ui_parts) > 2:
                        is_engine_cmd = True

                    if parse_only is True and isinstance(ui_parser, PyTrainArgumentParser):
                        # TODO: provide tool to get usage text
                        ui_parser.clear_exit_on_error()

                    # if this is a train or engine command, check for tmcc mode
                    if (is_train_cmd or is_engine_cmd) and self._is_int(ui_parts[1]):
                        assert self._state_store is not None
                        tmcc_id = int(ui_parts[1])
                        cmd_scope = CommandScope.ENGINE if is_engine_cmd else CommandScope.TRAIN
                        state = self._state_store.get_state(cmd_scope, tmcc_id, False)
                        if state.is_tmcc if isinstance(state, EngineState) else True:
                            has_tmcc_arg = has_legacy_arg = False
                            for token in ui_parts[2:]:
                                if token.startswith("-"):
                                    if "-tmcc".startswith(token.lower()):
                                        has_tmcc_arg = True
                                    elif "-legacy".startswith(token.lower()):
                                        has_legacy_arg = True
                                else:
                                    break  # we're into a subparser
                            if not has_tmcc_arg and not has_legacy_arg and tmcc_id <= 99:
                                ui_parts.insert(2, "-tmcc")

                        if (
                            not parse_only
                            and 100 <= tmcc_id <= 9999
                            and not (
                                cmd_scope == CommandScope.TRAIN and ComponentStateStore.is_pseudo_train_id(tmcc_id)
                            )
                        ):
                            # Reject unknown 4D targets before speed-sequence construction.
                            parsed = ui_parser.parse_args(ui_parts[1:])
                            option = getattr(parsed, "option", None)
                            programming = cmd_scope == CommandScope.ENGINE and option == "SET_ADDRESS"
                            if not programming and option != "CLEAR":
                                self._validate_cli_address(cmd_scope, tmcc_id)

                    # parse command line with the appropriate parser
                    cli_cmd = args.command(ui_parser, ui_parts[1:], False)
                    if cli_cmd.command is None:
                        raise ArgumentError(None, f"'{ui}' is not a valid command")
                    if parse_only is True and isinstance(ui_parser, PyTrainArgumentParser):
                        return cli_cmd.command.command_req
                    self._validate_cli_target(cli_cmd.command.command_req)
                    if log.isEnabledFor(logging.DEBUG):
                        log.debug(f"Sending {cli_cmd.command.command_req}")
                    cli_cmd.send()
                except (ArgumentError, NotImplementedError, ValueError) as e:
                    message = e.message if hasattr(e, "message") else str(e)
                    if parse_only:
                        return message
                    log.warning(message)
                finally:
                    if ui_parser and parse_only is True:
                        ui_parser.reset_exit_on_error()
        return None

    def _handle_pytrain_command(self, request: PyTrainCommandReq) -> None:
        """Interpret administrative payloads locally, enforcing each command's policy."""
        if not request.can_execute(is_server=self.is_server):
            log.warning("%s requires server execution", request.command.name)
            return
        if request.command is PyTrainCommandEnum.RESYNC:
            repair = bool(request.data_bytes[0] & 1)
            self._get_system_state(repair=repair)
        else:
            log.warning("Unsupported PyTrain administrative command: %s", request.command)

    def _handle_resync(self, arguments: list[str]) -> None:
        """Parse a per-request repair option without treating it as a node address."""
        parser = PyTrainArgumentParser(prog="resync", description="Reload server state from the Lionel Base")
        parser.add_argument("-repair", action="store_true", help="Repair unset train assignments during this resync")
        parser.add_argument(
            "target", nargs="?", help="Existing admin destination; server explicitly forwards repair resync"
        )
        parser.clear_exit_on_error()
        args = parser.parse_args(arguments)
        if args.repair:
            if args.target not in (None, "server"):
                raise ValueError("resync -repair can only target the server")
            self.do_admin_cmd(self._admin_enum("resync_repair"), [args.target] if args.target else None)
        elif self.is_server:
            self._get_system_state()
        else:
            self.do_admin_cmd(TMCC1SyncCommandEnum.RESYNC, arguments)

    def _get_system_state(self, is_startup: bool = False, repair: bool | None = None):
        """
        Send PDI requests to get data on all engines, trains, switches, routes, and accessories
        from the Lionel Base 3. Only initial startup waits for synchronization;
        resync always returns after launching StartupState's background scan.
        """
        assert self._state_store is not None
        assert self._dispatcher is not None
        listener = self._pdi_buffer
        sender_options = {}
        if listener is None:
            if self.is_server:
                log.warning("Resync requires a Base 3 connection")
                return
            listener = PdiListener.get()
            sender_options["request_sender"] = self._tmcc_buffer
        enabled = self._repair if repair is None else repair
        if is_startup and self.is_client:
            enabled = False  # Startup repairs remain server-only, even with an explicit override.
        base_address = self._base_addr or self._tmcc_buffer.base3_address
        sync_state = self._state_store.get_state(CommandScope.SYNC, 99)
        # Serialize the check/start pair across client and local resync requests.
        # Resync returns immediately, while the StartupState thread owns the scan.
        with self._admin_state_lock:
            current = getattr(self, "_startup_state", None)
            if current is not None and current.is_alive():
                log.warning("Resync ignored: a roster scan is already in progress")
                return
            self._startup_state = StartupState(
                listener,
                self._dispatcher,
                self._pdi_state_store,
                force_sync=self._force_sync,
                no_d4=self._no_d4,
                repair=enabled,
                **sender_options,
            )
        if is_startup and not self._no_wait:  # Only initial startup waits for the roster.
            cycle = 0
            cursor = {0: "|", 1: "/", 2: "-", 3: "\\"}
            print(f"Loading roster from Lionel Base at {base_address}... {cursor[cycle]}", end="\r")
            if isinstance(sync_state, SyncState):
                while not sync_state.is_synchronized():
                    cycle += 1
                    print(f"Loading roster from Lionel Base at {base_address}... {cursor[cycle % 4]}", end="\r")
                    sleep(0.10)
                print(f"Loading roster from Lionel Base at {base_address} ...Done")
            else:
                print("")
        else:
            log.info(f"Loading roster from Lionel Base at {base_address}...")

    def _get_engine_info(self, param) -> None:
        try:
            if len(param) >= 1:
                address = int(param[0])
                state = self._state_store.get_state(CommandScope.ENGINE, address, create=False)
                if isinstance(state, EngineState) and state.bt_id:
                    info = ProdInfo.by_btid(state.bt_id)
                    if info:
                        log.info("From the Lionel product database:")
                        for k, v in info.as_dict().items():
                            log.info(f"{k}: {v}")
                        return
                log.info(f"No product information available on Engine {address}...")
        except Exception as e:
            log.exception(e)

    # noinspection unsupported-operator
    def _do_db(self, param) -> None:
        assert self._state_store is not None
        try:
            if len(param) >= 1:
                param0 = param[0].strip().lower()
                scope = CommandScope.by_prefix(param0)
                if scope is not None:
                    query = None
                    if len(param) > 1:
                        if param[1].isdigit():
                            address = int(param[1])

                            state = self._state_store.query(scope, address)
                            if state:
                                print(state)
                                return
                            else:
                                print(f"No data available for this {scope.title}.")
                            return
                        else:
                            query = param[1].strip().lower()
                    if scope in self._state_store:
                        no_data = True
                        for state in self._state_store.get_all(scope):
                            # Filters and displays component states matching search query
                            if (
                                query is None
                                or query in state.name.lower()
                                or (isinstance(state, EngineState) and query in state.engine_type_label.lower())
                                or (isinstance(state, EngineState) and query in state.control_type_label.lower())
                                or (isinstance(state, EngineState) and query in state.sound_type_label.lower())
                                or (isinstance(state, EngineState) and query == "bt" and state.bt_id)
                                or (isinstance(state, EngineState) and state.bt_id and query == state.bt_id.lower())
                            ):
                                print(state)
                                no_data = False
                        if no_data:
                            print("No data")
                        return
                elif param0 == "lcs":
                    from ..pdi.pdi_device import PdiDevice

                    if len(param) > 1:
                        dev = PdiDevice.by_prefix(param[1])
                        if dev and dev in self._pdi_state_store:
                            for config in self._pdi_state_store.get_all(dev):
                                print(config)
                            return
                    else:
                        keys = self._pdi_state_store.keys()
                        if keys:
                            for key in keys:
                                num = len(self._pdi_state_store.keys(key))
                                print(f"{key.label}s: {num}")
                            return
            else:
                keys = self._state_store.keys()
                if keys:
                    for key in keys:
                        if key in {CommandScope.BASE, CommandScope.SYNC, CommandScope.IRDA}:
                            continue
                        num = len(self._state_store.keys(key))
                        print(f"{key.label}s: {num}")
                    return
            print("No data")
        except Exception as e:
            log.exception(e)

    def _handle_debug(self, ui_parts: List[str] | None = None):
        if ui_parts is None:
            ui_parts = ["debug"]
        if len(ui_parts) == 1 or (len(ui_parts) > 1 and ui_parts[1].lower() == "on"):
            if self._debug is False:
                self._enable_debug()
        else:
            if self._debug is True:
                self._disable_debug()

    def _disable_debug(self):
        log.info("Debug logging DISABLED...")
        # The root level and the handler levels must move together: the root decides whether a
        # record is built at all, the handlers only whether it is written. This module's own
        # logger is left at NOTSET so it inherits from the root like every other module.
        set_log_level(logging.INFO)
        self._debug = False

    def _enable_debug(self):
        log.info("Debug logging ENABLED...")
        set_log_level(logging.DEBUG)
        self._debug = True

    @property
    def debug(self) -> bool:
        return self._debug

    @debug.setter
    def debug(self, value: bool):
        """Sets debug mode by enabling or disabling it"""
        if bool(value):
            if not self._debug:
                self._enable_debug()
        else:
            if self._debug:
                self._disable_debug()

    def _handle_echo(self, ui_parts: List[str] | None = None):
        if ui_parts is None:
            ui_parts = ["echo"]
        if len(ui_parts) == 1 or (len(ui_parts) > 1 and ui_parts[1].lower() == "on"):
            if self._echo is False:
                self._enable_echo()
        else:
            if self._echo is True:
                self._disable_echo()

    def _disable_echo(self):
        self._tmcc_listener.unsubscribe(self, BROADCAST_TOPIC)
        log.info("TMCC command echoing DISABLED...")
        if self._pdi_buffer:
            self._pdi_buffer.unsubscribe(self, BROADCAST_TOPIC)
        log.info("PDI command echoing DISABLED...")
        self._echo = False

    def _enable_echo(self):
        self._tmcc_listener.listen_for(self, BROADCAST_TOPIC)
        log.info("TMCC command echoing ENABLED...")
        if self._pdi_buffer:
            self._pdi_buffer.listen_for(self, BROADCAST_TOPIC)
        log.info("PDI command echoing ENABLED...")
        self._echo = True

    @property
    def echo(self) -> bool:
        return self._echo

    @echo.setter
    def echo(self, value: bool):
        """Sets echo state; enables/disables echoing as needed"""
        if bool(value):
            if not self._echo:
                self._enable_echo()
        else:
            if self._echo:
                self._disable_echo()

    def _do_pdi(self, param: List[str]) -> None:
        param_len = len(param)
        agr = None
        if param_len == 1:
            if param[0].lower().startswith("ba"):
                agr = BaseReq(0, PdiCommand.BASE)
        elif param_len >= 2 and param[0].lower().startswith("d"):  # 4-digit base commands
            param[0] = "d4_train" if param[0].lower().startswith("dt") else param[0]
            pdi = PdiCommand.by_prefix(param[0], raise_exception=True)
            action = D4Action.by_prefix(param[1], raise_exception=True)
            assert pdi is not None
            if action in {D4Action.COUNT, D4Action.FIRST_REC, D4Action.FREE_REC}:
                agr = D4Req(0, pdi, action=action)
            # Builds D4 request with MAP, NEXT_REC, or QUERY/UPDATE parameters and validation
            if agr is None and param_len >= 3:
                if action == D4Action.MAP:
                    tmcc_id = int(param[2])
                    if tmcc_id > 99:
                        agr = D4Req(0, pdi, action=action, tmcc_id=tmcc_id)
                    else:
                        raise AttributeError(f"PDI {action.label} only supported for 4-digit TMCC IDs")
                elif action in {D4Action.NEXT_REC, D4Action.CLEAR}:
                    rec_no = int(param[2])
                    if action == D4Action.CLEAR:
                        agr = D4Req(rec_no, pdi, action=action)
                    else:
                        agr = D4Req(rec_no, pdi, action=action, start=0, data_length=0xC0)
                elif action in {D4Action.QUERY, D4Action.UPDATE}:
                    rec_no = int(param[2], 16) if "0x" in param[2] else int(param[2])
                    start = (int(param[3], 16) if "0x" in param[3] else int(param[3])) if param_len > 3 else 0
                    length = (int(param[4], 16) if "0x" in param[4] else int(param[4])) if param_len > 4 else 0xC0
                    if action == D4Action.UPDATE and param_len > 5:
                        db = (int(param[5], 16) if "0x" in param[5] else int(param[5])).to_bytes(
                            length, byteorder="little"
                        )
                    else:
                        db = None
                        action = D4Action.QUERY
                    agr = D4Req(rec_no, pdi, action=action, start=start, data_length=length, data_bytes=db)
            if agr is None:
                label = action.label if action else str(action)
                log.info(f"Unsupported D4 command: {label} --> {param}")
        elif param_len >= 2 and param[0].lower().startswith("m"):  # Base Memory commands
            pdi = PdiCommand.BASE_MEMORY
            rec_no = int(param[1], 16) if "0x" in param[1] else int(param[1])
            scope = CommandScope.by_prefix(param[2], raise_exception=True) if param_len > 2 else CommandScope.ENGINE
            start = (int(param[3], 16) if "0x" in param[3] else int(param[3])) if param_len > 3 else 0
            length = (int(param[4], 16) if "0x" in param[4] else int(param[4])) if param_len > 4 else 0xC0
            agr = BaseReq(rec_no, pdi, scope=scope, start=start, data_length=length)
        elif param_len == 2:
            if param[0].lower().startswith("e"):
                agr = BaseReq(int(param[1]), PdiCommand.BASE_ENGINE)
            elif param[0].lower().startswith("t"):
                agr = BaseReq(int(param[1]), PdiCommand.BASE_TRAIN)
            elif param[0].lower().startswith("a"):
                agr = BaseReq(int(param[1]), PdiCommand.BASE_ACC)
            elif param[0].lower().startswith("s"):
                agr = BaseReq(int(param[1]), PdiCommand.BASE_SWITCH)
            elif param[0].lower().startswith("r"):
                agr = BaseReq(int(param[1]), PdiCommand.BASE_ROUTE)
        elif param_len >= 3:
            from ..pdi.constants import Amc2Action, CommonAction, IrdaAction
            from ..pdi.irda_req import IrdaReq, IrdaSequence
            from ..pdi.pdi_device import PdiDevice

            dev = PdiDevice.by_prefix(param[0])
            if dev is None:
                raise AttributeError(f"Device '{param[0]}' not defined")
            tmcc_id = int(param[1])
            ca = CommonAction.by_prefix(param[2])
            if ca is None:
                ca = dev.value.enums.by_prefix(param[2])
                if ca is None:
                    raise AttributeError(f"Action '{param[2]}' not valid")
            if ca == CommonAction.FIRMWARE:
                agr = dev.firmware(tmcc_id)
            elif ca == CommonAction.STATUS:
                agr = dev.status(tmcc_id)
            elif ca == CommonAction.INFO:
                agr = dev.info(tmcc_id)
            elif ca == CommonAction.CONFIG:
                agr = dev.config(tmcc_id)
            elif ca == CommonAction.IDENTIFY:
                ident = 1
                if tmcc_id < 0:
                    ident = 0
                    tmcc_id = -tmcc_id
                agr = dev.identify(tmcc_id, ident=ident)
            elif ca == CommonAction.CLEAR_ERRORS:
                agr = dev.clear_errors(tmcc_id)
            elif ca == CommonAction.RESET:
                agr = dev.reset(tmcc_id)
            elif ca == IrdaAction.SEQUENCE:
                if param_len > 3:
                    seq = IrdaSequence.by_prefix(param[3])
                    if seq is None and param[3].isnumeric():
                        seq = IrdaSequence.by_value(int(param[3]))
                    if seq is None:
                        raise AttributeError(f"Sequence '{param[3]}' is invalid")
                    agr = IrdaReq(tmcc_id, PdiCommand.IRDA_SET, ca, sequence=seq)
            elif ca in {Asc2Action.CONTROL1, Asc2Action.CONTROL5}:
                data = 1
                if param_len > 3:
                    data = int(param[3])
                agr = Asc2Req(tmcc_id, PdiCommand.ASC2_SET, ca, values=data)
            elif ca in {Amc2Action.MOTOR, Amc2Action.LAMP}:
                if param_len >= 4:
                    device = int(param[3])
                    if param_len == 4:
                        if ca == Amc2Action.MOTOR:
                            agr = Amc2Req(tmcc_id, PdiCommand.AMC2_GET, ca, motor=device)
                        else:
                            agr = Amc2Req(tmcc_id, PdiCommand.AMC2_GET, ca, lamp=device)
                    elif param_len == 5 and ca == Amc2Action.LAMP:
                        level = int(param[4])
                        agr = Amc2Req(tmcc_id, PdiCommand.AMC2_SET, ca, lamp=device, level=level)
                    elif param_len == 6 and ca == Amc2Action.MOTOR:
                        speed = int(param[4])
                        dr = Direction.by_prefix(param[5])
                        agr = Amc2Req(tmcc_id, PdiCommand.AMC2_SET, ca, motor=device, speed=speed, direction=dr)
                    else:
                        raise AttributeError(f"Invalid parameter count for AMC2 {ca.label}")
                else:
                    raise AttributeError(f"Must specify motor/lamp value for {ca.label}")
            elif ca is not None:
                agr = dev.build_req(tmcc_id, ca)
        else:
            agr = AllReq()
        if agr is not None:
            if log.isEnabledFor(logging.DEBUG):
                log.debug(f"Sending {agr}...")
            if self.is_server and self._pdi_buffer is not None:
                self._pdi_buffer.enqueue_command(agr)
            else:
                self._tmcc_buffer.enqueue_command(agr.as_bytes)

    @staticmethod
    def _command_parser() -> ArgumentParser:
        """
        Parse the first token of the user's input
        """
        command_parser = PyTrainArgumentParser(
            prog="",
            description="Valid commands:",
            epilog="Commands can be abbreviated, so long as they are unique; e.g., 'en', "
            "or 'eng' are the same as typing 'engine'. Help on a specific command "
            "is also available by typing the command name (or abbreviation), "
            "followed by '-h', e.g., 'sw -h'",
            formatter_class=StripPrefixesHelpFormatter,
            exit_on_error=False,
        )
        group = command_parser.add_mutually_exclusive_group()
        group.add_argument(
            "-accessory", action="store_const", const=AccCli, dest="command", help="Issue accessory commands"
        )
        group.add_argument("-asc2", action="store_const", const=Asc2Cli, dest="command", help="Issue Asc2 commands")
        group.add_argument("-amc2", action="store_const", const=Amc2Cli, dest="command", help="Issue Amc2 commands")
        group.add_argument("-bpc2", action="store_const", const=Bpc2Cli, dest="command", help="Issue Bpc2 commands")
        group.add_argument(
            "-cache",
            action="store_const",
            const=CacheCli,
            dest="command",
            help="Cache operations",
        )
        group.add_argument(
            "-clear",
            action="store_const",
            const=ClearCli,
            dest="command",
            help="Clear/delete engine/train/switch/accessory records",
        )
        group.add_argument(
            "-csv",
            action="store_const",
            const=CsvCli,
            dest="command",
            help="Export CSV files for engine/train/switch/accessory records",
        )
        group.add_argument(
            "-db", action="store_const", const="db", dest="command", help="Query engine/train/switch/accessory state"
        )
        group.add_argument(
            "-decode", action="store_const", const="decode", dest="command", help="Decode TMCC command bytes"
        )
        group.add_argument(
            "-dialogs", action="store_const", const=DialogsCli, dest="command", help="Trigger RailSounds dialogs"
        )
        group.add_argument(
            "-debug", action="store_const", const="debug", dest="command", help="Enable/disable debug logging"
        )
        group.add_argument(
            "-echo", action="store_const", const="echo", dest="command", help="Enable/disable TMCC command echoing"
        )
        group.add_argument(
            "-effects",
            action="store_const",
            const=EffectsCli,
            dest="command",
            help="Issue engine/train effects commands",
        )
        group.add_argument(
            "-engine", action="store_const", const=EngineCli, dest="command", help="Issue engine commands"
        )
        group.add_argument("-train", action="store_const", const=EngineCli, dest="command", help="Issue train commands")
        group.add_argument("-halt", action="store_const", const=HaltCli, dest="command", help="Emergency stop")
        group.add_argument(
            "-info",
            action="store_const",
            const="info",
            dest="command",
            help="Get product info from Lionel",
        )
        group.add_argument(
            "-lighting",
            action="store_const",
            const=LightingCli,
            dest="command",
            help="Issue engine/train lighting effects commands",
        )
        group.add_argument("-pdi", action="store_const", const="pdi", dest="command", help="Sent PDI commands")
        group.add_argument("-quit", action="store_const", const="quit", dest="command", help=f"Quit {PROGRAM_NAME}")
        group.add_argument(
            "-reboot",
            action="store_const",
            const="reboot",
            dest="command",
            help=f"Quit {PROGRAM_NAME} and reboot all nodes",
        )
        group.add_argument(
            "-validate",
            action="store_const",
            const=ValidateCli,
            dest="command",
            help="Validate state and Base 3 configuration (read-only)",
        )
        group.add_argument(
            "-reindex",
            action="store_const",
            const=ReindexCli,
            dest="command",
            help="Reindex 2-digit records on the Lionel Base 3",
        )
        group.add_argument(
            "-restart",
            action="store_const",
            const="restart",
            dest="command",
            help=f"Quit {PROGRAM_NAME} and restart on all nodes",
        )
        group.add_argument("-resync_repair", action="store_const", const="resync_repair", dest="command", help=SUPPRESS)
        group.add_argument(
            "-resync",
            action="store_const",
            const="resync",
            dest="command",
            help=f"Reload {PROGRAM_NAME} state from Lionel Base 3 (resync [-repair])",
        )
        group.add_argument("-route", action="store_const", const=RouteCli, dest="command", help="Fire defined routes")
        group.add_argument(
            "-send", action="store_const", const="send", dest="command", help="Send TMCC/PDI command bytes"
        )
        group.add_argument(
            "-shutdown",
            action="store_const",
            const="shutdown",
            dest="command",
            help=f"Quit {PROGRAM_NAME} and shutdown all nodes",
        )
        group.add_argument(
            "-sounds",
            action="store_const",
            const=SoundEffectsCli,
            dest="command",
            help="Issue engine/train RailSound effects commands",
        )
        group.add_argument("-switch", action="store_const", const=SwitchCli, dest="command", help="Throw switches")

        group.add_argument(
            "-update",
            action="store_const",
            const="update",
            dest="command",
            help=f"Quit {PROGRAM_NAME} and update all nodes to latest release,",
        )
        group.add_argument(
            "-upgrade",
            action="store_const",
            const="upgrade",
            dest="command",
            help=f"Quit {PROGRAM_NAME}, upgrade the OS on all nodes, and update to latest release,",
        )
        group.add_argument(
            "-uptime",
            action="store_const",
            const="uptime",
            dest="command",
            help=f"Elapsed time this instance of {PROGRAM_NAME} has been active,",
        )
        group.add_argument(
            "-v",
            "-version",
            action="store_const",
            const="version",
            dest="command",
            help=f"Show current {PROGRAM_NAME} version,",
        )
        return command_parser


class ButtonsFileLoader(Thread):
    """
    We run the startup-script reader so that we can continue with
    the main program while the script is loading
    """

    def __init__(self, buttons_file: str, pytrain: PyTrain) -> None:
        super().__init__(daemon=True, name=f"{PROGRAM_NAME} Buttons Script Loader")
        self._buttons_file = buttons_file
        self._pytrain = pytrain
        self.start()

    def run(self) -> None:
        if os.path.isfile(self._buttons_file):
            log.info(f"Loading buttons file: {self._buttons_file}...")
            with open(self._buttons_file, mode="r", encoding="utf-8") as script:
                code = script.read()
                try:
                    import builtins

                    namespace = dict(globals())
                    namespace.update(__name__="__pytrain_buttons__", __file__=self._buttons_file, self=self)
                    package = __package__.rsplit(".", 1)[0]
                    if package.startswith("src."):
                        # Source launchers keep script imports on their existing runtime
                        # without rebinding process-wide public package modules.
                        def import_buttons_module(name, globals=None, locals=None, fromlist=(), level=0):
                            if not level and (name == "pytrain" or name.startswith("pytrain.")):
                                translated = package + name.removeprefix("pytrain")
                                imported = builtins.__import__(translated, globals, locals, fromlist, level)
                                return imported if fromlist else sys.modules[package]
                            return builtins.__import__(name, globals, locals, fromlist, level)

                        namespace["__builtins__"] = dict(vars(builtins), __import__=import_buttons_module)
                    exec(compile(code, self._buttons_file, "exec"), namespace)
                    log.info("Buttons registered...")
                except Exception as e:
                    log.error(f"Problem loading buttons file {self._buttons_file} (see logs)")
                    log.exception(e)
        else:
            log.warning(f'Buttons file "{self._buttons_file}" not found, continuing...')


class PyTrainExitStatus(Mixins):
    QUIT = 0
    REBOOT = 11
    RESTART = 12
    SHUTDOWN = 13
    UPDATE = 14
    UPGRADE = 15


class PyTrainExitException(Exception):
    def __init__(self, reason: PyTrainExitStatus) -> None:
        super().__init__(f"PyTrain Exiting: {reason.name}")
        self.reason = reason


log = logging.getLogger(__name__)


def __getattr__(name: str):
    if name == "GpioHandler":
        from ..gpio.gpio_handler import GpioHandler

        return GpioHandler
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
