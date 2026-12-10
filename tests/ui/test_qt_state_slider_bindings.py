"""State-slider controls keep draft, submission, cancellation, and pane ownership."""

import json

import pytest

from pytrain.gui.controller.steam_deck_input import DEFAULT_PROFILE
from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program


# Embedded Qt/QML and SDL identifiers retain their exact framework spelling.
# noinspection SpellCheckingInspection
STATE_SLIDER_CHILD = (
    DECK_SETUP
    + r"""
from PySide6.QtQml import QQmlEngine

def factory(argv):
    app=QGuiApplication(argv)
    def checks():
        try:
            window=next(w for w in app.allWindows() if w.isVisible())
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            axis=sys.argv[2]
            save_button=int(sys.argv[3])
            views=[]
            def press(button):
                deck._router.handle(DeckAction("ui_control","focused",1,"pressed",button))
                deck._router.handle(DeckAction("ui_control","focused",0,"released",button))
            def move(side,amount,action=axis):
                deck._router.handle(DeckAction(action,side,amount,"changed"))
            for side,pane,opposite in (("left",deck.left,deck.right),("right",deck.right,deck.left)):
                deck.focusPane(side)
                pane.evaluate('window.changeScope("ENGINE",false);window.engineCatalogVisible=false')
                view=pane.evaluate("operatingCabView")
                views.append(view)
                editor=view.findChild(QObject,"stateValueDialog")
                limiter=view.findChild(QObject,"speedLimitDialog")
                for kind in ("Brake","Effort","RPM","Mom","Speed Lim"):
                    is_limit=kind=="Speed Lim"
                    panel=limiter if is_limit else editor
                    if is_limit:
                        panel.openFor(10,31,"ENGINE 1",31)
                    else:
                        panel.openFor(kind,True,3,"ENGINE 1",3)
                    wait_until(lambda: pane.input_state.get("stateSlider"))
                    slider=view.findChild(QObject,"speedLimitSlider" if is_limit else "stateValueSlider")
                    hits=[]
                    signal=panel.limitSubmitted if is_limit else panel.valueSubmitted
                    observer=lambda *args: hits.append(args)
                    signal.connect(observer)
                    original=slider.property("value")
                    other_before=opposite.cab.controllerThrottleSpeed
                    move(side,1)
                    assert slider.property("value")==original+1
                    wait_until(lambda: slider.property("value")>original+1, "Holding the stick must continue stepping")
                    move(side,0)
                    chosen=slider.property("value")
                    QTest.qWait(160)
                    assert slider.property("value")==chosen, "Neutral must retain the chosen absolute value"
                    assert opposite.cab.controllerThrottleSpeed==other_before, "The other pane must retain ownership"
                    assert not hits, "Joystick movement only changes the draft"
                    press(2)
                    assert not panel.property("visible") and not hits, "X cancels without applying the draft"
                    QTest.qWait(160)
                    assert slider.property("controllerDirection")==0, "Closing must stop the repeat timer"
                    if is_limit:
                        panel.openFor(10,31,"ENGINE 1",31)
                    else:
                        panel.openFor(kind,True,3,"ENGINE 1",3)
                    wait_until(lambda: pane.input_state.get("stateSlider"))
                    move(side,-1)
                    move(side,0)
                    chosen=slider.property("value")
                    if save_button!=0:
                        press(0)
                        assert panel.property("visible") and not hits
                    press(save_button)
                    if kind=="Mom":
                        assert panel.property("visible") and not hits, "A has no Set button on Momentum"
                        press(2)
                    else:
                        assert not panel.property("visible") and len(hits)==1, (
                            kind,side,panel.property("visible"),hits,pane.input_state)
                        assert hits[0][-1]==chosen
                    signal.disconnect(observer)
            # A second popup must capture input before the underlying state slider.
            deck.focusPane("left")
            pane=deck.left
            pane.evaluate('operatingCabView.editState("Brake")')
            editor=views[0].findChild(QObject,"stateValueDialog")
            slider=editor.findChild(QObject,"stateValueSlider")
            wait_until(lambda: pane.input_state.get("stateSlider"))
            original=slider.property("value")
            move("left",1)
            pane.evaluate('cabMenu.open()')
            QTest.qWait(40)
            original=slider.property("value")
            assert slider.property("controllerDirection")==0
            move("left",1)
            QTest.qWait(160)
            move("left",0)
            assert slider.property("value")==original, "A covered slider must not respond"
            pane.evaluate('cabMenu.close()')
            press(2)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_RUN.replace("full_screen=False", "full_screen=False, controller_profile=sys.argv[1]")
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("custom", [False, True])
def test_state_slider_axis_save_and_cancel_follow_the_profile_in_each_pane(tmp_path, custom):
    profile = json.loads(DEFAULT_PROFILE.read_text())
    axis, button = ("throttle", 3) if custom else ("direction", 0)
    profile["ui"]["state_slider"]["adjust"] = ["action:" + axis]
    profile["ui"]["popup"]["save"] = ["button:" + str(button)]
    path = tmp_path / "state-slider-controls.json"
    path.write_text(json.dumps(profile))
    result = run_native_program(STATE_SLIDER_CHILD, arguments=(str(path), axis, str(button)), timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Workspace input action"):
        assert diagnostic not in result.stderr, result.stderr
