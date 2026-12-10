"""Exercise Set Address discovery timing through the real cab keypad."""

import os
import subprocess
import sys

import pytest


# Embedded Qt identifiers and protocol names retain their public API spelling.
# noinspection SpellCheckingInspection
DISCOVERY_CHILD = r"""
import sys
import traceback
from time import monotonic, sleep
from unittest.mock import Mock, patch

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_cab
from pytrain_ui.qt.state_info_controller import StateInfoController

store = ComponentStateStore.build()
mode = sys.argv[1]
failures = []


def report(address, complete=True):
    state = store.get_state(CommandScope.ENGINE, address)
    if state.comp_data is None:
        state.initialize(CommandScope.ENGINE, address)
    state.comp_data.road_name = "Discovered Locomotive" if address == 8 else "Initial Locomotive"
    state.comp_data.road_number = "0084" if address == 8 and complete else "0001" if address == 1 else ""
    state.comp_data.control_type = 2
    state.comp_data.engine_type = 1
    state.comp_data.sound_type = 3
    request = BaseReq(address, PdiCommand.BASE_MEMORY, scope=CommandScope.ENGINE,
                      data_bytes=state.comp_data.as_bytes())
    state.update(BaseReq(request.as_bytes))


report(1)
original_needs_record = StateInfoController.needsEngineRecord


def needs_record(controller, address):
    missing = original_needs_record(controller, address)
    if mode == "before_open" and address == 8 and missing:
        # The reply arrives after the roster decides a draft is needed but before it opens.
        report(8)
    return missing


def factory(argv):
    app = QGuiApplication(argv)

    def checks():
        try:
            window = next(surface for surface in app.allWindows() if surface.property("workspace") is not None)
            assert isinstance(window, QQuickWindow)
            workspace = window.property("workspace")
            context = QQmlEngine.contextForObject(workspace.childItems()[0])
            controller = context.contextProperty("stateInfoController")
            ready = []
            refreshes = []
            controller.recordReady.connect(lambda scope, address: ready.append((scope, address)))
            controller.refreshRequested.connect(lambda: refreshes.append(controller.model.get("tmccId")))

            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)

            def named(name):
                return next(item for item in descendants(window.contentItem()) if item.objectName() == name)

            def value(source, target=workspace):
                target_context = context if target is workspace else QQmlEngine.contextForObject(target)
                expression = QQmlExpression(target_context, target, source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0]

            def click(item):
                point = item.mapToScene(item.boundingRect().center()).toPoint()
                QTest.mouseClick(window, Qt.LeftButton, pos=point)

            def click_text(text):
                click(next(item for item in descendants(window.contentItem())
                           if item.isVisible() and item.property("text") == text
                           and item.metaObject().indexOfSignal("clicked()") >= 0))

            def wait_for(predicate):
                deadline = monotonic() + 2
                while not predicate() and monotonic() < deadline:
                    QGuiApplication.processEvents()
                    sleep(.002)
                assert predicate(), (mode, controller.model, ready)

            value('changeScope("ENGINE", true)')
            QTest.qWait(40)
            click_text("8")
            click(next(item for item in descendants(window.contentItem())
                       if item.isVisible() and item.objectName() == "tmccKeypadSetAddressButton"))

            if mode != "before_open":
                wait_for(lambda: workspace.property("stateInfoVisible"))
                assert workspace.property("stateInfoVisible")
                assert controller.model["creating"]
                wait_for(lambda: bool(controller.model.get("identity")))
                assert controller.model["identity"][0]["value"] == "Engine 8"
                if mode == "edited":
                    assert controller.edit("name", "My Locomotive")
                if mode == "editor_open":
                    field=named("stateInfoIdentity-control")
                    stable_until=monotonic()+.08
                    while monotonic()<stable_until:
                        QGuiApplication.processEvents()
                        sleep(.002)
                    click(field)
                    wait_for(lambda: value("controllerInfo.controllerChoiceVisible"))
                report(8, complete=False)
                wait_for(lambda: any(field["key"] == "control" and field["value"] == 2
                                     for field in controller.model.get("identity", [])))
                assert refreshes and all(address == 8 for address in refreshes)
                assert workspace.property("stateInfoVisible"), "Partial metadata must keep the creation panel open"
                fields = {field["key"]: field["value"] for field in controller.model["identity"]}
                assert fields["name"] == ("My Locomotive" if mode == "edited" else "Discovered Locomotive")
                assert fields["type"] == 1 and fields["sound"] == 3
                report(8)
                if mode == "edited":
                    wait_for(lambda: any(field["key"] == "number" and field["value"] == "0084"
                                         for field in controller.model.get("identity", [])))
                    assert workspace.property("stateInfoVisible") and controller.model["creating"]
                    assert controller.model["identity"][0]["value"] == "My Locomotive"
                    assert not ready
                    click(named("closeStateInfoButton"))
                    QTest.qWait(20)
                    click_text("Discard")
                elif mode == "editor_open":
                    wait_for(lambda: any(field["key"] == "number" and field["value"] == "0084"
                                         for field in controller.model.get("identity", [])))
                    assert workspace.property("stateInfoVisible") and not ready
                    QTest.keyClick(window, Qt.Key_Escape)

            wait_for(lambda: not workspace.property("stateInfoVisible"))
            if mode == "edited":
                assert workspace.property("engineCatalogVisible"), "Cancel returns to the roster that opened the draft"
                wait_for(lambda: not value("discardChanges.visible"))
                click_text("Cab")
                wait_for(lambda: not workspace.property("engineCatalogVisible"))
                assert context.contextProperty("cabController").tmccId == 1
            title = named("cabOperatingTitle")
            assert title.isVisible(), "The operating cab must always restore its header"
            assert title.property("title").strip()
            if mode == "edited":
                assert not ready
            else:
                assert ready == [("ENGINE", 8)], "Discovery must finish exactly once"
                wait_for(lambda: title.property("title") == "Discovered Locomotive  #84")
                assert title.property("title") == "Discovered Locomotive  #84"
            assert controller.model == {}, "Closing the creation panel must clear its draft model"
            controller.openFor("ENGINE", 9, True)
            assert not workspace.property("stateInfoVisible") and controller.model["creating"]
            assert title.isVisible(), "A hidden creation model must not hide the operating header"
            controller.close()
            print("ENGINE_DISCOVERY_OK")
        except Exception:
            failures.append(traceback.format_exc())
        finally:
            app.exit(1 if failures else 0)

    QTimer.singleShot(100, checks)
    QTimer.singleShot(6000, app.quit)
    return app


with (
    patch("PySide6.QtGui.QGuiApplication", side_effect=factory),
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch("pytrain_ui.qt.session.restore_engine", return_value=1),
    patch("pytrain_ui.qt.session.save_engine"),
    patch("pytrain.protocol.command_req.CommandReq.send"),
    patch.object(PdiReq, "send"),
    patch("pytrain.comm.comm_buffer.CommBuffer.build", return_value=Mock()),
    patch("pytrain.pdi.base_req.BaseReq.process_sync_reqs"),
    patch.object(StateInfoController, "needsEngineRecord", needs_record),
):
    result = run_cab(CommandScope.ENGINE, 1, [])
assert not failures, failures
assert result == 0, result
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["before_open", "after_open", "edited", "editor_open"])
def test_set_address_handles_identity_discovery_without_reentrant_navigation(mode):
    result = subprocess.run(
        [sys.executable, "-c", DISCOVERY_CHILD, mode],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ENGINE_DISCOVERY_OK" in result.stdout
    assert "RangeError" not in result.stderr, result.stderr
    assert "RecursionError" not in result.stderr, result.stderr
    assert "KeyError" not in result.stderr, result.stderr
