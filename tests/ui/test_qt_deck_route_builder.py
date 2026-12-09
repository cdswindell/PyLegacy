"""Route Builder controls edit the draft and retain their profile-defined ownership."""

import json
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from pytrain.gui.controller.steam_deck_input import DEFAULT_PROFILE, ControlProfile, DeckAction
from pytrain_ui.qt.deck import QtDeckInputRouter
from pytrain_ui.qt.deck_controls import build_controls_guide
from tests.ui.test_qt_deck import DECK_CHILD


@pytest.fixture
def editor_router():
    pane = SimpleNamespace(controls_visible=False, input_state={"routeBuilder": True}, edit_route=Mock())
    halt = Mock()
    router = QtDeckInputRouter(
        ControlProfile.load(),
        left=lambda: pane,
        right=lambda: pane,
        focused=lambda: pane,
        global_actions={"halt": halt},
    )
    return router, pane, halt


def test_editor_axes_latch_until_center_and_either_shoulder_reorders(editor_router):
    router, pane, _halt = editor_router
    for button, name in ((4, "rear_coupler"), (5, "front_coupler")):
        router.handle(DeckAction(name, "focused", 1, "pressed", button))
        for value in (1, 1, 0, -1, 0):
            router.handle(DeckAction("direction", "left", value, "changed"))
        router.handle(DeckAction(name, "focused", 0, "released", button))
    assert pane.edit_route.call_args_list == [call("move", 1), call("move", -1)] * 2
    pane.edit_route.reset_mock()
    for value in (1, 1, 0, -1):
        router.handle(DeckAction("direction", "right", value, "changed"))
    assert pane.edit_route.call_args_list == [call("select", 1), call("select", -1)]
    router.clear()
    router.handle(DeckAction("direction", "right", 1, "changed"))
    assert pane.edit_route.call_args_list[-1] == call("select", 1)


def test_editor_releases_keep_ownership_after_close_and_halt_remains_global(editor_router):
    router, pane, halt = editor_router
    action = DeckAction("reset", "focused", 1, "pressed", 2)
    assert router.ui_claims(action)
    router.handle(action)
    pane.edit_route.assert_called_once_with("close")
    pane.input_state["routeBuilder"] = False
    router.handle(DeckAction("reset", "focused", 0, "released", 2))
    pane.input_state["routeBuilder"] = True
    router.handle(DeckAction("halt", "global", 1, "pressed"))
    halt.assert_called_once()
    pane.edit_route.assert_called_once_with("close")


def test_route_builder_help_describes_custom_controls_and_opens_in_the_routes_category():
    data = json.loads(DEFAULT_PROFILE.read_text())
    data["ui"]["route_builder"]["out"] = ["button:16"]
    data["ui"]["route_builder"]["elements"] = ["action:throttle"]
    data["ui"]["route_builder"]["close"] = ["button:17"]
    guide = build_controls_guide(ControlProfile.from_dict(data), "Route Builder")
    routes = next(section for section in guide if section["id"] == "routes")
    group = routes["columns"][0]["groups"][0]
    assert group["title"] == "Route Builder"
    assert any(row["control"] == "R4" and "Out" in row["action"] for row in group["rows"])
    assert any(row["control"] == "L4" and row["action"] == "Close" for row in group["rows"])
    assert any("stick" in row["control"] and "reorder modifier" in row["action"] for row in group["rows"])


# Exercise real QML drafts, both panes, the configurable profile, and the Help context.
# noinspection SpellCheckingInspection
EDITOR_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
import os
applications = []
def factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            profile = deck._profile
            custom = bool(os.environ.get("CUSTOM_ROUTE_BINDINGS"))
            buttons = {"out":16,"thru":17,"toggle_out":18,"reorder_modifier":19,"close":3} if custom else {
                "out":3,"thru":0,"toggle_out":1,"reorder_modifier":4,"close":2}
            axis = "throttle" if custom else "direction"
            previous = "dpad_down" if custom else "dpad_left"
            following = "dpad_up" if custom else "dpad_right"
            def button(role, phase="pressed"):
                index = buttons[role]
                name = profile.buttons[index].action
                deck._router.handle(DeckAction(name,"focused",float(phase=="pressed"),phase,index))
            def tap(role):
                button(role)
                button(role,"released")
            def step(name):
                deck._router.handle(DeckAction(name,"focused",1,"pressed"))
                deck._router.handle(DeckAction(name,"focused",0,"released"))
            def stick(side,value):
                deck._router.handle(DeckAction(axis,side,value,"changed"))
            def ids(controller): return [row["tmccId"] for row in controller.routeComponents]
            for side in ("left","right"):
                deck.focusPane(side)
                pane = deck.left if side=="left" else deck.right
                other = deck.right if side=="left" else deck.left
                other.evaluate('window.changeScope("ENGINE",false); window.engineCatalogVisible=false')
                pane.evaluate('window.navigateFromMenu("Route Builder")')
                wait_until(lambda: pane.input_state.get("routeBuilder"))
                controller = pane.controllers["routeOpsController"]
                for address in range(1,8):
                    assert not controller.addRouteComponent("SWITCH",address)
                controller.selectRouteComponent(0)
                QTest.qWait(40)
                with patch.object(pane,"on_engine_command") as command, patch.object(pane.cab,"halt") as halt:
                    step(previous)
                    assert controller.routeComponentIndex==0
                    step(following)
                    assert controller.routeComponentIndex==1
                    step(previous)
                    stick(side,1)
                    assert controller.routeComponentIndex==1
                    stick(side,1)
                    assert controller.routeComponentIndex==1, "One movement per deflection"
                    stick(side,0)
                    stick(side,-1)
                    assert controller.routeComponentIndex==0
                    stick(side,0)
                    tap("out")
                    assert controller.routeComponents[0]["position"]=="OUT"
                    direction = controller.routeComponents[0]["turnoutDirection"]
                    tap("toggle_out")
                    assert controller.routeComponents[0]["turnoutDirection"]!=direction
                    tap("thru")
                    assert controller.routeComponents[0]["position"]=="THRU"
                    tap("toggle_out")
                    assert controller.routeComponents[0]["position"]=="THRU", "B must only flip an Out element"
                    original = ids(controller)
                    button("reorder_modifier")
                    step(following)
                    assert controller.routeComponentIndex==1 and ids(controller)==original, "D-pad only selects"
                    stick(side,1)
                    assert controller.routeComponentIndex==2
                    assert ids(controller)==[1,3,2,4,5,6,7]
                    stick(side,0)
                    stick(side,-1)
                    stick(side,0)
                    button("reorder_modifier","released")
                    assert ids(controller)==original
                    if not custom:
                        buttons["reorder_modifier"] = 5
                        button("reorder_modifier")
                        stick(side,-1)
                        stick(side,0)
                        button("reorder_modifier","released")
                        assert ids(controller)==[2,1,3,4,5,6,7]
                        buttons["reorder_modifier"] = 4
                    controller.selectRouteComponent(6)
                    step(following)
                    assert controller.routeComponentIndex==6
                    QTest.qWait(30)
                    pane.evaluate('routeOpsView.controllerEditRoute("select",0)')
                    QTest.qWait(30)
                    elements = next(item for item in pane.workspace.findChildren(QObject,"routeComponentList")
                                    if item.isVisible())
                    assert elements.property("contentX")>0, "Keep the selected tile in view"
                    deck._router.handle(DeckAction("halt","global",1,"pressed"))
                    halt.assert_called_once()
                    other_before = other.workspace.property("activeScope")
                    with patch.object(other,"on_engine_command") as other_command:
                        deck._router.handle(DeckAction("bell","right" if side=="left" else "left",1,"pressed",1))
                        other_command.assert_called_once()
                    assert other.workspace.property("activeScope")==other_before
                    deck.showControls()
                    assert deck.controlsContext=="Route Builder" and deck.controlsCategory=="routes"
                    deck.closeControls()
                    tap("close")
                    assert pane.evaluate('discardChanges.visible'), "Cancel must preserve the shared discard guard"
                    assert controller.routeBuilderOpen
                    pane.evaluate('discardChanges.close(); routeOpsView.discardRouteBuilder()')
                    assert not controller.routeBuilderOpen
                    command.assert_not_called()
            assert sender.call_count==0, "Draft navigation and editing must never deliver commands"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :].replace(
        'patch("pytrain.protocol.command_req.CommandReq.send"),',
        'patch("pytrain.protocol.command_req.CommandReq.send") as sender,',
    )
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("custom", [False, True])
def test_route_editor_uses_profile_bindings_and_preserves_both_panes(tmp_path, custom):
    data = json.loads(DEFAULT_PROFILE.read_text())
    if custom:
        data["ui"]["route_builder"] = {
            "element_previous": ["dpad:down"],
            "element_next": ["dpad:up"],
            "elements": ["action:throttle"],
            "out": ["button:16"],
            "thru": ["button:17"],
            "toggle_out": ["button:18"],
            "reorder_modifier": ["button:19"],
            "close": ["button:3"],
        }
    profile = tmp_path / "route-editor.json"
    profile.write_text(json.dumps(data))
    source = EDITOR_CHILD.replace("full_screen=False)", f"full_screen=False, controller_profile={str(profile)!r})")
    result = subprocess.run(
        [sys.executable, "-c", source],
        env=dict(
            os.environ,
            QT_QPA_PLATFORM="offscreen",
            QT_QUICK_BACKEND="software",
            CUSTOM_ROUTE_BINDINGS="1" if custom else "",
        ),
        capture_output=True,
        text=True,
        timeout=35,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
