"""Layout panes reuse authoritative state, command routing, and the shared runtime."""

from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
from pytrain_ui.qt.layout_config import PANELS, panel_choices
from pytrain_ui.qt.layout_controller import LayoutController
from pytrain_ui.qt import layout_controller as module


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture
def layout(monkeypatch, application):
    states = {}
    store = Mock(get_all=lambda scope: [state for (kind, _), state in states.items() if kind == scope])
    monkeypatch.setattr(ComponentStateStore, "get", Mock(return_value=store))
    monkeypatch.setattr(
        ComponentStateStore, "get_state", lambda scope, address, create=False: states.get((scope, address))
    )
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    bundle = {
        name: Mock()
        for name in (
            "accessoryCatalogController",
            "switchOpsController",
            "routeOpsController",
            "managePyTrainController",
            "stateInfoController",
            "lcsConfigController",
            "cabController",
        )
    }
    bundle["accessoryCatalogController"].rows = []
    bundle["accessoryCatalogController"].operatingView.return_value = {}
    bundle["switchOpsController"].rows = []
    bundle["routeOpsController"].rows = []
    controller = LayoutController(
        bundle, tuple(PANELS), request_sender=lambda request, **kwargs: request.send(**kwargs)
    )
    yield controller, bundle, states
    controller.close()
    application.processEvents()


def power_state(scope, address, on, *, deleted=False):
    return SimpleNamespace(
        scope=scope,
        tmcc_id=address,
        road_name=f"District {address}",
        name="",
        road_number="",
        is_deleted=deleted,
        is_power_district=True,
        is_user_defined=True,
        is_aux_on=on,
        aux1_state=on,
        aux2_state=None,
        aux_state=None,
    )


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Power Districts,Switches,Routes", ("power", "switches", "routes")),
        ("Track Power,Switches,Routes", ("power", "switches", "routes")),
        ("Motors,Accessories", ("motors", "accessories")),
        ("admin,admin", ("admin",)),
        ("Manage PyTrain", ("admin",)),
        ("PyTrain Administration", ("admin",)),
    ],
)
def test_panel_configuration_accepts_existing_names_and_preserves_order(value, expected):
    assert panel_choices(value) == expected


@pytest.mark.parametrize("value", ["", "unknown", "power,,routes"])
def test_invalid_panel_configuration_is_rejected(value):
    with pytest.raises(ValueError):
        panel_choices(value)


def test_base_name_is_read_from_synced_state_and_accents_match_panel(layout):
    controller, _, states = layout
    initial_name = controller.layoutName
    assert initial_name == "PyTrain"
    states[CommandScope.BASE, 0] = SimpleNamespace(base_name="My Layout")
    controller.applyStateChanges({StateChange(CommandScope.BASE, 0)})
    assert controller.layoutName == "My Layout"
    for key, (_, accent) in PANELS.items():
        controller.selectPanel(key)
        assert controller.accent == accent
    assert PANELS["motors"][1] == "#9fe9e2"
    assert {panel["key"]: panel["label"] for panel in controller.choices}["power"] == "Track Power"


@pytest.mark.parametrize("scope", [CommandScope.ACC, CommandScope.TRAIN])
@pytest.mark.parametrize("on", [False, True])
def test_power_districts_include_train_addresses_and_preserve_command_scope(layout, monkeypatch, scope, on):
    controller, _, states = layout
    state = power_state(scope, 7, on)
    states[scope, 7] = state
    controller.refresh()
    assert len(controller.rows) == 1
    row = controller.rows[0]
    assert row["scope"] == scope.name
    assert row["state"] == int(on)
    send = Mock()
    monkeypatch.setattr(module.CommandReq, "build", send)
    controller.activate(row["key"])
    if scope == CommandScope.TRAIN:
        command = TMCC2EngineCommandEnum.AUX2_OPTION_ONE if on else TMCC2EngineCommandEnum.AUX1_OPTION_ONE
    else:
        command = TMCC1AuxCommandEnum.AUX2_OPT_ONE if on else TMCC1AuxCommandEnum.AUX1_OPT_ONE
    send.assert_called_once_with(command, 7, scope=scope)
    send.return_value.send.assert_called_once_with(repeat=2)
    assert state.is_aux_on == on, "Sending a command must not fabricate state feedback"


def test_new_deleted_and_unknown_power_states_refresh_without_per_record_watchers(layout):
    controller, _, states = layout
    state = power_state(CommandScope.ACC, 3, False)
    state.aux1_state = None
    states[CommandScope.ACC, 3] = state
    controller.applyStateChanges({StateChange(CommandScope.ACC, 3)})
    assert controller.rows[0]["state"] == -1
    state.is_aux_on = True
    controller.applyStateChanges({StateChange(CommandScope.ACC, 3)})
    assert controller.rows[0]["state"] == 1
    state.is_deleted = True
    controller.applyStateChanges({StateChange(CommandScope.ACC, 3)})
    assert controller.rows == []


@pytest.mark.parametrize("user_defined", [False, True])
def test_power_tiles_use_the_existing_user_defined_flag_instead_of_generated_names(layout, user_defined):
    controller, _, states = layout
    state = power_state(CommandScope.ACC, 3, False)
    state.is_user_defined = user_defined
    state.road_name = "Power District"
    states[CommandScope.ACC, 3] = state
    controller.refresh()
    assert controller.rows[0]["inactive"] is (not user_defined)


@pytest.mark.parametrize("user_defined", [False, True])
def test_accessory_tiles_preserve_the_catalog_user_defined_flag(layout, user_defined):
    controller, bundle, _ = layout
    bundle["accessoryCatalogController"].rows = [
        dict(key="acc:8", kind="ASC2", primaryTmccId=8, roadName="ASC2", roadNumber="8", userDefined=user_defined)
    ]
    controller.selectPanel("accessories")
    assert controller.rows[0]["inactive"] is (not user_defined)


def test_sensor_tiles_reuse_the_catalog_summary_without_a_power_status(layout):
    controller, bundle, states = layout
    summary = "R → L: Crossing Gate · L → R: None"
    bundle["accessoryCatalogController"].rows = [
        dict(
            key="irda:50",
            kind="SENSOR",
            primaryTmccId=50,
            roadName="Upper Main West",
            roadNumber="0050",
            userDefined=True,
            stateSummary=summary,
        )
    ]
    states[CommandScope.ACC, 50] = power_state(CommandScope.ACC, 50, True)
    controller.selectPanel("accessories")
    row = controller.rows[0]
    assert row["stateSummary"] == summary
    assert row["showState"] is False
    assert row["state"] == -1


@pytest.mark.parametrize(
    "panel,scope,controller_name",
    [
        ("switches", CommandScope.SWITCH, "switchOpsController"),
        ("routes", CommandScope.ROUTE, "routeOpsController"),
    ],
)
def test_metadata_readbacks_refresh_operation_rows_before_updating_tiles(layout, panel, scope, controller_name):
    controller, bundle, _ = layout
    ops = bundle[controller_name]
    ops.rows = [{"tmccId": 1, "roadName": "Original name", "roadNumber": "0001", "stateText": "UNKNOWN"}]
    controller.selectPanel(panel)
    ops.applyStateChanges.side_effect = lambda _changes: ops.rows[0].update(roadName="Renamed Gantry")
    updates = {StateChange(scope, 1)}
    controller.applyStateChanges(updates)
    ops.applyStateChanges.assert_called_once_with(updates)
    assert controller.rows[0]["name"] == "Renamed Gantry"


@pytest.mark.parametrize(
    "scope,address,expected",
    [(CommandScope.SYNC, 99, True), (CommandScope.SYNC, 98, False), (CommandScope.BASE, 0, False)],
)
def test_sync_notifications_refresh_administration_only_for_the_sync_record(layout, scope, address, expected):
    controller, bundle, _ = layout
    admin = bundle["managePyTrainController"]
    controller.applyStateChanges({StateChange(scope, address)})
    assert admin.refresh.call_count == int(expected)


@pytest.mark.parametrize(
    "panel,scope,state_text,action",
    [
        ("switches", "SWITCH", "THRU", "OUT"),
        ("switches", "SWITCH", "OUT", "THRU"),
        ("routes", "ROUTE", "Aligned", "SET"),
        ("routes", "ROUTE", "Unset", "SET"),
    ],
)
def test_switches_toggle_and_routes_delegate_to_existing_operations(layout, panel, scope, state_text, action):
    controller, bundle, _ = layout
    ops = bundle["switchOpsController" if scope == "SWITCH" else "routeOpsController"]
    ops.rows = [{"tmccId": 4, "roadName": "Yard", "roadNumber": "4", "stateText": state_text}]
    controller.selectPanel(panel)
    controller.activate(controller.rows[0]["key"])
    ops.select.assert_called_once_with(4)
    ops.operate.assert_called_once_with(action)
    assert controller.target == {"scope": scope, "tmccId": 4}


def test_accessory_detail_uses_registry_view_and_releases_holds_on_navigation(layout):
    controller, bundle, _ = layout
    accessories = bundle["accessoryCatalogController"]
    accessories.descriptor.return_value = {"primaryTmccId": 40}
    accessories.operatingView.return_value = {
        "key": "loader",
        "operations": [{"key": "dispense", "imageSource": "smoke-fluid.png"}],
    }
    controller.openAccessory("loader")
    assert controller.detail["operations"][0]["imageSource"] == "smoke-fluid.png"
    assert controller.target == {"scope": "ACC", "tmccId": 40}
    controller.selectPanel("routes")
    accessories.releaseConfiguredHolds.assert_called_once_with("loader")
    assert controller.detail == {}
    assert controller.target == {"scope": "", "tmccId": 0}


def test_deleted_power_record_is_not_operated_from_a_stale_tile(layout, monkeypatch):
    controller, _, states = layout
    state = power_state(CommandScope.ACC, 8, True)
    states[CommandScope.ACC, 8] = state
    controller.refresh()
    state.is_deleted = True
    send = Mock()
    monkeypatch.setattr(module.CommandReq, "build", send)
    controller.activate(controller.rows[0]["key"])
    send.assert_not_called()


# The public command and its module retain their API spelling.
# noinspection SpellCheckingInspection
def test_pycontrols_entry_point_uses_one_runtime_and_supports_size_overrides(monkeypatch):
    from pytrain_ui.qt import pycontrols

    launch = Mock(return_value=0)
    monkeypatch.setitem(vars(pycontrols), "cab_main", launch)
    assert pycontrols.main(["-width", "1600", "-panels", "power,routes", "-panels", "motors"]) == 0
    launch.assert_called_once_with(
        [
            "-layout",
            "-width",
            "800",
            "-height",
            "480",
            "-width",
            "1600",
            "-panels",
            "power,routes",
            "-panels",
            "motors",
        ]
    )


def test_motor_feedback_updates_readings_without_rebuilding_board_model(layout):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.rows = [
        dict(key="acc:26", kind="AMC2", primaryTmccId=26, roadName="Wind turbine", roadNumber="26", stateSummary="On")
    ]
    catalog.operatingView.return_value = {"motors": [{"level": 60, "on": True}]}
    controller.selectPanel("motors")
    changed = Mock()
    controller.rowsChanged.connect(changed)
    revision = controller.detailsRevision
    catalog.rows[0]["stateSummary"] = "Off"
    catalog.operatingView.return_value = {"motors": [{"level": 60, "on": False}]}
    controller.refresh()
    changed.assert_not_called()
    assert controller.detailsRevision > revision
    assert controller.motorView("acc:26")["motors"][0] == {"level": 60, "on": False}


def test_roster_hold_releases_original_address_even_after_row_deletion(layout):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.rows = [dict(key="acc:8", kind="ASC2", primaryTmccId=8, roadName="Lights", roadNumber="8", uncoupler=False)]
    controller.selectPanel("accessories")
    controller.hold("acc:8", True)
    catalog.rows = []
    controller.refresh()
    controller.hold("acc:8", False)
    assert catalog.holdQuickAction.call_args_list == [call(8, True), call(8, False)]


def test_close_continues_cleanup_and_retains_failed_release_for_retry(layout, caplog):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.descriptor.return_value = {"primaryTmccId": 29}
    controller.openAccessory("loader")
    catalog.releaseConfiguredHolds.side_effect = RuntimeError("cannot release")
    controller.close()
    assert "continuing shutdown" in caplog.text
    catalog.releaseConfiguredHolds.side_effect = None
    controller.close()
    assert catalog.releaseConfiguredHolds.call_count == 2
    catalog.reload.reset_mock()
    controller.applyStateChanges({StateChange(CommandScope.ACC, 29)})
    catalog.reload.assert_not_called()


def test_motor_operation_publishes_selected_accessory_target(layout):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.descriptor.return_value = {"primaryTmccId": 26}
    callback = catalog.operated.connect.call_args.args[0]
    callback("acc:26", False)
    assert controller.target == {"scope": "ACC", "tmccId": 26}


@pytest.mark.parametrize(
    "options",
    [
        {"panels": []},
        {"panels": [()]},
        {"panels": [("unknown",)]},
        {"width": 0},
        {"height": 0},
        {"launch_id": 0},
        {"track_id": 100},
    ],
)
def test_invalid_run_layout_options_do_not_create_an_application(options, monkeypatch):
    from pytrain_ui.qt import app

    run = Mock()
    monkeypatch.setattr(app, "_run", run)
    with pytest.raises(ValueError):
        app.run_layout(**options)
    run.assert_not_called()


def test_layout_menu_is_alphabetical_without_changing_the_initial_panel(layout):
    controller, _, _ = layout
    assert controller.panel == "power"
    labels = [choice["label"] for choice in controller.choices]
    assert labels == sorted(labels, key=str.casefold)


@pytest.mark.parametrize("first_screen", ["Routes", "routes", "ROUTES", f" {'Routes'.swapcase()} "])
def test_first_screen_option_selects_the_first_pane_without_reordering_other_panes(monkeypatch, first_screen):
    from pytrain_ui.qt import app
    from pytrain_ui.qt.pycab import QtCabCli

    options = QtCabCli.command_parser().parse_args(["--layout", "--first-screen", first_screen])
    assert options.first_screen == "routes"
    run = Mock(return_value=0)
    monkeypatch.setattr(app, "_run", run)
    assert app.run_layout([("power", "routes"), ("motors", "accessories")], first_screen=options.first_screen) == 0
    assert run.call_args.kwargs["layout_panels"] == (("routes", "power"), ("motors", "accessories"))


@pytest.mark.parametrize("first_screen", ["unknown", "power,routes", "Motors"])
def test_invalid_first_screen_is_rejected_before_creating_qt(first_screen, monkeypatch):
    from pytrain_ui.qt import app

    run = Mock()
    monkeypatch.setattr(app, "_run", run)
    with pytest.raises(ValueError):
        app.run_layout([("power", "routes")], first_screen=first_screen)
    run.assert_not_called()


@pytest.mark.parametrize(
    "number,expected",
    [
        ("0015", "Yard #0015"),
        ("0000", "Yard #0000"),
        ("1", "Yard #0001"),
        ("12345", "Yard #12345"),
        ("", "Yard"),
        (" 0024 ", "Yard #0024"),
        ("NW12", "Yard #NW12"),
    ],
)
def test_object_labels_append_zero_filled_road_numbers_without_changing_identity(layout, number, expected):
    controller, _, _ = layout
    assert controller.objectLabel("Yard", number) == expected


@pytest.mark.parametrize(
    "operations,expected",
    [
        ([], -1),
        ([{"key": "dispense", "control": "latch", "state": "ON"}], -1),
        ([{"key": "power", "control": "momentary", "state": "ON"}], -1),
        ([{"key": "power", "control": "latch", "state": "UNKNOWN"}], -1),
        ([{"key": "power", "control": "latch", "state": "ON"}], 1),
        ([{"label": "Main Power", "control": "command_pair", "state": "OFF"}], 0),
        ([{"label": "POWER", "control": "command_toggle", "state": "ON"}], 1),
        (
            [
                {"key": "power", "control": "latch", "state": "ON"},
                {"label": "Power", "control": "latch", "state": "OFF"},
            ],
            -1,
        ),
    ],
)
def test_operating_roster_requires_one_explicit_power_control(layout, operations, expected):
    controller, bundle, states = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.rows = [
        {"key": "configured:station", "kind": "OPERATING", "primaryTmccId": 30, "roadName": "Station", "roadNumber": ""}
    ]
    catalog.operatingView.return_value = {"operations": operations}
    states[CommandScope.ACC, 30] = power_state(CommandScope.ACC, 30, True)
    controller.selectPanel("operating")
    row = controller.rows[0]
    assert row["state"] == expected
    assert row["showState"] is (expected >= 0)


@pytest.mark.parametrize("prefix", ["-", "--"])
def test_all_qt_startup_options_accept_single_dash_and_legacy_aliases(prefix):
    from pytrain_ui.qt.pycab import QtCabCli

    arguments = []
    values = {
        "layout": None,
        "panels": "Routes,Switches",
        "scale-by": "1.25",
        "columns": "2",
        "first-screen": "routes",
        "windowed": None,
        "launch-id": "40",
        "track-id": "16",
        "width": "480",
        "height": "800",
        "controller-profile": "/profiles/My Deck.json",
    }
    for flag, value in values.items():
        arguments.append(prefix + flag)
        if value is not None:
            arguments.append(value)
    parser = QtCabCli.command_parser()
    options = parser.parse_args(arguments)
    assert options.layout and options.windowed
    assert options.panels == [("routes", "switches")]
    assert options.scale_by == 1.25
    assert options.columns == 2
    assert options.first_screen == "routes"
    assert (options.launch_id, options.track_id) == (40, 16)
    assert (options.width, options.height) == (480, 800)
    assert options.controller_profile == "/profiles/My Deck.json"
    assert parser.parse_args([prefix + "deck"]).deck
    assert "-width WIDTH" in parser.format_help()


def test_layout_all_stop_uses_the_cab_background_delivery_path(layout, monkeypatch):
    controller, bundle, _states = layout
    send = Mock()
    monkeypatch.setattr(module.CommandReq, "send", send)
    controller.halt()
    bundle["cabController"].halt.assert_called_once_with()
    send.assert_not_called()


@pytest.mark.parametrize("kind", ["accessory_power", "train_power", "tmcc"])
def test_layout_delivery_and_close_do_not_wait_for_transport(layout, monkeypatch, kind):
    from threading import Event, get_ident

    controller, bundle, states = layout
    controller.close()
    address = 8
    scope = CommandScope.TRAIN if kind == "train_power" else CommandScope.ACC
    states[scope, address] = power_state(scope, address, False)
    if kind == "tmcc":
        bundle["accessoryCatalogController"].rows = [
            dict(key="tmcc:8", kind="TMCC", primaryTmccId=8, roadName="Lights", roadNumber="8", userDefined=True)
        ]
    entered, release, finished = Event(), Event(), Event()
    packets = []

    def send(request, **kwargs):
        packets.append((request, kwargs, get_ident()))
        entered.set()
        assert release.wait(2)
        finished.set()

    monkeypatch.setattr(module.CommandReq, "send", send)
    background = LayoutController(bundle, ("accessories",) if kind == "tmcc" else ("power",))
    try:
        background.activate(background.property("rows")[0]["key"])
        assert entered.wait(1)
        assert not finished.is_set()
        assert packets[0][0].scope == scope and packets[0][0].address == address
        assert packets[0][1] == ({} if kind == "tmcc" else {"repeat": 2})
        assert packets[0][2] != get_ident()
        background.back()
        background.close()
        assert not finished.is_set()
    finally:
        release.set()
        assert finished.wait(1)
        background.close()
