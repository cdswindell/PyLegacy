"""Relative trough and step-key holds retain intent until real release."""

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program


# Exact Qt, QML, and protocol API names are required by this native fixture.
# noinspection SpellCheckingInspection
RELATIVE_HOLD_CHILD = (
    DECK_SETUP
    + r"""
from threading import Event
from PySide6.QtCore import QPoint
from PySide6.QtQml import QQmlEngine
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum

store.get_state(CommandScope.ENGINE, 1).comp_data.control_type = 0

def visible_named(item, name):
    if item.objectName() == name and item.isVisible():
        return item
    for child in item.childItems():
        result = visible_named(child, name)
        if result is not None:
            return result
    return None

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            device = QTest.createTouchDevice()
            requests = []
            drained = Event()
            def send(request, **_kwargs):
                if request.command == TMCC1EngineCommandEnum.RELATIVE_SPEED:
                    requests.append(request.data)
                elif request.command == TMCC1EngineCommandEnum.RING_BELL:
                    drained.set()
            with patch.object(CommandReq, "send", send):
                for target, pane in (("left", deck.left), ("right", deck.right)):
                    pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                    assert pane.cab.selectAddress("ENGINE", 1) and pane.cab.isCab1
                    QTest.qWait(80)
                    slider = visible_named(pane.workspace, "targetSpeedThrottle")
                    thumb = visible_named(slider, "throttleThumb")
                    center = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
                    def pointer(action, position, touch):
                        if touch:
                            sequence = QTest.touchEvent(window, device)
                            getattr(sequence, action)(0, position, window).commit()
                        else:
                            getattr(QTest, "mouse" + action.title())(window, Qt.LeftButton, pos=position)
                        app.processEvents()
                        QTest.qWait(15)
                    for touch, direction in ((False, 1), (True, -1)):
                        # Start on the trough, without first moving the thumb.
                        point = center + QPoint(0, -70 * direction)
                        requests.clear()
                        deck._router.handle(DeckAction("throttle", target, 1., "changed"))
                        deck._router.tick(monotonic())
                        QTest.qWait(120)
                        deck._router.tick(monotonic())
                        wait_until(lambda: 5 in requests)
                        # Drain requests accepted before pointer takeover before measuring it.
                        drained.clear()
                        pane.cab.bell()
                        wait_until(drained.is_set)
                        requests.clear()
                        pointer("press", point, touch)
                        expected = pane.cab.relativeThrottleSpeed
                        assert expected * direction > 0, "The trough press must select its own position"
                        for _ in range(8):
                            deck._router.handle(DeckAction("throttle", target, 0., "changed"))
                            deck._router.tick(monotonic())
                            QTest.qWait(150)
                            assert pane.cab.relativeThrottleSpeed == expected, (
                                "Neutral joystick polls must not replace a finger")
                        assert len(requests) >= 8 and all(speed == expected for speed in requests), (
                            target, touch, expected, requests)
                        pointer("release", point, touch)
                        assert pane.cab.relativeThrottleSpeed == 0
                        assert not pane.cab.relativeControllerThrottleActive
                        deck._router.tick(monotonic())
                        released_center = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
                        assert (released_center - center).manhattanLength() <= 1
                        QTest.qWait(80)
                        count = len(requests)
                        QTest.qWait(200)
                        assert len(requests) == count and 0 not in requests

                        key = visible_named(pane.workspace, "speedStepUp" if direction > 0 else "speedStepDown")
                        point = key.mapToScene(key.boundingRect().center()).toPoint()
                        for taps in (0, 1, 2):
                            key.cancelInteraction()
                            for _ in range(taps):
                                pointer("press", point, touch)
                                pointer("release", point, touch)
                            requests.clear()
                            pointer("press", point, touch)
                            QTest.qWait(220)
                            shifted = point + QPoint(15, 0)
                            if touch:
                                pointer("move", shifted, True)
                            else:
                                QTest.mouseMove(window, shifted)
                            QTest.qWait(1100)
                            expected = direction * (taps + 1)
                            assert key.property("pressed") and pane.cab.relativeThrottleSpeed == expected
                            assert slider.property("value") == expected
                            assert len(requests) >= 8 and requests[-1] == expected and 0 not in requests
                            pointer("release", shifted, touch)
                            assert pane.cab.relativeThrottleSpeed == 0
                            QTest.qWait(80)
                            count = len(requests)
                            QTest.qWait(200)
                            assert len(requests) == count and 0 not in requests
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_RUN
)


@pytest.mark.qt_gui
def test_cab1_trough_and_keys_keep_the_selected_rate_without_neutral_release_commands():
    result = run_native_program(RELATIVE_HOLD_CHILD, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert diagnostic not in result.stderr, result.stderr
