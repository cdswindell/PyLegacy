"""Deck Sensor Track actions keep their applied choice and use the available pane."""

import os
import subprocess
import sys

import pytest

from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD


# Native Qt/PDI names keep their required API spelling in this isolated scene.
# noinspection SpellCheckingInspection
SENSOR_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event, get_ident
from PySide6.QtQml import QQmlEngine
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.irda_req import IrdaReq

applications = []
def factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    release, started, finished = Event(), Event(), Event()
    def checks():
        window = next(w for w in app.allWindows() if w.isVisible())
        try:
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.left
            deck.focusPane("left")
            controller = pane.controllers["accessoryCatalogController"]
            for profile in ("pi", "pycab", "deck"):
                pane.workspace.setProperty("deckPane", profile == "deck")
                pane.workspace.setProperty("previewProfile", profile)
                pane.evaluate('window.changeScope("ACCESSORY",false); '
                              'window.activeAccessoryKey="irda:50";window.accessoryOperatingVisible=true')
                QTest.qWait(80)
                artwork = visual_named(pane.workspace,"accessoryArtwork")
                if profile != "deck":
                    wait_until(artwork.isVisible, "Sensor artwork must load on Pi and Mac")
                assert artwork.isVisible() is (profile != "deck"), profile
                choices = visual_named(pane.workspace,"sensorSequenceList")
                assert choices.property("spacing") == (3 if profile == "deck" else 14)
                choice = visual_named(pane.workspace,"sensorSequence-5")
                assert choice.height() == (52 if profile == "deck" else 60)
                if profile == "deck":
                    assert choices.property("contentHeight") <= choices.height()+1, (
                        "All Sensor Track choices must fit", choices.property("contentHeight"), choices.height())
                    scroll_bar = visual_named(pane.workspace,"sensorSequenceScrollBar")
                    assert not scroll_bar.isVisible() and scroll_bar.property("gutterWidth") == 0
                pane.evaluate('window.openStateInfo("ACC",50,false,"SENSOR",true)')
                QTest.qWait(80)
                info = pane.workspace.findChild(QObject,"accessoryDeviceStateInfo")
                assert info.isVisible()
                details = info.findChild(QObject,"stateInfoDetails")
                content = details.childItems()[0]
                if profile == "deck":
                    assert abs(content.width()*content.scale()-details.width()) <= 1, (
                        "Sensor Info fields must fill the available width",
                        content.width(),content.scale(),details.width())
                    window.grabWindow().save("/private/tmp/deck-sensor-info.png")
                pane.evaluate('window.closeStateInfo()')
            pane.workspace.setProperty("deckPane",True)
            QTest.qWait(40)
            def press(name, button=None):
                deck._router.handle(DeckAction(name,"left",1.0,"pressed",button))
                deck._router.handle(DeckAction(name,"left",0.0,"released",button))
            def selected():
                return next(value for value in range(10)
                            if visual_named(pane.workspace,"sensorSequence-"+str(value)).property("selected"))
            def open_sensor():
                pane.evaluate('window.activeAccessoryKey="irda:50";window.accessoryOperatingVisible=true')
                QTest.qWait(30)
                assert selected() == 5
            with patch.object(controller,"setSensorSequence") as write:
                for cancel, button in (("reset",2),("dpad_left",None)):
                    open_sensor()
                    press("dpad_down")
                    assert selected() == 6
                    press(cancel,button)
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    assert not write.called, "Cancel must return without writing an option"
                    assert controller.operatingView("irda:50")["sequence"] == 5
                for confirm, button, steps, value in (
                    ("sequence_control",0,1,6),("dpad_right",None,2,7)
                ):
                    open_sensor()
                    for _ in range(steps):
                        press("dpad_down")
                    press(confirm,button)
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    assert write.call_args.args == ("irda:50",value)
                assert write.call_count == 2
                open_sensor()
                press("dpad_up")
                assert selected() == 4
                press("reset",2)
                assert not pane.workspace.property("accessoryOperatingVisible")
                assert write.call_count == 2, "Cancel must never undo a previously applied request"
                open_sensor()
                press("bell",1)
                assert not pane.workspace.property("accessoryOperatingVisible")
                assert write.call_count == 2
            threads = []
            def send(request, **_kwargs):
                if isinstance(request,IrdaReq):
                    threads.append(get_ident())
                    assert request.tmcc_id == 50 and request.sequence.value == 6
                    started.set()
                    release.wait(5)
                    finished.set()
            with patch.object(PdiReq,"send",send):
                for confirm,button in (("sequence_control",0),("dpad_right",None)):
                    open_sensor()
                    started.clear(); release.clear(); finished.clear()
                    press("dpad_down")
                    press(confirm,button)
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    wait_until(started.is_set)
                    assert not finished.is_set() and threads[-1] != get_ident()
                    assert not window.grabWindow().isNull()
                    release.set()
                    wait_until(finished.is_set)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            window.close()
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_deck_sensor_artwork_info_and_apply_cancel_back_remain_responsive():
    result = subprocess.run(
        [sys.executable, "-c", SENSOR_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
