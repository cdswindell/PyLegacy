"""Readonly Info capture and engine draft discovery never wait on Qt."""

import os
import subprocess
import sys
from threading import Event, Thread, get_ident
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain.gui.controller.lcs_device_registry import AMC2
from pytrain.gui.controller.lcs_id_map import LcsOccupant
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import state_info_controller as module
from pytrain_ui.qt.state_info_controller import StateInfoController
from pytrain_ui.qt.state_snapshot import detached_state
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD
from tests.ui.test_qt_record_transactions import records as records


def wait_for(app, predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        app.processEvents()
        sleep(0.002)
    assert predicate()


def test_component_snapshot_owns_nested_data_and_its_condition(records):
    _app, states = records
    state = states[CommandScope.ENGINE][8]
    view = detached_state(state)
    assert view is not state and view.synchronizer is not state.synchronizer
    assert view.comp_data is not state.comp_data
    view.comp_data.road_name = "Presentation copy"
    assert state.comp_data.road_name == "Test 8"
    train = ComponentStateDict(CommandScope.TRAIN)[41]
    train.initialize(CommandScope.TRAIN, 41)
    train.comp_data.consist_comps = [ConsistComponent(8, 1)]
    copied = detached_state(train)
    copied.comp_data.consist_comps.append(ConsistComponent(9, 10))
    assert [item.tmcc_id for item in train.comp_data.consist_comps] == [8]
    assert [item.tmcc_id for item in copied.comp_data.consist_comps] == [8, 9]


@pytest.mark.parametrize("scope,kind", [("ENGINE", ""), ("ACC", "TMCC")])
def test_background_info_publishes_same_model_as_inline_reader(records, scope, kind):
    app, _states = records
    inline = StateInfoController()
    background = StateInfoController(background_refresh=True)
    try:
        inline.openFor(scope, 8, False, kind)
        expected = dict(inline.property("model"))
        background.openFor(scope, 8, False, kind)
        wait_for(app, lambda: background.property("model") == expected)
        assert background.needsEngineRecord(8) is False
        assert background.needsEngineRecord(7) is True
        assert background.accessoryAddressStatus(8) == "existing"
    finally:
        inline.shutdown()
        background.shutdown()


@pytest.mark.parametrize("close_pending", [False, True])
def test_info_open_draft_discovery_and_close_do_not_wait_for_state_lock(records, monkeypatch, close_pending):
    app, states = records
    controller = StateInfoController(background_refresh=True)
    held, release, entered, finished = Event(), Event(), Event(), Event()
    threads = []
    original = module.detached_state
    ready = Mock()
    controller.recordReady.connect(ready)

    def capture(state):
        if state is states[CommandScope.ENGINE][8]:
            threads.append(get_ident())
            entered.set()
        result = original(state)
        if state is states[CommandScope.ENGINE][8]:
            finished.set()
        return result

    monkeypatch.setitem(vars(module), "detached_state", capture)

    def hold():
        with states[CommandScope.ENGINE][8].synchronizer:
            held.set()
            assert release.wait(2)

    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        controller.openFor("ENGINE", 8, True)
        wait_for(app, entered.is_set)
        assert controller.property("model")["status"] == "Loading…" and not finished.is_set()
        assert not controller.needsEngineRecord(8)
        assert controller.accessoryAddressStatus(8) == "existing"
        if close_pending:
            controller.shutdown()
            assert not finished.is_set()
            release.set()
            wait_for(app, finished.is_set)
            app.processEvents()
            assert controller.property("model") == {}
        else:
            controller.openFor("ENGINE", 9, False)
            release.set()
            wait_for(
                app,
                lambda: (
                    controller.property("model").get("tmccId") == 9
                    and bool(controller.property("model").get("identity"))
                ),
            )
        ready.assert_not_called()
        assert threads and all(thread != get_ident() for thread in threads)
    finally:
        release.set()
        holder.join(1)
        controller.shutdown()


def test_stale_read_cannot_overwrite_a_newer_engine_draft_edit(records, monkeypatch):
    app, _states = records
    controller = StateInfoController(background_refresh=True)
    entered, release, armed = Event(), Event(), Event()
    # Control the plain reader boundary; the QObject remains on its owner thread.
    # noinspection PyProtectedMember
    original = module._InfoReadContext.read

    def read(context):
        if armed.is_set() and not entered.is_set():
            entered.set()
            assert release.wait(2)
        return original(context)

    # noinspection PyProtectedMember
    monkeypatch.setattr(module._InfoReadContext, "read", read)
    try:
        controller.openFor("ENGINE", 7, True)
        wait_for(app, lambda: bool(controller.property("model").get("editable")))
        assert controller.edit("name", "First draft")
        armed.set()
        controller.refresh(False)
        wait_for(app, entered.is_set)
        assert controller.edit("name", "Newest draft")
        release.set()
        wait_for(app, lambda: controller.property("model").get("identity", [{}])[0].get("value") == "Newest draft")
        assert controller.property("model")["unsaved"] and controller.property("model")["creating"]
    finally:
        release.set()
        controller.shutdown()


def test_missing_accessory_identity_is_requested_once_per_view_outside_qt(records, monkeypatch):
    app, states = records
    state = states[CommandScope.ACC][8]
    state.comp_data.road_name = ""
    state.comp_data.road_number = ""
    calls = []
    monkeypatch.setattr(PdiReq, "send", lambda request: calls.append((request.tmcc_id, get_ident())))
    controller = StateInfoController(background_refresh=True)
    try:
        controller.openFor("ACC", 8, False, "TMCC")
        wait_for(app, lambda: len(calls) == 1 and controller.property("model").get("editable"))
        for _ in range(100):
            controller.refresh(False)
        deadline = monotonic() + 0.08
        while monotonic() < deadline:
            app.processEvents()
            sleep(0.002)
        assert len(calls) == 1 and calls[0][0] == 8 and calls[0][1] != get_ident()
    finally:
        controller.shutdown()


@pytest.mark.parametrize("clear_first", [False, True])
def test_clear_and_deletion_validation_never_lookup_live_state_on_qt(records, monkeypatch, clear_first):
    app, states = records
    state = states[CommandScope.ENGINE][8]
    controller = StateInfoController(background_refresh=True)
    cleared = Mock()
    controller.recordCleared.connect(cleared)
    entered, release = Event(), Event()
    owner = get_ident()
    lookup = ComponentStateStore.get_state

    def checked_lookup(scope, address, **kwargs):
        assert get_ident() != owner, "Info must resolve live records only in its worker"
        if scope == CommandScope.ENGINE and address == 8:
            entered.set()
            assert release.wait(2)
        return lookup(scope, address, **kwargs)

    def clear(**kwargs):
        assert kwargs == dict(notify=True, clear_db=True)
        states[CommandScope.ENGINE].pop(8)
        return True

    monkeypatch.setitem(vars(state), "clear", clear)
    try:
        controller.openFor("ENGINE", 8, False)
        wait_for(app, lambda: bool(controller.property("model").get("canClear")))
        monkeypatch.setattr(ComponentStateStore, "get_state", checked_lookup)
        if clear_first:
            controller.clear()
            assert controller.property("model")["busy"]
        else:
            states[CommandScope.ENGINE].pop(8)
            controller.receive_record_deletion(state)
        wait_for(app, entered.is_set)
        controller.close()
        assert not release.is_set()
        cleared.assert_not_called()
        release.set()
        wait_for(app, lambda: cleared.call_count == 1)
        controller.receive_record_deletion(state)
        app.processEvents()
        cleared.assert_called_once_with("ENGINE", 8)
    finally:
        release.set()
        controller.shutdown()


# Hold the real selected engine's state while opening and closing its Info page.
# noinspection SpellCheckingInspection
INFO_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event,Thread
from time import monotonic,sleep
from PySide6.QtQml import QQmlEngine
from pytrain_ui.qt import state_info_controller as info_module
applications=[]
def wait_until(predicate):
    deadline=monotonic()+3
    while not predicate() and monotonic()<deadline:
        QGuiApplication.processEvents()
        sleep(.002)
    assert predicate()
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    held,release,entered,finished=Event(),Event(),Event(),Event()
    def checks():
        window=next(w for w in app.allWindows() if w.isVisible())
        state=store.get_state(CommandScope.ENGINE,1)
        def hold():
            with state.synchronizer:
                held.set()
                assert release.wait(8)
        holder=Thread(target=hold,daemon=True)
        original=info_module.detached_state
        def capture(value):
            if value is state: entered.set()
            result=original(value)
            if value is state: finished.set()
            return result
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane=deck.left
            info=pane.controllers["stateInfoController"]
            with patch.object(info_module,"detached_state",capture):
                holder.start()
                assert held.wait(1)
                pane.evaluate('window.openStateInfo("ENGINE",1,false,"",false)')
                wait_until(entered.is_set)
                assert not finished.is_set()
                close=visual_named(pane.workspace,"closeStateInfoButton")
                assert close is not None and close.isVisible() and close.isEnabled()
                QTest.mouseClick(window,Qt.LeftButton,pos=close.mapToScene(close.boundingRect().center()).toPoint())
                assert not pane.workspace.property("stateInfoVisible") and info.model=={}
                other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                assert deck.right.workspace.property("activeScope")=="ROUTE"
                assert not window.grabWindow().isNull() and not finished.is_set()
                window.close()
                assert not finished.is_set()
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            holder.join(1)
            window.close()
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_real_info_open_close_and_other_pane_work_while_engine_state_is_locked():
    result = subprocess.run(
        [sys.executable, "-c", INFO_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


@pytest.mark.parametrize("kind", ["TMCC", "ASC2", "BPC2", "AMC2", "SENSOR"])
@pytest.mark.parametrize("stored_number,expected", [("", "0008"), ("0123", "0123"), ("0", "0000")])
def test_accessory_info_prefills_effective_number_without_saving_it(
    records, monkeypatch, kind, stored_number, expected
):
    app, states = records
    state = states[CommandScope.ACC][8]
    state.comp_data.road_number = stored_number
    if kind == "AMC2":
        occupant = LcsOccupant(8, AMC2, AMC2.modes[0], 1)
        monkeypatch.setitem(vars(module), "occupants_of", lambda *_args, **_kwargs: [occupant])
    elif kind == "SENSOR":
        states[CommandScope.IRDA] = ComponentStateDict(CommandScope.IRDA)
        assert states[CommandScope.IRDA][8] is not None
    written = Mock()
    monkeypatch.setattr(PdiReq, "send", Mock())
    monkeypatch.setattr(BaseReq, "process_sync_reqs", written)
    controller = StateInfoController()
    try:
        controller.openFor("ACC", 8, False, kind)
        wait_for(app, lambda: not controller.property("model")["busy"])
        identity = {field["key"]: field["value"] for field in controller.property("model")["identity"]}
        assert identity["number"] == expected
        assert controller.saveAccessoryIdentity({"name": "Updated title"})
        wait_for(app, lambda: not controller.property("model")["busy"])
        requests = written.call_args.args[0]
        assert len(requests) == 2, "A name-only save must contain one name write and its state"
        assert state.comp_data.road_number == stored_number, "A display fallback must not become stored metadata"
    finally:
        controller.shutdown()
