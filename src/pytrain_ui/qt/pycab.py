"""Standalone Qt cab launcher using the existing PyTrain runtime lifecycle."""

from __future__ import annotations

import sys
from math import isfinite
from argparse import ArgumentParser, ArgumentTypeError

from pytrain.cli import CliBase
from pytrain.protocol.command_base import CommandBase
from pytrain.protocol.constants import DEFAULT_BAUDRATE, DEFAULT_PORT, CommandScope
from pytrain.utils.argument_parser import PyTrainArgumentParser
from pytrain.utils.ip_tools import find_base_address

from .app import run_cab


def _positive_dimension(value: str) -> int:
    dimension = int(value)
    if dimension <= 0:
        raise ArgumentTypeError("Window dimensions must be greater than zero")
    return dimension


def _positive_scale(value: str) -> float:
    scale = float(value)
    if not isfinite(scale) or scale <= 0:
        raise ArgumentTypeError("The control scale must be finite and positive")
    return scale


def _layout_panels(value: str) -> tuple[str, ...]:
    from .layout_config import panel_choices

    try:
        return panel_choices(value)
    except ValueError as exc:
        raise ArgumentTypeError(str(exc)) from exc


def _first_screen(value: str) -> str:
    from .layout_config import first_panel

    try:
        return first_panel(value)
    except ValueError as exc:
        raise ArgumentTypeError(str(exc)) from exc


class QtCabCommand(CommandBase):
    def __init__(self, cli: "QtCabCli") -> None:
        self._cli = cli
        base = cli.args.base
        if base == "" and not cli.args.client and not cli.args.server:
            base = find_base_address()
            if base is None:
                raise RuntimeError("pycab could not find a Lionel Base on the local network")

        CommandBase.__init__(
            self,
            None,
            None,
            1,
            scope=cli.scope,
            server=cli.args.server if "server" in cli.args else None,
            client=cli.args.client if "client" in cli.args else False,
            base=base,
            cache_sync=True,
            debug=getattr(cli.args, "debug", False),
            echo=getattr(cli.args, "echo", False),
            gui_admin_close=self._close_for_admin_action,
            gui_owns_admin_lifecycle=True,
        )
        self._command = self._build_command()

    def _close_for_admin_action(self) -> None:
        from PySide6.QtCore import QCoreApplication, QMetaObject, Qt

        self._sc.set()
        app = QCoreApplication.instance()
        if app is not None:
            QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)

    def send(
        self,
        repeat: int = None,
        delay: float = None,
        duration: float = None,
        interval: int = None,
        shutdown: bool = False,
        baudrate: int = DEFAULT_BAUDRATE,
        port: str = DEFAULT_PORT,
        server: str = None,
    ):
        try:
            self.wait_for_sync()
            if self.pytrain is not None and self.pytrain.admin_exit_requested:
                return 0
            options = getattr(self._cli, "args", None)
            if getattr(options, "layout", False) is True:
                from .app import run_layout

                return run_layout(
                    options.panels,
                    width=options.width,
                    height=options.height,
                    full_screen=False if options.windowed else None,
                    launch_id=options.launch_id,
                    track_id=options.track_id,
                    first_screen=options.first_screen,
                    scale_by=options.scale_by,
                    columns=options.columns,
                )
            row_height = getattr(options, "row_height", None)
            row_options = {"row_height": row_height} if isinstance(row_height, str) else {}
            if getattr(options, "deck", False) is True:
                from .app import run_deck

                return run_deck(
                    self._cli.scope,
                    self._cli.tmcc_id,
                    [],
                    width=options.width,
                    height=options.height,
                    controller_profile=options.controller_profile,
                    **row_options,
                )
            return run_cab(self._cli.scope, self._cli.tmcc_id, [], **row_options)
        finally:
            if self.pytrain is not None:
                watcher = getattr(self, "_sync_watcher", None)
                if watcher is not None:
                    watcher.shutdown()
                self.pytrain.shutdown()
                if self.pytrain.admin_exit_requested:
                    self.pytrain.perform_gui_admin_action()

    def _build_command(self) -> bytes | None:
        return None

    def _command_prefix(self) -> bytes | None:
        return None

    def _encode_address(self, command_op: int) -> bytes | None:
        return None


class QtCabCli(CliBase):
    @classmethod
    def command_parser(cls) -> ArgumentParser:
        parser = PyTrainArgumentParser(add_help=False)
        parser.add_argument(
            "tmcc_id",
            nargs="?",
            type=int,
            default=1,
            help="Initial engine or train TMCC ID (default: 1); target can be changed in the UI",
        )
        parser.add_argument(
            "-train",
            action="store_true",
            help="Start on a train instead of an engine",
        )
        parser.add_argument("-layout", "--layout", action="store_true", help="Open the layout control panels")
        parser.add_argument(
            "-panels",
            "--panels",
            action="append",
            type=_layout_panels,
            help="Comma-separated choices for one pane; repeat for more panes",
        )
        parser.add_argument(
            "-scale-by",
            "--scale-by",
            "-scale_by",
            type=_positive_scale,
            default=1.0,
            help="Roster and motor/light control scale (default: 1.0)",
        )
        parser.add_argument(
            "-columns",
            "--columns",
            type=int,
            choices=range(1, 5),
            help="Preferred tile columns (default: saved local choice)",
        )
        parser.add_argument(
            "-first-screen", "--first-screen", type=_first_screen, help="Initial panel in the first layout pane"
        )
        parser.add_argument(
            "-row-height",
            "--row-height",
            choices=("small", "medium", "large"),
            help="Acc, Switch, Route, and LCS module row height (default: saved local choice)",
        )
        parser.add_argument(
            "-windowed", "--windowed", action="store_true", help="Keep the layout window out of fullscreen"
        )
        parser.add_argument(
            "-launch-id", "--launch-id", type=int, choices=range(1, 100), default=39, help="Launch Pad engine address"
        )
        parser.add_argument(
            "-track-id", "--track-id", type=int, choices=range(1, 100), help="Optional Launch Pad track-power accessory"
        )
        parser.add_argument("-deck", "--deck", action="store_true", help="Open the two-pane Steam Deck Qt interface")
        parser.add_argument("-width", "--width", type=_positive_dimension, default=1280, help="Window width in pixels")
        parser.add_argument(
            "-height", "--height", type=_positive_dimension, default=800, help="Window height in pixels"
        )
        parser.add_argument(
            "-controller-profile", "--controller-profile", help="Steam Deck controller profile JSON file"
        )
        parser.add_argument("-debug", action="store_true", help="Enable debug logging")
        parser.add_argument("-echo", action="store_true", help="Echo received TMCC/PDI commands to console")
        parser = PyTrainArgumentParser("Qt cab options", parents=[parser, cls.cli_parser()], conflict_handler="resolve")
        parser.add_argument("-help", action="help", help="Show this help message and exit")
        parser.add_argument(
            "-base",
            nargs="?",
            const="",
            help="IP address of the Lionel Base 3 (discovered on the local network if omitted)",
        )
        return parser

    def __init__(self, arg_parser: ArgumentParser = None, cmd_line: list[str] = None, do_fire: bool = True) -> None:
        super().__init__(arg_parser, cmd_line, do_fire)
        if self._args.layout and self._args.deck:
            raise ValueError("-layout and -deck cannot be combined")
        self._scope = CommandScope.TRAIN if self._args.train else CommandScope.ENGINE
        self._tmcc_id = self._args.tmcc_id
        cmd = QtCabCommand(self)
        if self.do_fire:
            cmd.fire(baudrate=self._baudrate, port=self._port, server=self._server)
        self._command = cmd

    @property
    def scope(self) -> CommandScope:
        return self._scope

    @property
    def tmcc_id(self) -> int:
        return self._tmcc_id


def main(args: list[str] | None = None) -> int:
    if args is None:
        args = sys.argv[1:]
    try:
        QtCabCli(cmd_line=args)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        sys.exit(f"{__file__}: error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
