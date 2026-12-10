"""Spring-return sliders must release and repaint independently of transport."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.ui.test_qt_deck import DECK_CHILD


# Exercise the shared control with delayed feedback and both pointer types.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
SPRING_RETURN_CHILD = r'''
from pathlib import Path
import sys
from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtTest import QTest
from PySide6.QtQuick import QQuickWindow

app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Window
import "."
Window {
    id: window
    width: 180; height: 500; visible: true
    property int feedback: 0
    VerticalThrottle {
        objectName: "slider"
        anchors.fill: parent
        minimumValue: -5; maximumValue: 5; scaleStep: 1
        springReturn: true
        smoothValueChanges: true
        value: window.feedback
    }
}
""", QUrl.fromLocalFile(str(Path(sys.argv[1]) / "spring_return_test.qml")))
assert component.isReady(), [error.toString() for error in component.errors()]
window = component.create()
assert isinstance(window, QQuickWindow)
QTest.qWait(60)
slider = window.contentItem().childItems()[0]
thumb = next(item for item in slider.childItems() if item.objectName() == "throttleThumb")
center_y = thumb.y()
touch = QTest.createTouchDevice()
for use_touch in (False, True):
    window.setProperty("feedback", 0)
    QTest.qWait(120)
    point = slider.mapToScene(QPointF(thumb.x() + thumb.width()/2, center_y + thumb.height()/2)).toPoint()
    end = point - QPoint(0, 150)
    if use_touch:
        QTest.touchEvent(window, touch).press(0, point, window).commit()
        QTest.touchEvent(window, touch).move(0, end, window).commit()
    else:
        QTest.mousePress(window, Qt.LeftButton, pos=point)
        QTest.mouseMove(window, end)
    QTest.qWait(30)
    assert slider.property("pendingValue") > 0 and thumb.y() < center_y - 40
    if use_touch:
        QTest.touchEvent(window, touch).release(0, end, window).commit()
    else:
        QTest.mouseRelease(window, Qt.LeftButton, pos=end)
    app.processEvents()
    assert abs(thumb.y() - center_y) < 1, "Release must center without a return animation or acknowledgment"
    window.setProperty("feedback", 4)
    app.processEvents()
    QTest.qWait(120)
    assert abs(thumb.y() - center_y) < 1, "Late relative-command feedback must not displace a released thumb"
    if use_touch:
        QTest.touchEvent(window, touch).press(0, point, window).commit()
        QTest.touchEvent(window, touch).move(0, end, window).commit()
    else:
        QTest.mousePress(window, Qt.LeftButton, pos=point)
        QTest.mouseMove(window, end)
    slider.setProperty("enabled", False)
    app.processEvents()
    assert abs(thumb.y() - center_y) < 1, "Cancellation must center while the pointer is still held"
    if use_touch:
        QTest.touchEvent(window, touch).release(0, end, window).commit()
    else:
        QTest.mouseRelease(window, Qt.LeftButton, pos=end)
    slider.setProperty("enabled", True)
window.close()
'''


# Use production controllers and send queues in the actual two-pane application.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
RELATIVE_DELIVERY_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event
from PySide6.QtCore import QPoint
from PySide6.QtQml import QQmlEngine
from pytrain.gui.accessories.accessory_gui_catalog import AccessoryGuiCatalog
from pytrain.gui.accessories.accessory_registry import AccessoryRegistry
from pytrain.gui.accessories.configured_accessory import ConfiguredAccessory, ConfiguredAccessorySet
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum, TMCC1EngineCommandEnum

registry = AccessoryRegistry.get()
registry.bootstrap()
configured = ConfiguredAccessory({"gui": "smoke", "tmcc_id": 29, "instance_id": "slider-test"},
                                 registry, AccessoryGuiCatalog())
store.get_state(CommandScope.ENGINE, 1).comp_data.control_type = 0


def visible_named(parent, name):
    if parent.objectName() == name and parent.isVisible():
        return parent
    for child in parent.childItems():
        found = visible_named(child, name)
        if found is not None:
            return found
    return None

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        unblock = Event()
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane, other = deck.left, deck.right
            pane.workspace.setProperty("deckPane", False)
            other.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
            touch = QTest.createTouchDevice()
            for profile in ("pi", "pycab", "deck"):
                pane.workspace.setProperty("previewProfile", profile)
                for key, tab, slider_name in (
                    ("acc:12", None, "tmccAccessoryThrottleSlider"),
                    ("configured:slider-test", "operatingAccTab", "tmccAccessoryThrottleSlider"),
                    ("configured:slider-test", "operatingControlsTab", "accessoryAnalogSlider-boom"),
                    (None, None, "targetSpeedThrottle"),
                ):
                    if key:
                        pane.evaluate('window.changeScope("ACCESSORY", false)')
                        pane.workspace.setProperty("activeAccessoryKey", key)
                        pane.workspace.setProperty("accessoryOperatingVisible", True)
                    else:
                        assert pane.cab.selectAddress("ENGINE", 1)
                        assert pane.cab.isCab1
                        pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                    QTest.qWait(50)
                    if tab:
                        button = visual_named(pane.workspace, tab)
                        point = button.mapToScene(button.boundingRect().center()).toPoint()
                        QTest.mouseClick(window, Qt.LeftButton, pos=point)
                        QTest.qWait(50)
                    slider = visible_named(pane.workspace, slider_name)
                    assert slider is not None and slider.isVisible(), (profile, key, tab)
                    is_operation = slider_name.startswith("accessoryAnalog")
                    thumb = slider.property("handle") if is_operation else visual_named(slider, "throttleThumb")
                    center = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
                    end = center + QPoint(75, 0) if is_operation else center - QPoint(0, 75)
                    for use_touch in (False, True):
                        started, expired, bell, neutral, drained = (Event() for _ in range(5))
                        unblock.clear()
                        deliveries = []
                        relative_commands = (TMCC1AuxCommandEnum.RELATIVE_SPEED, TMCC1EngineCommandEnum.RELATIVE_SPEED)
                        def send(request, **_kwargs):
                            deliveries.append(request)
                            if request.command in relative_commands:
                                if request.data and not started.is_set():
                                    started.set()
                                    if not unblock.wait(3):
                                        expired.set()
                                elif not request.data:
                                    neutral.set()
                            elif request.command == TMCC1AuxCommandEnum.NUMERIC and request.data == 9:
                                drained.set()
                            elif request.command == TMCC1EngineCommandEnum.RING_BELL:
                                bell.set()
                        with patch.object(CommandReq, "send", send):
                            if use_touch:
                                QTest.touchEvent(window, touch).press(0, center, window).commit()
                                QTest.touchEvent(window, touch).move(0, end, window).commit()
                            else:
                                QTest.mousePress(window, Qt.LeftButton, pos=center)
                                QTest.mouseMove(window, end)
                            wait_until(started.is_set)
                            assert not expired.is_set(), ("The slider must not wait for transport", profile, key, tab)
                            QTest.qWait(220)
                            if use_touch:
                                QTest.touchEvent(window, touch).release(0, end, window).commit()
                            else:
                                QTest.mouseRelease(window, Qt.LeftButton, pos=end)
                            app.processEvents()
                            after = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
                            assert (after - center).manhattanLength() <= 1, (
                                "Thumb must center immediately", profile, key, tab)
                            assert not expired.is_set() and not unblock.is_set()
                            other.cab.bell()
                            if key:
                                wait_until(bell.is_set,
                                           "The opposite cab must deliver during an accessory transport wait")
                            else:
                                assert not bell.is_set(), "Cab commands retain their shared delivery order"
                            # A rendered frame must complete before the held transport acknowledgment.
                            assert not window.grabWindow().isNull()
                            assert not expired.is_set()
                            if key:
                                pane.controllers["accessoryCatalogController"].tmccCommand(
                                    key, 12 if key == "acc:12" else 29, "NUMERIC", 9)
                            unblock.set()
                            wait_until(bell.is_set)
                            if key:
                                wait_until(drained.is_set)
                            assert not neutral.is_set(), "Relative gestures must never enqueue a neutral release packet"
                            count = len(deliveries)
                            QTest.qWait(220)
                            assert len(deliveries) == count, "Release must stop all repeat timers"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            unblock.set()
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :].replace(
        "    result = run_deck(",
        '    with patch.object(ConfiguredAccessorySet, "from_file", return_value=type("Configured", (), '
        '{"configured_all": lambda self: [configured]})()):\n        result = run_deck(',
    )
)


# The physical axis messages go through the production Qt router and QML controls.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
JOYSTICK_CHILD = (
    RELATIVE_DELIVERY_CHILD[: RELATIVE_DELIVERY_CHILD.index("def factory(argv):")]
    + r"""
from PySide6.QtCore import QMetaObject

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            requests = []
            with patch.object(CommandReq, "send", lambda request, **_kwargs: requests.append(request)):
                for side in ("left", "right"):
                    pane = getattr(deck, side)
                    deck.focusPane("right" if side == "left" else "left")
                    pane.evaluate('window.changeScope("ACCESSORY", false)')
                    pane.workspace.setProperty("activeAccessoryKey", "configured:slider-test")
                    pane.workspace.setProperty("accessoryOperatingVisible", True)
                    for tab, movement, other_axis, slider_name in (
                        ("operatingControlsTab", "direction", "throttle", "accessoryAnalogSlider-boom"),
                        ("operatingAccTab", "throttle", "direction", "tmccAccessoryThrottleSlider"),
                    ):
                        QTest.qWait(40)
                        button = visible_named(pane.workspace, tab)
                        assert QMetaObject.invokeMethod(button, "clicked", Qt.DirectConnection)
                        QTest.qWait(50)
                        slider = visible_named(pane.workspace, slider_name)
                        assert slider is not None
                        artwork = visible_named(pane.workspace, "accessoryArtwork")
                        back = visible_named(pane.workspace, "accessoryBackButton")
                        image_top = artwork.mapToScene(QPointF(0, 0)).y()
                        header_bottom = back.mapToScene(QPointF(0, back.height())).y()
                        assert image_top >= header_bottom + 6, "Step keys must preserve the header-to-image gap"
                        requests.clear()
                        deck._router.handle(DeckAction(movement, side, 0.6, "changed"))
                        wait_until(lambda: bool(requests))
                        assert slider.property("value") == 3
                        assert all(r.scope == CommandScope.ACC and r.address == 29 and r.data == 3 for r in requests)
                        QTest.qWait(230)
                        assert len(requests) >= 2, "The visible control must own held-stick repetition"
                        deck._router.handle(DeckAction(movement, side, 0.0, "changed"))
                        assert slider.property("value") == 0
                        QTest.qWait(50)
                        count = len(requests)
                        QTest.qWait(220)
                        assert len(requests) == count, "Stick release must stop repetition"
                        requests.clear()
                        for value in (0.9, 1.0, -0.9):
                            deck._router.handle(DeckAction(other_axis, side, value, "changed"))
                        QTest.qWait(50)
                        if tab == "operatingAccTab":
                            assert len(requests) == 1 and requests[0].command == TMCC1AuxCommandEnum.TOGGLE_DIRECTION
                            deck._router.handle(DeckAction(other_axis, side, 0.0, "changed"))
                            deck._router.handle(DeckAction(other_axis, side, -0.9, "changed"))
                            wait_until(lambda: len(requests) == 2)
                            assert all(r.command == TMCC1AuxCommandEnum.TOGGLE_DIRECTION for r in requests)
                        else:
                            assert not requests, "A horizontal boom without Dir must leave the unused axis inert"
                            for delta, label in ((-1, "←"), (1, "→")):
                                arrow = visible_named(pane.workspace, "accessoryAnalogStep" + str(delta) +
                                                      "-configured:slider-test/boom")
                                assert arrow is not None and arrow.property("text") == label
                                assert arrow.width() >= 44 and arrow.height() >= 44
                                point = arrow.mapToScene(arrow.boundingRect().center()).toPoint()
                                before = len(requests)
                                QTest.mouseClick(window, Qt.LeftButton, pos=point)
                                wait_until(lambda: len(requests) > before)
                                assert requests[-1].data == delta and slider.property("value") == 0
                            point = arrow.mapToScene(arrow.boundingRect().center()).toPoint()
                            before = len(requests)
                            QTest.mousePress(window, Qt.LeftButton, pos=point)
                            QTest.qWait(360)
                            assert len(requests) >= before + 3 and slider.property("value") > 0
                            QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                            assert slider.property("value") == 0
                        # Leaving the tab while held retires the old control without redirecting it.
                        deck._router.handle(DeckAction(movement, side, -0.8, "changed"))
                        QTest.qWait(30)
                        info = visible_named(pane.workspace, "operatingInfoTab")
                        assert QMetaObject.invokeMethod(info, "clicked", Qt.DirectConnection)
                        QTest.qWait(50)
                        count = len(requests)
                        deck._router.handle(DeckAction(movement, side, 1.0, "changed"))
                        QTest.qWait(220)
                        assert len(requests) == count, "Info must not operate a hidden boom"
                    pane.workspace.setProperty("accessoryOperatingVisible", False)
                    pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                    assert pane.cab.selectAddress("ENGINE", 1) and pane.cab.isCab1
                    QTest.qWait(40)
                    slider = visible_named(pane.workspace, "targetSpeedThrottle")
                    thumb = visible_named(slider, "throttleThumb")
                    center_y = thumb.y()
                    deck._router.handle(DeckAction("throttle", side, 0.6, "changed"))
                    app.processEvents()
                    assert pane.cab.relativeControllerThrottleActive and slider.property("value") == 3
                    assert thumb.y() < center_y - 20, "CAB-1 must display held joystick intent immediately"
                    deck._router.handle(DeckAction("throttle", side, 0.0, "changed"))
                    app.processEvents()
                    assert not pane.cab.relativeControllerThrottleActive and abs(thumb.y() - center_y) <= 1
                    # Capture the current subscription generation to simulate a late command echo.
                    # noinspection PyProtectedMember
                    generation = pane.cab._target_generation
                    pane.cab.relativeSpeedReceived.emit(generation, 3)
                    QTest.qWait(30)
                    assert abs(thumb.y() - center_y) <= 1, "A late CAB-1 echo must not displace the released thumb"
                    requests.clear()
                    # Recenter before beginning a new direction stroke.
                    deck._router.handle(DeckAction("direction", side, 0.0, "changed"))
                    for value in (0.9, 1.0, -0.9):
                        deck._router.handle(DeckAction("direction", side, value, "changed"))
                    wait_until(lambda: bool(requests))
                    assert len(requests) == 1 and requests[0].command == TMCC1EngineCommandEnum.TOGGLE_DIRECTION
                    deck._router.handle(DeckAction("direction", side, 0.0, "changed"))
                    deck._router.handle(DeckAction("direction", side, -0.9, "changed"))
                    wait_until(lambda: len(requests) == 2)
                    assert all(r.command == TMCC1EngineCommandEnum.TOGGLE_DIRECTION for r in requests)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + RELATIVE_DELIVERY_CHILD[RELATIVE_DELIVERY_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


# Audit every slider-backed delivery family in the actual application, including tile motors.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
SLIDER_AUDIT_CHILD = (
    RELATIVE_DELIVERY_CHILD[: RELATIVE_DELIVERY_CHILD.index("def factory(argv):")]
    + r"""
from threading import get_ident
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.pdi.base_req import BaseReq
from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReq

packet = PdiReq.from_bytes(bytes.fromhex("d1461a031a0000000202020303010100000000000000000075df"))
PdiStateStore().register_pdi_device(packet)
state = store.get_state(CommandScope.ACC, 26)
state.update(packet)
state.initialize(CommandScope.ACC, 26)
state.comp_data.road_name = "Slider audit motors"
store.get_state(CommandScope.ENGINE, 8).comp_data.control_type = 2

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        unblock = Event()
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.left
            gui_thread = get_ident()
            accessories = pane.controllers["accessoryCatalogController"]
            key = next(row["key"] for row in accessories.rows if row["kind"] == "AMC2")
            assert pane.cab.selectAddress("ENGINE", 8) and pane.cab.isLegacy
            cases = (
                ("engine throttle", lambda: pane.cab.setSpeed(7)),
                ("momentum", lambda: pane.cab.setMomentum(3)),
                ("train brake", lambda: pane.cab.setTrainBrake(4)),
                ("quilling horn", lambda: pane.cab.setQuillingHorn(8)),
                ("labor", lambda: pane.cab.setLabor(16)),
                ("RPM", lambda: pane.cab.setRpm(3)),
                ("speed limit", lambda: pane.cab.setSpeedLimit(24)),
                ("motor level", lambda: accessories.setAmc2Output(key, True, 1, 37)),
                ("light level", lambda: accessories.setAmc2Output(key, False, 2, 46)),
            )
            for name, activate in cases:
                started, expired, drained = (Event() for _ in range(3))
                unblock.clear()
                threads = []
                def send(_request, *_args, **_kwargs):
                    threads.append(get_ident())
                    if not started.is_set():
                        started.set()
                        if not unblock.wait(3): expired.set()
                    drained.set()
                with (
                    patch.object(CommandReq, "send", send),
                    patch.object(PdiReq, "send", send),
                    patch.object(RampSpeedReq, "send", send),
                    patch.object(BaseReq, "do_update_field", send),
                ):
                    activate()
                    wait_until(started.is_set, name + " did not deliver a command")
                    assert not expired.is_set(), name + " must return without waiting for transport"
                    pulse = []
                    QTimer.singleShot(0, lambda: pulse.append(True))
                    QTest.qWait(30)
                    assert pulse and not window.grabWindow().isNull()
                    assert not unblock.is_set() and not expired.is_set()
                    unblock.set()
                    wait_until(drained.is_set)
                    QTest.qWait(30)
                    assert threads and all(thread != gui_thread for thread in threads), name
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            unblock.set()
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + RELATIVE_DELIVERY_CHILD[RELATIVE_DELIVERY_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


# Repeat real provider polls and worker-thread echoes against a populated two-pane window.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
FEEDBACK_REENTRY_CHILD = (
    RELATIVE_DELIVERY_CHILD[: RELATIVE_DELIVERY_CHILD.index("def factory(argv):")]
    + r"""
from threading import get_ident
from types import SimpleNamespace
from PySide6.QtCore import QMetaObject
from pytrain.gui.controller.steam_deck_input import SteamDeckInputProvider

for address in range(1, 99):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.comp_data.road_name = "Feedback accessory " + str(address)

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane, other = deck.right, deck.left
            pane.evaluate('window.changeScope("ACCESSORY", false)')
            pane.workspace.setProperty("activeAccessoryKey", "configured:slider-test")
            pane.workspace.setProperty("accessoryOperatingVisible", True)
            other.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
            catalogs = [p.controllers["accessoryCatalogController"] for p in (pane, other)]
            gui_thread = get_ident()
            deliveries, roster_updates = [], []
            for catalog in catalogs:
                catalog.changed.connect(lambda: roster_updates.append(True))
            def send(request, **_kwargs):
                if request.scope == CommandScope.ACC:
                    store.get_state(CommandScope.ACC, request.address).update(request)
                    for _ in range(25):
                        for catalog in catalogs:
                            # Exercise the exact dispatcher callback used by incoming feedback.
                            # noinspection PyProtectedMember
                            catalog._accessory_command(request)
                deliveries.append((request, get_ident()))
            events = []
            pygame = SimpleNamespace(JOYAXISMOTION=1, JOYBUTTONDOWN=2, JOYBUTTONUP=3, JOYHATMOTION=6,
                                     JOYDEVICEADDED=4, JOYDEVICEREMOVED=5)
            pygame.event = SimpleNamespace(get=lambda: list(events))
            provider = SteamDeckInputProvider(deck._profile, pygame_module=pygame)
            touch = QTest.createTouchDevice()
            with (patch.object(CommandReq, "send", send),
                  patch.object(deck._provider, "poll", side_effect=provider.poll)):
                for tab, axis, name in (
                    ("operatingControlsTab", 3, "accessoryAnalogSlider-boom"),
                    ("operatingAccTab", 4, "tmccAccessoryThrottleSlider"),
                ):
                    button = visible_named(pane.workspace, tab)
                    assert QMetaObject.invokeMethod(button, "clicked", Qt.DirectConnection)
                    QTest.qWait(60)
                    slider = visible_named(pane.workspace, name)
                    assert slider is not None
                    assert slider.property("from" if axis == 3 else "minimumValue") == -5
                    assert slider.property("to" if axis == 3 else "maximumValue") == 5
                    if axis == 4:
                        throttle = visible_named(pane.workspace, "deckAccessoryThrottle")
                        buttons = [visible_named(throttle, name) for name in (
                            "accessoryDirectionButton", "accessoryRelativePlusButton", "accessoryRelativeMinusButton")]
                        previous_height = throttle.property("actionButtonHeight") * 0.85
                        for button, font_size in zip(buttons, (16, 26, 26)):
                            assert abs(button.height() - previous_height * 0.8) <= 1
                            assert button.property("font").pixelSize() == font_size
                        spacing = slider.parentItem().property("spacing")
                        above = slider.y() - buttons[1].y() - buttons[1].height()
                        below = buttons[2].y() - slider.y() - slider.height()
                        assert spacing <= above <= spacing + 1 and spacing <= below <= spacing + 1, (
                            "The trough must fill the space between the step keys, allowing pixel rounding",
                            above, below)
                    for raw in ((-1 if axis == 3 else 1), 0, (-1 if axis == 3 else 1),
                                0, (1 if axis == 3 else -1), (-1 if axis == 3 else 1), 0):
                        expected = round(raw * (5 if axis == 3 else -5))
                        before = len(deliveries)
                        events[:] = [SimpleNamespace(type=1, axis=axis, value=raw)]
                        deck.poll()
                        app.processEvents()
                        assert slider.property("value") == expected, (tab, raw, slider.property("value"))
                        # An unchanged native stick report arrives every poll while held.
                        for _ in range(20): deck.poll()
                        if raw:
                            wait_until(lambda: len(deliveries) > before)
                            sent = [r for r, _thread in deliveries[before:] if r.scope == CommandScope.ACC]
                            assert len(sent) == 1, "Unchanged polls must not add a second repeat stream"
                            assert sent[0].data == expected
                        QTest.qWait(30)
                        assert slider.property("value") == expected
                        assert not roster_updates, "Throttle feedback must never rebuild either roster"
                    if axis == 3:
                        handle = slider.property("handle")
                        start = handle.mapToScene(handle.boundingRect().center()).toPoint()
                        end = slider.mapToScene(QPointF(slider.width()-2, handle.y()+handle.height()/2)).toPoint()
                        QTest.touchEvent(window,touch).press(0,start,window).commit()
                        QTest.touchEvent(window,touch).move(0,end,window).commit()
                        QTest.qWait(140)
                        QTest.touchEvent(window,touch).release(0,end,window).commit()
                        app.processEvents()
                        assert slider.property("value") == 0 and not slider.property("pressed")
                        trough = visible_named(pane.workspace, "accessoryAnalogTrough-boom")
                        left = visible_named(pane.workspace, "accessoryAnalogStep-1-configured:slider-test/boom")
                        right = visible_named(pane.workspace, "accessoryAnalogStep1-configured:slider-test/boom")
                        left_gap = trough.mapToScene(QPointF(0,0)).x() - left.mapToScene(QPointF(left.width(),0)).x()
                        right_gap = (right.mapToScene(QPointF(0,0)).x()
                                     - trough.mapToScene(QPointF(trough.width(),0)).x())
                        assert 0 <= left_gap <= 16 and 0 <= right_gap <= 16, (left_gap,right_gap)
                    events.clear()
                    other.cab.bell()
                    wait_until(lambda: any(r.scope == CommandScope.ENGINE for r, _thread in deliveries))
                    assert not window.grabWindow().isNull(), "Both panes must repaint during feedback"
                    assert not roster_updates and all(thread != gui_thread for _r, thread in deliveries)
                    # Do not leave held controller state behind for the next tab.
                    pane.release()
                    QTest.qWait(30)
                pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                assert pane.cab.selectAddress("ENGINE", 1) and pane.cab.isCab1
                QTest.qWait(50)
                slider = visible_named(pane.workspace, "targetSpeedThrottle")
                assert slider.property("minimumValue") == -5 and slider.property("maximumValue") == 5
                for raw in (1, 0, 1, 0, 1, -1, 0):
                    events[:] = [SimpleNamespace(type=1, axis=4, value=raw)]
                    deck.poll()
                    app.processEvents()
                    assert slider.property("value") == -5 * raw, "CAB-1 must accept each repeated negative stroke"
                    QTest.qWait(110)
                    deck.poll()
                    assert slider.property("value") == -5 * raw
                assert not roster_updates
                relative = (TMCC1AuxCommandEnum.RELATIVE_SPEED, TMCC1EngineCommandEnum.RELATIVE_SPEED)
                assert not any(request.command in relative and request.data == 0 for request, _thread in deliveries), (
                    "Deck joystick recentering must stop repeats without sending a neutral speed packet")
                assert all(thread != gui_thread for _request, thread in deliveries)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + RELATIVE_DELIVERY_CHILD[RELATIVE_DELIVERY_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "source",
    [SPRING_RETURN_CHILD, RELATIVE_DELIVERY_CHILD, JOYSTICK_CHILD, SLIDER_AUDIT_CHILD, FEEDBACK_REENTRY_CHILD],
    ids=["spring-return", "transport", "joystick", "slider-audit", "feedback-reentry"],
)
def test_slider_release_joystick_routing_and_background_delivery(source: str) -> None:
    qml = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = subprocess.run(
        [sys.executable, "-c", source, str(qml)],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr
