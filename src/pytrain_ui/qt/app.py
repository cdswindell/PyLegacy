"""Qt Quick application bootstrap for PyTrain."""

from __future__ import annotations

import logging
from math import isfinite
import signal
import sys
from importlib.resources import as_file, files


log = logging.getLogger(__name__)


def run_cab(scope, tmcc_id: int, args: list[str] | None = None, *, row_height: str | None = None) -> int:
    """Run the Qt cab for an already-initialized PyTrain runtime."""
    from pytrain.utils.host_info import is_steam_deck

    options = {} if row_height is None else {"row_height": row_height}
    if is_steam_deck():
        return run_deck(scope, tmcc_id, args, **options)
    return _run(scope, tmcc_id, args, **options)


def run_deck(
    scope,
    tmcc_id: int,
    args: list[str] | None = None,
    *,
    width: int = 1280,
    height: int = 800,
    controller_profile: str | None = None,
    full_screen: bool = True,
    row_height: str | None = None,
) -> int:
    """Run two independent cabs in one Steam Deck window and one Qt event loop."""
    if width <= 0 or height <= 0:
        raise ValueError("Steam Deck dimensions must be positive")
    options = {} if row_height is None else {"row_height": row_height}
    return _run(
        scope,
        tmcc_id,
        args,
        deck=True,
        width=width,
        height=height,
        controller_profile=controller_profile,
        full_screen=full_screen,
        **options,
    )


def run_layout(
    panels=None,
    *,
    width=800,
    height=480,
    full_screen=None,
    launch_id=39,
    track_id=None,
    first_screen=None,
    scale_by=1.0,
    columns=None,
):
    """Run independent layout panels in one Qt application and PyTrain runtime."""
    from pytrain.protocol.constants import CommandScope
    from .layout_config import PANELS, initial_panels

    if not isfinite(scale_by) or scale_by <= 0:
        raise ValueError("The control scale must be finite and positive")
    if columns is not None and not 1 <= columns <= 4:
        raise ValueError("The preferred column count must be between 1 and 4")
    panes = tuple([tuple(PANELS)] if panels is None else panels)
    if (
        width <= 0
        or height <= 0
        or not panes
        or any(not pane or any(key not in PANELS for key in pane) for pane in panes)
    ):
        raise ValueError("Invalid layout dimensions or panel configuration")
    panes = initial_panels(panes, first_screen)
    if not 1 <= launch_id <= 99 or track_id is not None and not 1 <= track_id <= 99:
        raise ValueError("Launch Pad and track addresses must be between 1 and 99")
    return _run(
        CommandScope.ENGINE,
        1,
        [],
        width=width,
        height=height,
        full_screen=full_screen,
        explicit_target=True,
        layout_panels=panes,
        layout_scale_by=scale_by,
        layout_columns=columns,
        launch_id=launch_id,
        track_id=track_id,
    )


def _run(
    scope,
    tmcc_id,
    args,
    *,
    deck=False,
    width=1280,
    height=800,
    controller_profile=None,
    full_screen=None,
    explicit_target=False,
    interface=None,
    layout_panels=None,
    layout_scale_by=1.0,
    layout_columns=None,
    launch_id=39,
    track_id=None,
    row_height=None,
) -> int:
    if row_height is not None and row_height not in ("small", "large"):
        raise ValueError("The row height must be small or large")
    try:
        from PySide6.QtCore import QTimer, QUrl
        from PySide6.QtGui import QGuiApplication, QIcon, QPixmap
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtQuickControls2 import QQuickStyle
        from shiboken6 import delete
    except ImportError as exc:
        raise SystemExit("The Qt UI is not installed. Install PyTrain with the 'qt-gui' extra.") from exc

    from pytrain.cli.pytrain import PyTrain
    from pytrain.pdi.pdi_listener import PdiDispatcher
    from pytrain.protocol.constants import CREATE_TOPIC, DELETE_TOPIC, CommandScope
    from pytrain.utils.host_info import HostInfo, is_linux, is_steam_deck

    from .accessory_controller import AccessoryCatalogController
    from .admin_controller import AdminController
    from .cab_controller import CabController
    from .catalog_controller import EngineCatalogController
    from .gamepad import QtCabInputSink, QtGamepadInput
    from .haptics import HapticFeedback
    from .lcs_controller import LcsConfigController
    from .network_monitor import NetworkMonitor
    from .ops_controller import OpsController
    from .selection_controller import SelectedEngineController
    from .session import DeckPaneSessionObserver, restore_deck_pane, restore_engine, save_engine
    from .state_change_bridge import QtStateChangeBridge
    from .state_info_controller import StateInfoController
    from .train_link_controller import TrainLinkController

    # PyTrain supplies custom backgrounds/content for its controls. The native macOS
    # style intentionally rejects those delegates, so use a customizable style on every
    # platform for deterministic rendering on macOS, Raspberry Pi, and Steam Deck.
    QQuickStyle.setStyle("Basic")

    argv = sys.argv if args is None else [sys.argv[0], *args]
    app = QGuiApplication(argv)
    app.setApplicationName("PyTrain")
    app.setOrganizationName("PyTrain")
    fullscreen = full_screen if full_screen is not None else is_linux() and (is_steam_deck() or HostInfo().is_pi)
    if layout_panels and fullscreen:
        screen = app.primaryScreen()
        if screen is not None:
            size = screen.size()
            width, height = size.width(), size.height()

    icon = QIcon()
    for size in ("small", "large"):
        artwork = files("pytrain.gui.images").joinpath(f"en-US_pycab_{size}.png")
        try:
            pixmap = QPixmap()
            if pixmap.loadFromData(artwork.read_bytes(), "PNG"):
                icon.addPixmap(pixmap)
        except OSError as exc:
            log.warning("Unable to load PyCab app icon: %s", exc)
    if not icon.isNull():
        app.setWindowIcon(icon)

    restored_id = None if explicit_target or layout_panels or deck else restore_engine()
    show_catalog = restored_id is None and not explicit_target
    if restored_id is not None:
        scope = CommandScope.ENGINE
        tmcc_id = restored_id

    scopes = {
        CommandScope.SWITCH,
        CommandScope.ROUTE,
        CommandScope.ENGINE,
        CommandScope.TRAIN,
        CommandScope.BASE,
        CommandScope.SYNC,
        CommandScope.ACC,
        CommandScope.IRDA,
    }
    if layout_panels:
        scopes.update({CommandScope.ACC, CommandScope.IRDA, CommandScope.BASE, CommandScope.SYNC})
    state_bridge = QtStateChangeBridge(scopes, app)
    engine = QQmlApplicationEngine()
    network = NetworkMonitor(app)
    haptics = HapticFeedback(parent=app, headless=app.platformName() in ("offscreen", "minimal"))
    engine.rootContext().setContextProperty("hapticFeedback", haptics)
    bundles = []
    from .command_sender import QueuedCommandSender

    from .emergency_stop import EmergencyStopController

    emergency_stop = EmergencyStopController(app)
    engine.rootContext().setContextProperty("emergencyStopController", emergency_stop)
    request_sender = QueuedCommandSender(coalesce_throttles=deck, delivery_group=emergency_stop.delivery_group)
    sides = (
        tuple(f"pane{index}" for index in range(len(layout_panels)))
        if layout_panels
        else ("left", "right")
        if deck
        else ("",)
    )
    tile_view = None
    if layout_panels:
        from .tile_view_preferences import TileViewPreferences

        tile_view = TileViewPreferences(parent=app)
        if layout_columns is not None:
            tile_view.setPreferredColumns(layout_columns)
    else:
        from .row_height_preferences import RowHeightPreferences

        row_preferences = RowHeightPreferences(parent=app)
        if row_height is not None:
            row_preferences.setPreferredSize(row_height)
        engine.rootContext().setContextProperty("rowHeightPreferences", row_preferences)
    catalog = None
    pane_sessions = {}
    for pane_index, side in enumerate(sides):
        session = restore_deck_pane(side) if deck and not explicit_target else None
        pane_sessions[side] = session
        pane_scope = session.cab_scope if session and session.cab_scope is not None else scope
        pane_id = session.tmcc_id if session and session.tmcc_id is not None else tmcc_id
        pane_catalog = session.show_catalog if session else show_catalog
        cab = CabController(
            pane_scope,
            pane_id,
            remember_initial=not pane_catalog,
            remembered_targets=session.targets if session else None,
            background_refresh=True,
            request_sender=request_sender.submit,
            throttle_canceler=request_sender.cancel_throttle if deck else None,
            throttle_pending=request_sender.throttle_pending if deck else None,
        )
        emergency_stop.stopped.connect(cab.cancelControllerThrottle)
        emergency_stop.stopped.connect(cab.cancelRelativeThrottle)
        state_bridge.changesReady.connect(cab.applyStateChanges)
        accessories = AccessoryCatalogController(
            command_sender=QueuedCommandSender(coalesce_throttles=False, delivery_group=emergency_stop.delivery_group),
            background_refresh=True,
        )
        if catalog is None:
            # Presentation data is shared; each workspace owns its filters and selection.
            # Capture after the first cab has established its initial state.
            catalog = EngineCatalogController(parent=app, background_refresh=True)
            state_bridge.changesReady.connect(catalog.applyStateChanges)
        selection = SelectedEngineController(cab, background_refresh=True)
        state_bridge.changesReady.connect(selection.applyTrainStateChanges)
        train_links = TrainLinkController(cab, background_refresh=True)
        state_bridge.changesReady.connect(train_links.applyStateChanges)
        switches = OpsController(CommandScope.SWITCH, request_sender=request_sender.submit, background_refresh=True)
        routes = OpsController(CommandScope.ROUTE, request_sender=request_sender.submit, background_refresh=True)
        if not layout_panels:
            state_bridge.changesReady.connect(switches.applyStateChanges)
            state_bridge.changesReady.connect(routes.applyStateChanges)
        lcs = LcsConfigController(
            command_sender=QueuedCommandSender(coalesce_throttles=False, delivery_group=emergency_stop.delivery_group),
            background_refresh=True,
        )
        state_bridge.changesReady.connect(lcs.applyStateChanges)
        admin = AdminController(network, state_bridge=state_bridge)
        admin.exitRequested.connect(app.quit)
        state_info = StateInfoController(background_refresh=True)
        catalog.catalogChanged.connect(state_info.refreshAvailability)
        accessories.changed.connect(state_info.refreshAvailability)
        state_bridge.changesReady.connect(state_info.applyStateChanges)
        bundle = {
            "cabController": cab,
            "managePyTrainController": admin,
            "stateInfoController": state_info,
            "accessoryCatalogController": accessories,
            "engineCatalogController": catalog,
            "selectedEngineController": selection,
            "trainLinkController": train_links,
            "switchOpsController": switches,
            "routeOpsController": routes,
            "lcsConfigController": lcs,
            "showCatalogAtStartup": pane_catalog,
        }
        if layout_panels:
            from .layout_controller import LayoutController

            layout = LayoutController(
                bundle,
                layout_panels[pane_index],
                launch_id,
                track_id,
                tile_view=tile_view,
                request_sender=request_sender.submit,
                background_refresh=True,
            )
            bundle["layoutController"] = layout
            state_bridge.changesReady.connect(layout.applyStateChanges)
        bundles.append(bundle)
        for name, controller in bundle.items():
            context_name = side + name[0].upper() + name[1:] if side else name
            engine.rootContext().setContextProperty(context_name, controller)
    engine.rootContext().setContextProperty("startFullscreen", fullscreen)
    gamepad = None if deck or layout_panels else QtGamepadInput(QtCabInputSink(cab), cab)
    if deck:
        from .deck import QtDeckController

        gamepad = QtDeckController(bundles[0], bundles[1], controller_profile, app)
        engine.rootContext().setContextProperty("deckController", gamepad)
        engine.rootContext().setContextProperty("deckWindowWidth", width)
        engine.rootContext().setContextProperty("deckWindowHeight", height)

    if gamepad is not None:
        emergency_stop.stopped.connect(gamepad.emergencyStop)

    if layout_panels:
        engine.rootContext().setContextProperty(
            "layoutPaneControllers", [bundle["layoutController"] for bundle in bundles]
        )
        engine.rootContext().setContextProperty("layoutScaleBy", layout_scale_by)
        engine.rootContext().setContextProperty("layoutWindowWidth", width)
        engine.rootContext().setContextProperty("layoutWindowHeight", height)

    def remember_current_engine() -> None:
        if not deck and not layout_panels and cab.scope == CommandScope.ENGINE.name:
            save_engine(cab.tmccId)

    if not deck and not layout_panels:
        cab.stateChanged.connect(remember_current_engine)

    qml = files("pytrain_ui.qt.qml").joinpath(
        "LayoutMain.qml" if layout_panels else "SteamDeckMain.qml" if deck else "Main.qml"
    )
    with as_file(qml) as qml_path:
        engine.load(QUrl.fromLocalFile(str(qml_path)))
    session_observers = []
    if deck and engine.rootObjects():
        window = engine.rootObjects()[0]
        for side, bundle in zip(sides, bundles):
            workspace = window.property(side + "Pane")
            session = pane_sessions[side]
            if session is not None:
                workspace.setProperty("activeScope", session.active_scope)
            session_observers.append(DeckPaneSessionObserver(side, bundle["cabController"], workspace, app))
        gamepad.attach(window)
    selection_observer = None
    if interface is not None and engine.rootObjects():
        from .startup_observer import StartupSelectionObserver

        window = engine.rootObjects()[0]
        if not deck:
            window.setProperty("width", width)
            window.setProperty("height", height)
        selection_observer = StartupSelectionObserver(window, interface, app)
        # Parent ownership keeps the observer alive throughout the event loop.
        selection_observer.publish()

    def process_python_signals() -> None:
        # Returning to Python lets pending SIGINT handlers run while Qt is idle.
        if interface is not None and interface.close_requested:
            app.quit()

    def interrupt(_signum, _frame) -> None:
        app.quit()

    signal_timer = QTimer(app)
    signal_timer.timeout.connect(process_python_signals)
    previous_sigint = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, interrupt)
    pdi_dispatcher = PdiDispatcher.get() if PdiDispatcher.is_built() else None
    try:
        if pdi_dispatcher is not None:
            for bundle in bundles:
                pdi_dispatcher.subscribe(bundle["stateInfoController"].receive_record_deletion, DELETE_TOPIC)
            pdi_dispatcher.subscribe(state_bridge.receiveRecordChange, CREATE_TOPIC)
        if not engine.rootObjects():
            return 1
        runtime = PyTrain.current(raise_exception=False)
        if runtime is not None and runtime.admin_exit_requested:
            return 0
        signal_timer.start(100)
        return app.exec()
    finally:
        signal_timer.stop()
        signal.signal(signal.SIGINT, previous_sigint)
        cleanup = [
            ("state-change bridge", state_bridge.close),
            ("network monitor", network.close),
            ("session preferences", remember_current_engine),
            ("button haptics", haptics.close),
            ("gamepad", gamepad.close if gamepad is not None else lambda: None),
            # Retire QML while its context controllers and application still exist.
            # Python frame teardown otherwise leaves their destruction order undefined.
            ("QML view", lambda: delete(engine)),
        ]
        for observer in session_observers:
            cleanup.insert(0, ("pane session preferences", observer.close))
        if selection_observer is not None:
            cleanup.insert(0, ("startup selection observer", selection_observer.close))
        for bundle in bundles:
            if layout_panels:
                cleanup.append(("layout", bundle["layoutController"].close))
            cleanup.extend(
                [
                    ("state information", bundle["stateInfoController"].shutdown),
                    ("LCS configuration", bundle["lcsConfigController"].close),
                    ("admin", bundle["managePyTrainController"].close),
                    ("accessories", bundle["accessoryCatalogController"].close),
                    ("routes", bundle["routeOpsController"].close),
                    ("switches", bundle["switchOpsController"].close),
                    ("train links", bundle["trainLinkController"].close),
                    ("selection", bundle["selectedEngineController"].close),
                    ("cab", bundle["cabController"].close),
                ]
            )
        if catalog is not None:
            cleanup.append(("catalog", catalog.close))
        if pdi_dispatcher is not None:
            cleanup.insert(
                0,
                (
                    "record creation notifications",
                    lambda: pdi_dispatcher.unsubscribe(state_bridge.receiveRecordChange, CREATE_TOPIC),
                ),
            )
            for bundle in bundles:
                callback = bundle["stateInfoController"].receive_record_deletion
                cleanup.insert(
                    0,
                    (
                        "record deletion notifications",
                        lambda callback=callback: pdi_dispatcher.unsubscribe(callback, DELETE_TOPIC),
                    ),
                )
        cleanup.append(("Qt command sender", request_sender.close))
        for name, close in cleanup:
            try:
                close()
            except Exception as exc:
                log.warning("Error closing Qt %s, continuing shutdown: %s", name, exc)


def main(args: list[str] | None = None) -> int:
    raise SystemExit("Use the pycab-qt launcher so PyTrain state is synchronized before the Qt UI starts.")


if __name__ == "__main__":
    raise SystemExit(main())
