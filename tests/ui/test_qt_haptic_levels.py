"""Discrete movement uses bounded gain without changing ordinary button clicks."""

from contextlib import nullcontext
import struct
from threading import Event
import time
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QSettings

from pytrain.gui.controller.steam_deck_input import ControlProfile, DeckAction, SteamDeckInputProvider
from pytrain_ui.qt import deck_haptics, haptic_output, haptic_protocol, haptics
from pytrain_ui.qt.deck import QtDeckInputRouter
from tests.ui.native_deck_support import run_native_program


def test_level_gain_is_monotonic_bounded_and_reaches_the_existing_button_peak():
    gains = [haptic_protocol.gain_for_level(level, 15) for level in range(16)]
    assert gains[0] == -15 and gains[-1] == deck_haptics.CLICK_GAIN_DB == 5
    assert len(set(gains)) == 16
    assert gains == sorted(gains)
    assert [haptic_protocol.gain_for_level(abs(value), 5) for value in (-5, -3, -1)] == [5, -3, -11]


@pytest.mark.parametrize(("level", "maximum"), [(-1, 15), (16, 15), (0, 0), (1, 256), (True, 5)])
def test_level_gain_rejects_invalid_ranges(level, maximum):
    with pytest.raises(ValueError, match="bounded integer range"):
        haptic_protocol.gain_for_level(level, maximum)


def test_level_requests_respect_preferences_support_suppression_and_a_per_pad_rate_cap(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = QSettings(str(tmp_path / "levels.ini"), QSettings.Format.IniFormat)
    output = SimpleNamespace(
        available=True, press=Mock(), press_gain=Mock(), close=Mock(), set_availability_callback=Mock()
    )
    now = [10.0]
    feedback = haptics.HapticFeedback(settings, output_factory=lambda: output, clock=lambda: now[0])
    try:
        feedback.pressLevel(0, 15, 0)
        feedback.pressLevel(1, 15, 0)
        feedback.pressLevel(15, 15, 1)
        assert output.press_gain.call_args_list == [call(-15, 0), call(5, 1)]
        now[0] += 0.06
        feedback.pressLevel(15, 15, 0)
        output.press_gain.assert_called_with(5, 0)
        feedback.press()
        output.press.assert_called_once_with()
        before = output.press_gain.call_count
        feedback.setEnabled(False)
        now[0] += 1
        feedback.pressLevel(5, 5)
        feedback.setEnabled(True)
        with feedback.suppressed():
            feedback.pressLevel(5, 5)
        feedback.pressLevel(6, 5)
        feedback.pressLevel(5, 5, 3)
        assert output.press_gain.call_count == before
        output.available = False
        output.set_availability_callback.call_args.args[0]()
        app.processEvents()
        assert not feedback.available
        feedback.pressLevel(5, 5)
        assert output.press_gain.call_count == before
    finally:
        feedback.close()
        app.processEvents()


@pytest.mark.parametrize(("gain", "selector"), [(-15, 0), (-3, 1), (5, 2)])
def test_native_level_click_changes_only_signed_gain_and_pad_selection(tmp_path, gain, selector):
    path = tmp_path / "device"
    path.touch()
    reports = []

    def ioctl(_fd, request, report):
        if request == deck_haptics.RAW_INFO_REQUEST:
            report[:] = struct.pack("=IHH", 3, deck_haptics.VENDOR_ID, deck_haptics.PRODUCT_ID)
        else:
            reports.append(bytes(report))

    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl)
    try:
        assert output.press(gain, selector)
        assert reports == [bytes((0, 0xEA, 13, selector, 2, 3, gain % 256)) + bytes(58)]
    finally:
        output.close()


@pytest.mark.parametrize("native_accepts", [True, False])
def test_output_helper_preserves_the_gain_and_pad_or_scales_fallback_without_repeating(monkeypatch, native_accepts):
    native = Mock(press=Mock(return_value=native_accepts))
    controller = Mock(press=Mock(return_value=True))
    monkeypatch.setattr(haptic_output.sys, "platform", "linux")
    monkeypatch.setenv("PYTRAIN_PLATFORM", "steamdeck")
    monkeypatch.setattr(deck_haptics, "DeckHaptics", Mock(return_value=native))
    monkeypatch.setattr(haptic_output, "ControllerHaptics", Mock(return_value=controller))

    def read(_stream, pending):
        pending.put((time.monotonic(), -7, 1))
        pending.put(None)

    monkeypatch.setattr(haptic_output, "read_presses", read)
    haptic_output.run(None)
    native.press.assert_called_once_with(-7, 1)
    if native_accepts:
        controller.press.assert_not_called()
    else:
        controller.press.assert_called_once_with(-7)


def test_background_output_forwards_both_pad_messages_without_waiting_on_the_gui(monkeypatch):
    received, stopped = Event(), Event()
    messages = []

    def write(payload):
        messages.append(haptic_protocol.REQUEST.unpack(payload))
        if len(messages) == 2:
            received.set()

    process = Mock(
        stdin=Mock(write=write), poll=Mock(return_value=None), wait=Mock(side_effect=lambda **_: stopped.set())
    )
    # The subprocess factory name must retain its public spelling.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(haptics.subprocess, "Popen", Mock(return_value=process))
    output = haptics.HapticOutput()
    try:
        output.press_gain(-11, 0)
        output.press_gain(5, 1)
        assert received.wait(1)
        assert [message[1:] for message in messages] == [(-11, 0), (5, 1)]
        assert all(0 <= time.monotonic() - message[0] < 1 for message in messages)
    finally:
        output.close()
        assert stopped.wait(1)


@pytest.mark.parametrize("side", [0, 1])
def test_provider_marks_physical_pad_changes_and_release_without_changing_action_identity(side):
    provider = SteamDeckInputProvider(ControlProfile.load(), pygame_module=SimpleNamespace())
    # These translation methods are the shared SDL/HID boundary; no device is opened.
    # noinspection PyProtectedMember
    changed = provider._touch_moved(side, 0, 0.5)[0]
    assert changed.touchpad == side
    assert changed == DeckAction(changed.name, changed.target, changed.value, changed.phase)
    # noinspection PyProtectedMember
    released = provider._touch_up(side, 0)[0]
    assert released.touchpad == side and released.value == 0


def test_trackpad_levels_acknowledge_only_distinct_accepted_physical_changes_on_both_sides():
    def pane(identity):
        return SimpleNamespace(
            input_state={},
            input_contexts=(),
            input_token=(identity, "ENGINE", False),
            catalog_visible=False,
            controls_visible=False,
            throttle_generation=identity,
            on_haptic_level=Mock(),
            on_engine_command=Mock(),
            input_operation=nullcontext,
        )

    left, right = pane(10), pane(20)
    router = QtDeckInputRouter(
        ControlProfile.load(), left=lambda: left, right=lambda: right, focused=lambda: left, global_actions={}
    )
    router.handle(DeckAction("quilling_horn", "left", 0.2, "changed", touchpad=0))
    left.on_haptic_level.assert_called_once_with(3, 15, 0)
    for _ in range(3):
        router.handle(DeckAction("quilling_horn", "left", 0.21, "changed", touchpad=0))
        router.tick(time.monotonic())
    assert left.on_haptic_level.call_count == 1
    router.handle(DeckAction("quilling_horn", "left", 0.8, "changed", touchpad=0))
    left.on_haptic_level.assert_called_with(12, 15, 0)
    router.handle(DeckAction("quilling_horn", "right", 1.0, "changed", touchpad=1))
    right.on_haptic_level.assert_called_once_with(15, 15, 1)
    before = left.on_haptic_level.call_count
    router.handle(DeckAction("quilling_horn", "left", 0.4, "changed"))
    assert left.on_haptic_level.call_count == before, "A trigger or joystick echo has no pad provenance"
    left.catalog_visible = True
    router.handle(DeckAction("quilling_horn", "left", 0.6, "changed", touchpad=0))
    assert left.on_haptic_level.call_count == before
    left.catalog_visible = False
    router.handle(DeckAction("quilling_horn", "left", 0.0, "changed", touchpad=0))
    assert left.on_haptic_level.call_count == before
    router.handle(DeckAction("quilling_horn", "left", 0.8, "changed", touchpad=0))
    assert left.on_haptic_level.call_count == before + 1


# Public Qt identifiers retain their exact spelling in this isolated pointer scenario.
# noinspection SpellCheckingInspection
SLIDER_LEVELS = r'''
import json
from pathlib import Path
from PySide6.QtCore import QObject, QPoint, Qt, QUrl, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
class Feedback(QObject):
    def __init__(self):
        super().__init__()
        self.calls = 0
        self.levels = []
    @Slot()
    def press(self): self.calls += 1
    @Slot(int,int)
    def pressLevel(self, level, maximum): self.levels.append((level, maximum))
feedback = Feedback()
engine = QQmlEngine()
engine.rootContext().setContextProperty("hapticFeedback", feedback)
component = QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: window
    width: 639; height: 800; visible: true
    property string mode: "discrete"
    function configureAnalog(direction) {
        operating.accessory = {key:"configured:levels",kind:"OPERATING",operations:[{
            key:"boom",label:"Boom",enabled:true,
            analogInput:{minimum:-5,maximum:5,neutral:0,springReturn:true,orientation:direction,repeat:100}
        }]}
    }
    QtObject {
        id: backend
        function sendAnalogOperation(key,operation,step) {}
        function tmccCommand(key,address,command,step) {}
        function releaseConfiguredHolds(key) {}
        function activateConfiguredOperation(key,operation,action) { return true }
    }
    VerticalCabControl {
        id: discrete; objectName: "discrete"
        visible: window.mode === "discrete"
        x: 30; y: 20; width: 120; height: 500; maximumValue: 15; value: 0
    }
    VerticalThrottle {
        id: relative; objectName: "relative"
        visible: window.mode === "relative"
        x: 30; y: 20; width: 160; height: 500
        minimumValue: -5; maximumValue: 5; scaleStep: 1; springReturn: true; value: 0
    }
    AccessoryOperatingView {
        id: operating
        visible: window.mode === "operating"
        anchors.fill: parent
        controlsOnly: true; controller: backend; infoController: null
    }
    StateValueDialog { id: editor }
    SpeedLimitDialog { id: limiter }
}
""", QUrl.fromLocalFile(str(Path("src/pytrain_ui/qt/qml/SliderLevels.qml").resolve())))
assert component.isReady(), [error.toString() for error in component.errors()]
window = component.create()
assert window is not None
QTest.qWait(60)
device = QTest.createTouchDevice()
def value(expression, target=None):
    scope = window if target is None else target
    query = QQmlExpression(QQmlEngine.contextForObject(scope), scope, expression)
    result = query.evaluate()
    assert not query.hasError(), query.error().toString()
    return result[0] if isinstance(result, tuple) else result
def named(name):
    pending = [window.contentItem()]
    while pending:
        item = pending.pop()
        if item.isVisible() and item.objectName() == name: return item
        pending.extend(item.childItems())
    raise AssertionError(name)
def event(action, position, touch):
    if touch: getattr(QTest.touchEvent(window, device),action)(0,position,window).commit()
    elif action == "move": QTest.mouseMove(window,position)
    else: getattr(QTest,"mouse"+action.title())(window,Qt.LeftButton,pos=position)
    QTest.qWait(20)
def destination(control, thumb, target):
    coordinates = json.loads(value(
        "(function(){var p=mapToItem(null," + str(thumb.x()+thumb.width()/2)
        + ",valueToY("+str(target)+")+"+str(thumb.height()/2)+");return JSON.stringify([p.x,p.y]);})()",
        control))
    return QPoint(round(coordinates[0]),round(coordinates[1]))

for width,height in ((720,1280),(639,800),(800,1280)):
    window.setWidth(width); window.setHeight(height)
    window.setProperty("mode","discrete")
    control = named("discrete")
    thumb = named("variableControlThumb")
    for maximum in (15,7):
        control.setProperty("maximumValue",maximum)
        for touch in (False,True):
            control.setProperty("value",0)
            QTest.qWait(20)
            before = feedback.calls
            position = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
            event("press",position,touch)
            assert feedback.calls == before
            end = destination(control,thumb,2)
            event("move",end,touch)
            assert feedback.calls == before + 1
            event("move",end+QPoint(0,1),touch)
            assert feedback.calls == before + 1, "Pixel movement within one step must be silent"
            end = destination(control,thumb,4)
            event("move",end,touch)
            assert feedback.calls == before + 2
            control.setProperty("value",3)
            assert feedback.calls == before + 2, "Incoming state is not user movement"
            control.setEnabled(False)
            event("release",end,touch)
            assert feedback.calls == before + 2, "Cancellation and release must not tick"
            control.setEnabled(True)
    window.setProperty("mode","relative")
    control = named("relative")
    thumb = named("throttleThumb")
    for touch in (False,True):
        for direction in (-1,1):
            control.setProperty("value",0)
            QTest.qWait(20)
            before = len(feedback.levels)
            position = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
            event("press",position,touch)
            for step in (1,3,5):
                end = destination(control,thumb,direction*step)
                event("move",end,touch)
            assert feedback.levels[before:] == [(1,5),(3,5),(5,5)], feedback.levels[before:]
            neutral = destination(control,thumb,0)
            event("move",neutral,touch)
            event("release",neutral,touch)
            assert len(feedback.levels) == before + 3, "Zero and release must be silent"
            control.setProperty("controllerActive",True)
            control.setProperty("value",4)
            control.setProperty("controllerActive",False)
            assert len(feedback.levels) == before + 3, "Joystick feedback must not echo through the slider"
    window.setProperty("mode","operating")
    for direction in ("horizontal","vertical"):
        value("window.configureAnalog('"+direction+"')")
        QTest.qWait(30)
        slider = named("accessoryAnalogSlider-boom")
        handle = slider.property("handle")
        for touch in (False,True):
            before = len(feedback.levels)
            position = handle.mapToScene(handle.boundingRect().center()).toPoint()
            event("press",position,touch)
            for step in (1,3,5):
                coordinates = json.loads(value(
                    "(function(){var f=("+str(step)+"-from)/(to-from);"
                    "var x=orientation===Qt.Horizontal?leftPadding+f*(availableWidth-handle.width)"
                    "+handle.width/2:width/2;"
                    "var y=orientation===Qt.Vertical?topPadding+(1-f)*(availableHeight-handle.height)"
                    "+handle.height/2:height/2;var p=mapToItem(null,x,y);return JSON.stringify([p.x,p.y]);})()",
                    slider))
                end = QPoint(round(coordinates[0]),round(coordinates[1]))
                event("move",end,touch)
            assert feedback.levels[before:] == [(1,5),(3,5),(5,5)], (direction,feedback.levels[before:])
            event("release",end,touch)
            value("operating.controllerMoveAnalog(3);operating.controllerMoveAnalog(0)")
            assert len(feedback.levels) == before + 3
    for kind,initial,steps in (("Mom",3,(4,6)),("Brake",2,(4,6)),
                               ("Effort",12,(16,24)),("RPM",2,(4,6)),("Speed Lim",10,(15,25))):
        for touch in (False,True):
            before = feedback.calls
            if kind == "Speed Lim":
                value("limiter.openFor(10,31,'ENGINE 10',31)")
            else:
                value("editor.openFor('"+kind+"',true,"+str(initial)+",'ENGINE 10',3)")
            QTest.qWait(40)
            slider = named("speedLimitSlider" if kind == "Speed Lim" else "stateValueSlider")
            handle = slider.property("handle")
            assert value("handle.objectName === 'cabValueSliderHandle'",slider)
            assert value("background.objectName === 'cabValueSliderTrough'",slider)
            assert value("handle.width >= 96 && handle.height >= 64",slider)
            assert value("handle.children.some(item => item.objectName === 'cabValueSliderGrip')",slider)
            position = handle.mapToScene(handle.boundingRect().center()).toPoint()
            event("press",position,touch)
            assert feedback.calls == before
            for step in steps:
                coordinates = json.loads(value(
                    "(function(){var f=("+str(step)+"-from)/(to-from);"
                    "var p=mapToItem(null,leftPadding+f*(availableWidth-handle.width)+handle.width/2,height/2);"
                    "return JSON.stringify([p.x,p.y]);})()",slider))
                end = QPoint(round(coordinates[0]),round(coordinates[1]))
                event("move",end,touch)
            assert feedback.calls == before + 2, (kind,touch,feedback.calls-before)
            event("move",end+QPoint(0,1),touch)
            event("release",end,touch)
            assert feedback.calls == before + 2, "Same-step motion and release must be silent"
            assert slider.property("value") == steps[-1], "Absolute state controls must retain the selected value"
            if kind == "Speed Lim":
                assert value("limiter.entryText") == str(steps[-1])
            elif kind != "Mom":
                assert value("editor.draftValue") == steps[-1]
            slider.setProperty("value",initial)
            assert feedback.calls == before + 2, "Programmatic value changes must be silent"
            value("limiter.close()" if kind == "Speed Lim" else "editor.close()")

window.close()
print("SLIDER_LEVELS_OK")
'''


@pytest.mark.qt_gui
def test_discrete_and_relative_pointer_sliders_tick_only_on_user_step_changes():
    result = run_native_program(SLIDER_LEVELS, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SLIDER_LEVELS_OK" in result.stdout
    assert "TypeError:" not in result.stderr
    assert "ReferenceError:" not in result.stderr
