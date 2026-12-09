"""Captured editor transactions reject external metadata and record replacement."""

from copy import copy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import ComponentState, ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import RouteComponent
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import ops_controller as ops_module
from pytrain_ui.qt import state_info_controller as info_module
from pytrain_ui.qt.edit_baseline import CONFLICT_MESSAGE, REPLACED_MESSAGE
from pytrain_ui.qt.ops_controller import OpsController
from pytrain_ui.qt.state_info_controller import StateInfoController


@pytest.fixture
def editor_records(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    states = {
        scope: ComponentStateDict(scope)
        for scope in (
            CommandScope.ENGINE,
            CommandScope.TRAIN,
            CommandScope.ACC,
            CommandScope.SWITCH,
            CommandScope.ROUTE,
        )
    }
    for scope, records in states.items():
        for initial_address in (8, 9):
            state = records[initial_address]
            state.initialize(scope, initial_address)
            state.comp_data.road_name = "Original"
            state.comp_data.road_number = "0008"
            if scope == CommandScope.ROUTE:
                state.comp_data.components = [RouteComponent(8, 0), RouteComponent(9, 1)]

    def lookup(scope, address, create=False):
        return states[scope][address] if create else states[scope].get(address)

    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    monkeypatch.setattr(
        ComponentStateStore, "get", lambda: SimpleNamespace(get_all=lambda scope: list(states[scope].values()))
    )
    monkeypatch.setattr(CommandDispatcher, "get", lambda: Mock())
    monkeypatch.setattr(CommandDispatcher, "is_built", lambda: False)
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    for module in (info_module, ops_module):
        monkeypatch.setitem(vars(module), "occupants_of", lambda *_args, **_kwargs: [])
        monkeypatch.setitem(vars(module), "occupants", lambda **_kwargs: [])
    write = Mock()
    monkeypatch.setattr(BaseReq, "process_sync_reqs", write)
    return app, states, write


def finish_job(jobs):
    work, complete = jobs.pop(0)
    try:
        result = work()
    except ValueError as error:
        complete(None, error)
    else:
        complete(result, None)


def open_editor(scope, jobs):
    def submit(work, complete):
        jobs.append((work, complete))

    if scope in {CommandScope.SWITCH, CommandScope.ROUTE}:
        controller = OpsController(scope, action_submit=submit)
        if scope == CommandScope.SWITCH:
            controller.beginSwitchEdit(8)
        else:
            assert controller.openRouteBuilder(8) == ""
    else:
        controller = StateInfoController(action_submit=submit)
        controller.openFor(scope.name, 8, False, "TMCC" if scope == CommandScope.ACC else "")
    return controller


def save_editor(controller, scope):
    if scope == CommandScope.SWITCH:
        assert controller.saveSwitchIdentity(8, "My draft", "8") == ""
    elif scope == CommandScope.ROUTE:
        assert controller.saveRouteBuilder("My draft", "8") == ""
    elif scope == CommandScope.ACC:
        assert controller.saveAccessoryIdentity({"name": "My draft"})
    else:
        assert controller.edit("name", "My draft")


def conflicts(controller, scope):
    return (
        controller.editConflicts
        if scope in {CommandScope.SWITCH, CommandScope.ROUTE}
        else controller.property("model")["conflicts"]
    )


@pytest.mark.parametrize(
    "scope", [CommandScope.ENGINE, CommandScope.TRAIN, CommandScope.ACC, CommandScope.SWITCH, CommandScope.ROUTE]
)
@pytest.mark.parametrize("change", ["field", "replace", "delete"])
def test_queued_save_revalidates_metadata_and_identity_before_any_write(editor_records, scope, change):
    _app, states, write = editor_records
    jobs = []
    controller = open_editor(scope, jobs)
    errors = []
    if isinstance(controller, OpsController):
        controller.editFinished.connect(lambda _kind, _address, error: errors.append(error))
    else:
        controller.actionFinished.connect(lambda _kind, error: errors.append(error))
    try:
        save_editor(controller, scope)
        assert len(jobs) == 1
        original = states[scope][8]
        if change == "field":
            original.comp_data.road_name = "Other operator"
        elif change == "replace":
            replacement = ComponentStateDict(scope)[8]
            replacement.initialize(scope, 8)
            replacement.comp_data.road_name = "Original"
            replacement.comp_data.road_number = "0008"
            states[scope][8] = replacement
        else:
            del states[scope][8]
        finish_job(jobs)
        write.assert_not_called()
        assert errors == [CONFLICT_MESSAGE if change == "field" else REPLACED_MESSAGE]
        assert conflicts(controller, scope)["name"]
        assert ("record" in conflicts(controller, scope)) is (change != "field")
        if scope == CommandScope.ROUTE:
            assert isinstance(controller, OpsController)
            assert controller.routeBuilderOpen and controller.routeBuilderName == "My draft"
    finally:
        if isinstance(controller, OpsController):
            controller.close()
        else:
            controller.shutdown()


@pytest.mark.parametrize("components", [((9, 1), (8, 0)), ((8, 1), (9, 1)), ((8, 2), (9, 1)), ((8, 0),)])
def test_route_conflicts_include_component_order_action_orientation_and_removal(editor_records, components):
    _app, states, write = editor_records
    jobs = []
    controller = open_editor(CommandScope.ROUTE, jobs)
    assert isinstance(controller, OpsController)
    try:
        save_editor(controller, CommandScope.ROUTE)
        states[CommandScope.ROUTE][8].comp_data.components = [
            RouteComponent(address, flags) for address, flags in components
        ]
        finish_job(jobs)
        write.assert_not_called()
        assert controller.editConflicts == {"components": True}
        assert controller.routeBuilderOpen
    finally:
        controller.close()


def test_operating_updates_and_own_delayed_readback_do_not_conflict(editor_records):
    _app, states, write = editor_records
    jobs = []
    controller = open_editor(CommandScope.ENGINE, jobs)
    assert isinstance(controller, StateInfoController)
    try:
        state = states[CommandScope.ENGINE][8]
        vars(state).update(_speed=24, _smoke=3, _direction=True)
        controller.refresh(True)
        assert not controller.property("model")["conflicts"]
        save_editor(controller, CommandScope.ENGINE)
        finish_job(jobs)
        write.assert_called_once()
        assert not controller.property("model")["conflicts"], "An accepted save can await its own readback"
        state.comp_data.road_name = "My draft"
        controller.refresh(True)
        assert not controller.property("model")["conflicts"]
        state.comp_data.road_name = "Other operator"
        controller.refresh(True)
        assert controller.property("model")["conflicts"] == {"name": True}
        controller.reloadEdit()
        assert not controller.property("model")["conflicts"]
    finally:
        controller.shutdown()


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.ACC, CommandScope.SWITCH, CommandScope.ROUTE])
def test_replacement_during_request_building_is_rejected_before_delivery(editor_records, monkeypatch, scope):
    _app, states, write = editor_records
    jobs = []
    controller = open_editor(scope, jobs)
    module = ops_module if isinstance(controller, OpsController) else info_module
    original = states[scope][8]
    replacement = ComponentStateDict(scope)[8]
    replacement.initialize(scope, 8)
    replacement.comp_data.road_name = "Original"
    replacement.comp_data.road_number = "0008"
    errors = []
    if isinstance(controller, OpsController):
        controller.editFinished.connect(lambda _kind, _address, error: errors.append(error))
    else:
        controller.actionFinished.connect(lambda _kind, error: errors.append(error))
    try:
        if scope == CommandScope.ROUTE:
            build = ops_module.RouteDraft.build_requests

            def replace_route(draft, state, lookup):
                requests = build(draft, state, lookup)
                states[scope][8] = replacement
                return requests

            monkeypatch.setattr(ops_module.RouteDraft, "build_requests", replace_route)
        else:
            copy_data = copy

            def replace_record(data):
                detached = copy_data(data)
                states[scope][8] = replacement
                return detached

            monkeypatch.setitem(vars(module), "copy", replace_record)
        save_editor(controller, scope)
        finish_job(jobs)
        write.assert_not_called()
        assert errors == [REPLACED_MESSAGE]
        assert states[scope][8] is replacement and original is not replacement
    finally:
        if isinstance(controller, OpsController):
            controller.close()
        else:
            controller.shutdown()


def test_field_type_guard_runs_after_packet_preparation(editor_records, monkeypatch):
    _app, states, write = editor_records
    jobs = []
    controller = open_editor(CommandScope.ENGINE, jobs)
    assert isinstance(controller, StateInfoController)
    errors = []
    controller.actionFinished.connect(lambda _kind, error: errors.append(error))
    prepare = BaseReq.updates_to_reqs

    def replace_after_preparation(state, packages, **kwargs):
        requests = prepare(state, packages, **kwargs)
        replacement = ComponentStateDict(CommandScope.ENGINE)[8]
        replacement.initialize(CommandScope.ENGINE, 8)
        replacement.comp_data.road_name = "Original"
        states[CommandScope.ENGINE][8] = replacement
        return requests

    monkeypatch.setattr(BaseReq, "updates_to_reqs", replace_after_preparation)

    def deliver(requests, callback, *_args, **_kwargs):
        # The guard must throw before the real request's send can run.
        callback(requests[0])

    write.side_effect = deliver
    try:
        assert controller.edit("control", "2")
        finish_job(jobs)
        write.assert_called_once()
        assert errors == [REPLACED_MESSAGE]
    finally:
        controller.shutdown()


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.ACC, CommandScope.SWITCH])
def test_zero_number_save_accepts_empty_wire_readback(editor_records, scope):
    _app, states, _write = editor_records
    jobs = []
    controller = open_editor(scope, jobs)
    try:
        if isinstance(controller, OpsController):
            assert controller.saveSwitchIdentity(8, "Original", "0") == ""
        elif scope == CommandScope.ACC:
            assert controller.saveAccessoryIdentity({"number": "0"})
        else:
            assert controller.edit("number", "")
        finish_job(jobs)
        states[scope][8].comp_data.road_number = ""
        if isinstance(controller, OpsController):
            controller.reload()
        else:
            controller.refresh(True)
        assert not conflicts(controller, scope)
    finally:
        if isinstance(controller, OpsController):
            controller.close()
        else:
            controller.shutdown()


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.SWITCH, CommandScope.ROUTE])
def test_clear_revalidates_open_editor_before_deleting_modified_record(editor_records, monkeypatch, scope):
    app, states, _write = editor_records
    queued = []
    clear = Mock(return_value=True)
    monkeypatch.setattr(ComponentState, "clear", clear)
    if scope in {CommandScope.SWITCH, CommandScope.ROUTE}:
        controller = OpsController(scope, submit=queued.append)
        if scope == CommandScope.SWITCH:
            controller.beginSwitchEdit(8)
        else:
            controller.openRouteBuilder(8)
        assert controller.canClearRecord(8)
        assert controller.clearRecord(8) == ""
    else:
        controller = StateInfoController(submit=queued.append)
        controller.openFor(scope.name, 8, False)
        assert controller.property("model")["canClear"]
        controller.clear()
    try:
        assert len(queued) == 1
        states[scope][8].comp_data.road_name = "Other operator"
        queued.pop()()
        app.processEvents()
        clear.assert_not_called()
        assert conflicts(controller, scope)["name"]
        if isinstance(controller, OpsController):
            assert not controller.canClearRecord(8)
        else:
            assert not controller.property("model")["canClear"]
    finally:
        if isinstance(controller, OpsController):
            controller.close()
        else:
            controller.shutdown()
