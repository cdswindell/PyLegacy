"""Steam Deck profile routing for two independent Qt cab workspaces.

Only the toolkit-neutral profile/provider/router is shared with the older frontend.
No Tk application or accessory GUI classes are constructed here.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager, nullcontext
import logging
import time

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Property, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QMouseEvent
from PySide6.QtQml import QQmlEngine

from pytrain.gui.controller.control_labels import (
    action_label,
    action_note,
    axis_label,
    button_label,
    binding_context_sections,
    chord_label,
    touchpad_label,
)
from pytrain.gui.controller.steam_deck_input import (
    ControlProfile,
    DeckInputRouter,
    HORN_MAX_INTENSITY,
    QUILLING_HORN,
    SteamDeckInputProvider,
)
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.multibyte.multibyte_constants import TMCC2EffectsControl

from .deck_controls import build_controls_guide, guide_category, guide_heading, guide_shortcuts
from .workspace_input import WorkspaceInput

log = logging.getLogger(__name__)


class QtDeckPane:
    """Translate the existing semantic Deck bindings into Qt controllers."""

    smooth_throttle = True

    def __init__(self, controllers: dict) -> None:
        self.controllers = controllers
        self._input = WorkspaceInput()
        self._pending_speed = None
        self._committed_speed = None
        self._committed_at = 0.0
        self._committed_generation = None
        self._roster_scroll_pixels = 0
        self._held_relay = None
        self._slider_direction_latched = False
        self.host = None
        self._admin_press = None

    @property
    def cab(self):
        return self.controllers["cabController"]

    @property
    def workspace(self):
        return self._input.workspace

    @workspace.setter
    def workspace(self, value):
        self._input.attach(value)

    def input_operation(self):
        return self._input.operation()

    def evaluate(self, source):
        """Diagnostic compatibility only; production actions use the named API."""
        return self._input.inspect(source)

    def input_action(self, method, *arguments):
        return self._input.call(method, *arguments)

    @property
    def input_state(self):
        return self._input.state

    @property
    def input_token(self):
        state = self.input_state
        return (
            self.throttle_generation,
            state.get("scope"),
            state.get("blocked"),
            state.get("manage"),
            state.get("catalog"),
            state.get("accessory", {}).get("key") if not state.get("catalog") else None,
            state.get("accessoryAnalog", {}).get("identity"),
        )

    @property
    def popup_visible(self):
        return self.input_state.get("blocked", False)

    def close_popup(self):
        self.input_action("closePopup")

    def save_popup(self):
        self.input_action("savePopup")

    def back_popup(self):
        self.input_action("backPopup")

    @property
    def admin_visible(self):
        return self.input_state.get("manage", False)

    def on_admin_command(self, command, pressed):
        if not pressed:
            self._release_admin_press()
            return
        if not self.admin_visible or self.workspace is None or self._admin_press is not None:
            return
        button = self.workspace.findChild(QObject, "adminCommand-" + command)
        if button is None or not button.isVisible() or not button.isEnabled():
            return
        ancestor = button.parentItem()
        while ancestor is not None:
            if ancestor.property("contentY") is not None:
                center = button.mapToItem(ancestor, button.boundingRect().center()).y()
                maximum = max(0, ancestor.property("contentHeight") - ancestor.height())
                ancestor.setProperty(
                    "contentY", max(0, min(maximum, ancestor.property("contentY") + center - ancestor.height() / 2))
                )
            ancestor = ancestor.parentItem()
        point = button.mapToScene(button.boundingRect().center())
        self._admin_press = (self.workspace.window(), point)
        self._send_admin_press(QEvent.Type.MouseButtonPress)

    def _send_admin_press(self, event_type):
        window, point = self._admin_press
        buttons = Qt.MouseButton.LeftButton if event_type == QEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton
        event = QMouseEvent(
            event_type, point, point, Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier
        )
        context = QQmlEngine.contextForObject(window)
        feedback = context.contextProperty("hapticFeedback") if context is not None else None
        with feedback.suppressed() if feedback is not None else nullcontext():
            QCoreApplication.sendEvent(window, event)

    def _release_admin_press(self):
        if self._admin_press is not None:
            self._send_admin_press(QEvent.Type.MouseButtonRelease)
            self._admin_press = None

    @property
    def controls_visible(self):
        return self.host is not None and self.host.controlsVisible

    def close_controls(self):
        self.host.closeControls()

    def page_controls(self, forward):
        self.host.helpPageRequested.emit(1 if forward else -1)

    @property
    def chooser_visible(self):
        return self.input_state.get("chooser", False)

    def move_chooser(self, forward=True):
        self.input_action("moveChooser", 1 if forward else -1)

    def select_chooser(self):
        self.input_action("selectChooser")

    def cancel_chooser(self):
        self.input_action("cancelChooser")

    @property
    def lcs_config_visible(self):
        return self.input_state.get("lcs", False)

    def move_lcs_config(self, forward=True):
        self.input_action("moveLcs", 1 if forward else -1)

    def mark_lcs_config(self):
        self.input_action("markLcs")

    def revert_lcs_config(self):
        self.input_action("revertLcs")

    def advance_lcs_config(self):
        self.input_action("advanceLcs")

    def back_lcs_config(self):
        self.input_action("backLcs")

    def scroll_lcs_config(self, pixels):
        self.input_action("scrollLcs", int(pixels))

    @property
    def route_picker(self):
        return self if self.input_state.get("routePicker") else None

    def edit_route(self, action, delta=0):
        self.input_action("editRoute", action, int(delta))

    @property
    def pad_ready(self):
        return self.input_state.get("routePicker", False)

    def pad_step(self, delta):
        return self.input_action("moveRoutePicker", int(delta))

    def pad_add(self):
        self.input_action("addRoutePicker")

    def pad_clear(self):
        self.input_action("clearRoutePicker")

    def cancel(self):
        self.input_action("cancelRoutePicker")

    @property
    def catalog_visible(self):
        state = self.input_state
        return state.get("catalog", False) and not state.get("blocked", False)

    @property
    def catalog_context(self):
        state = self.input_state
        if state.get("scope") == "ACCESSORY":
            return "relay_catalog" if state.get("row", {}).get("kind") in {"ASC2", "BPC2"} else "accessory_catalog"
        return {"SWITCH": "switch_catalog", "ROUTE": "route_catalog"}.get(state.get("scope"), "catalog")

    @property
    def catalog_operates_selection(self):
        return self.catalog_visible and self.input_state.get("scope") in {"SWITCH", "ROUTE"}

    @property
    def trigger_commands_immediate(self):
        state = self.input_state
        return not state.get("blocked") and (
            state.get("scope") in {"SWITCH", "ROUTE"}
            or (not state.get("catalog") and state.get("accessory", {}).get("kind") in {"BPC2", "ASC2"})
        )

    @property
    def input_contexts(self):
        state = self.input_state
        if state.get("blocked"):
            return ("acc",)  # Claim command bindings while an editor/menu is active.
        scope = state.get("scope")
        if scope == "SWITCH":
            return ("switch",)
        if scope == "ROUTE":
            return ("route",)
        if scope == "ACCESSORY":
            accessory = state.get("accessory", {})
            kind = "TMCC" if accessory.get("sharedCommandAddress") else accessory.get("kind", "")
            return {
                "TMCC": ("acc_generic", "acc"),
                "ASC2": ("acc_asc2", "acc_bpc2", "acc"),
                "BPC2": ("acc_bpc2", "acc"),
                "SENSOR": ("acc_sensor_track", "acc"),
            }.get(kind, ("acc",))
        return ()

    @property
    def switch_active(self):
        return self.input_state.get("scope") == "SWITCH"

    @property
    def route_active(self):
        return self.input_state.get("scope") == "ROUTE"

    @property
    def throttle_state(self):
        # Read-only state is the existing router's throttle input contract.
        return self.cab._state_port.state if self.cab._state_port is not None else None

    @property
    def throttle_generation(self):
        return (self.cab._target_generation, self.cab._controller_throttle_generation)

    @property
    def throttle_remote_owner(self):
        state = self.throttle_state
        claim = getattr(state, "ramp_claim", None)
        ramp = getattr(state, "ramp", None)
        # Classify the captured claim first. Reading the core flag before the claim
        # could mistake our own release between those reads for a foreign takeover.
        if claim is not None and ramp is not None and getattr(ramp, "claim", None) == claim:
            if ramp.is_active is True or ramp.abort_reason is None:
                return False
        return getattr(state, "is_remote_ramping", False) is True

    def _submit_throttle(self, value):
        if self.throttle_remote_owner:
            return False
        self.cab.setControllerTargetSpeed(value)
        return True

    def _committed_throttle_valid(self):
        return (
            self._committed_speed is not None
            and self._committed_generation == self.throttle_generation
            and (self.cab.controller_throttle_pending() or time.monotonic() - self._committed_at < 1.5)
            and not self.throttle_remote_owner
        )

    def nudge_throttle(self, delta):
        if self.input_state.get("blocked") or self.catalog_visible:
            return None
        if self._pending_speed is None:
            state = self.throttle_state
            ramp = getattr(state, "ramp", None)
            if self._committed_throttle_valid():
                current = self._committed_speed
            elif ramp is not None and ramp.is_active:
                current = ramp.requested_speed
            else:
                current = getattr(state, "speed", None) or 0
            self._pending_speed = float(current)
        # Preserve the legacy profile rate, with single-unit visual updates.
        delta = max(-1.0, min(1.0, delta))
        self._pending_speed = max(0, min(self.cab.speedMax, self._pending_speed + delta))
        self.cab._controller_throttle_engaged = True
        self.cab.previewControllerThrottle(self._pending_speed)
        return self._pending_speed

    def commit_throttle(self, target=None):
        if not self.input_state.get("blocked") and not self.catalog_visible:
            value = self._pending_speed if target is None else target
            if value is not None:
                value = round(value)
                state = self.throttle_state
                ramp = getattr(state, "ramp", None)
                current = ramp.requested_speed if ramp is not None and ramp.is_active else getattr(state, "speed", None)
                log.debug(
                    "Deck joystick %s %s target=%s reported=%s ramp=%s",
                    self.cab.scope,
                    self.cab.tmccId,
                    value,
                    getattr(state, "speed", None),
                    current,
                )
                if not self._submit_throttle(value):
                    return
                self._committed_speed = value
                self._committed_at = time.monotonic()
                self._committed_generation = self.throttle_generation
                self.cab.previewControllerThrottle(value, committed=True)

    def clear_throttle(self):
        self.cab.previewRelativeControllerThrottle(0)
        if self.throttle_remote_owner:
            self.cab.cancelControllerThrottle()
        self.cab._controller_throttle_engaged = False
        self._pending_speed = None
        if self._committed_throttle_valid():
            self.cab.previewControllerThrottle(self._committed_speed, committed=True)
        else:
            self.cab.previewControllerThrottle(None)

    def on_speed_command(self, value):
        if not self.input_contexts and not self.catalog_visible:
            self.cab.setSpeed(value)

    def on_engine_command(self, commands, data=0):
        if self.input_contexts or self.catalog_visible:
            return
        adapter = self.cab._command_port
        if adapter is None:
            return
        names = [commands] if isinstance(commands, str) else commands
        if any(
            name
            in {
                "FORWARD_DIRECTION",
                "REVERSE_DIRECTION",
                "TOGGLE_DIRECTION",
                "STOP_IMMEDIATE",
                "EMERGENCY_STOP",
            }
            for name in names
        ):
            self.cab.cancelControllerThrottle()
            self._committed_speed = None
            self.clear_throttle()
        for name in names:
            if name in {"SMOKE_ON", "SMOKE_OFF"}:
                if name == "SMOKE_ON":
                    if adapter.state.is_legacy:
                        if adapter.state.smoke_level == TMCC2EffectsControl.SMOKE_HIGH:
                            adapter.set_smoke(1)
                        else:
                            adapter.smoke_up()
                    else:
                        adapter.smoke_up()
                else:
                    adapter.smoke_down()
                return
            command = adapter._command_enum_for(name).by_name(name)
            if command is not None:
                self.cab.sendControllerCommand(
                    CommandReq.build(command, self.cab.tmccId, data=data, scope=adapter.state.scope)
                )
                return
            if adapter.send_panel_command(name):
                return

    def on_haptic_level(self, level, maximum, selector):
        """Acknowledge physical pad travel through the same optional local service."""
        if self.workspace is None:
            return
        context = QQmlEngine.contextForObject(self.workspace)
        feedback = context.contextProperty("hapticFeedback") if context is not None else None
        if feedback is not None:
            feedback.pressLevel(level, maximum, selector)

    def show_scope_catalog(self):
        if self.input_state.get("scope") in {"SWITCH", "ROUTE", "ACCESSORY"}:
            self.input_action("toggleRosterOptions")
        else:
            self.input_action("toggleRoster")

    def hide_scope_catalog(self):
        self.input_action("hideRoster")

    @property
    def list_scroll_panel(self):
        state = self.input_state
        return (
            self
            if state.get("manageScroll")
            or state.get("routeList")
            or (state.get("catalog") and not state.get("blocked"))
            else None
        )

    @property
    def scroll_view(self):
        return self

    def scroll_by_pixels(self, delta):
        if self.input_state.get("routeList"):
            self.input_action("scrollRoute", int(delta))
            return
        if self.input_state.get("manageScroll"):
            self.input_action("scrollAdmin", int(delta))
            return
        # Accumulate the router's continuous stick/pad travel into whole roster rows.
        stride = self.input_state.get("rosterStride", 70)
        if not stride or stride <= 0:
            return
        if delta * self._roster_scroll_pixels < 0:
            self._roster_scroll_pixels = 0
        self._roster_scroll_pixels += delta
        steps = int(self._roster_scroll_pixels / stride)
        if steps:
            self._roster_scroll_pixels -= steps * stride
            self.scroll_catalog(steps)

    def scroll_catalog(self, delta):
        self.input_action("navigateRoster", int(delta), 0)

    def scroll_catalog_to_end(self, to_top):
        self.input_action("navigateRoster", 0, -1 if to_top else 1)

    def select_catalog_entry(self):
        self.input_action("selectRoster")

    def edit_catalog_entry(self):
        self.input_action("editRoster")

    def on_switch_command(self, thru):
        state = self.input_state
        address = state.get("row", {}).get("tmccId", 0)
        if not state.get("blocked") and address:
            self.controllers["switchOpsController"].operateSwitch(address, "THRU" if thru else "OUT")

    def on_route_command(self):
        state = self.input_state
        address = state.get("row", {}).get("tmccId", 0)
        if not state.get("blocked") and address:
            self.controllers["routeOpsController"].fireRoute(address)

    @property
    def accessory(self):
        return self.input_state.get("accessory", {})

    def on_acc_command(self, command, data=0):
        state = self.input_state
        if state.get("blocked"):
            return
        accessory = state.get("accessory", {})
        aliases = {
            "AUX1_OPTION_ONE": "AUX1_OPT_ONE",
            "AUX2_OPTION_ONE": "AUX2_OPT_ONE",
            "BOOST_SPEED": "BOOST",
            "BRAKE_SPEED": "BRAKE",
        }
        self.controllers["accessoryCatalogController"].tmccCommand(
            accessory.get("key", ""),
            accessory.get("tmccId", accessory.get("primaryTmccId", 0)),
            aliases.get(command, command),
            data or 0,
        )

    def on_slider_axis(self, action, profile):
        state = self.input_state
        value = max(-1.0, min(1.0, action.value))
        step = (1 if value > 0 else -1) * max(1, round(abs(value) * 5)) if value else 0
        if (
            action.name == "throttle"
            and not self.controls_visible
            and not state.get("blocked")
            and not state.get("catalog")
            and state.get("scope") in {"ENGINE", "TRAIN"}
            and self.cab.isCab1
        ):
            if self.cab.relativePointerThrottleActive:
                return True
            self.cab.previewRelativeControllerThrottle(step)
        if (
            action.name == "direction"
            and not self.controls_visible
            and not state.get("blocked")
            and not state.get("catalog")
            and state.get("scope") in {"ENGINE", "TRAIN"}
            and (self.cab.isCab1 or self.cab.isTransformer)
        ):
            self._slider_direction(action.value, profile, self.cab.toggleDirection)
            return True
        if (
            self.controls_visible
            or state.get("blocked")
            or state.get("catalog")
            or state.get("scope") != "ACCESSORY"
            or state.get("accessory", {}).get("kind") not in {"TMCC", "OPERATING"}
        ):
            return False
        analog = state.get("accessoryAnalog", {})
        if not analog:
            return True
        movement_axis = "direction" if analog["orientation"] == "horizontal" else "throttle"
        if action.name == movement_axis:
            self.input_action("moveAnalog", step)
        elif analog.get("direction"):
            self._slider_direction(action.value, profile, lambda: self.input_action("analogDirection"))
        return True

    def _slider_direction(self, value, profile, activate):
        if abs(value) <= profile.direction_threshold - profile.hysteresis:
            self._slider_direction_latched = False
        elif abs(value) >= profile.direction_threshold and not self._slider_direction_latched:
            self._slider_direction_latched = True
            activate()

    def on_acc_speed_command(self, value):
        self.on_acc_command("RELATIVE_SPEED", value)

    def on_lcs_command(self, on):
        state = self.input_state
        accessory = state.get("accessory", {})
        if not state.get("blocked"):
            self.input_action("clearMomentary", accessory.get("key", ""))
            self.controllers["accessoryCatalogController"].quickAction(
                "ON" if on else "OFF",
                accessory.get("tmccId", accessory.get("primaryTmccId", 0)),
                accessory.get("kind", ""),
            )

    def on_asc2_momentary(self, pressed):
        controller = self.controllers["accessoryCatalogController"]
        if not pressed:
            if self._held_relay is not None:
                address, key = self._held_relay
                self._held_relay = None
                self.input_action("previewMomentary", key, False)
                controller.holdQuickAction(address, False)
        elif self._held_relay is None:
            state = self.input_state
            accessory = state.get("accessory", {})
            address = accessory.get("tmccId", accessory.get("primaryTmccId", 0))
            if (
                not state.get("blocked")
                and address
                and accessory.get("kind") == "ASC2"
                and (
                    not state.get("catalog")
                    or any(action.get("key") == "HOLD" for action in accessory.get("quickActions", []))
                )
            ):
                key = accessory.get("key", "")
                self._held_relay = (address, key)
                self.input_action("previewMomentary", key, True)
                controller.holdQuickAction(address, True)

    def on_sensor_track_step(self, delta):
        self.input_action("stepSensor", int(delta))

    def on_sensor_track_select(self):
        self.input_action("selectSensor")

    def on_sensor_track_revert(self):
        self.input_action("revertSensor")

    def release(self):
        self._slider_direction_latched = False
        self.input_action("releaseAnalog")
        self._committed_speed = None
        self.cab.cancelControllerThrottle()
        self._roster_scroll_pixels = 0
        self._release_admin_press()
        self.on_asc2_momentary(False)
        self.controllers["accessoryCatalogController"].releaseConfiguredHolds(self.accessory.get("key", ""))
        self.cab.cancelRelativeThrottle()
        self.clear_throttle()


class QtDeckInputRouter(DeckInputRouter):
    """Route Qt accessory navigation and visible sliders before shared bindings."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._help_tab_latches = set()
        self._route_element_latches = set()
        self._route_edit_buttons = {}
        self._route_reorder_modifiers = set()
        self._quill_feedback = {}

    @contextmanager
    def input_operation(self):
        with ExitStack() as stack:
            panes = (self._left(), self._right(), self._focused())
            seen = set()
            for pane in panes:
                operation = getattr(pane, "input_operation", None)
                if operation is not None and id(pane) not in seen:
                    seen.add(id(pane))
                    stack.enter_context(operation())
            yield

    def clear(self):
        with self.input_operation():
            self._help_tab_latches.clear()
            self._route_element_latches.clear()
            self._route_edit_buttons.clear()
            self._route_reorder_modifiers.clear()
            self._quill_feedback.clear()
            super().clear()

    def claim_pointer_throttle(self, pane):
        if not pane.cab.relativePointerThrottleActive:
            return
        for target in ("left", "right", "focused"):
            if self._target_gui(target) is pane and target in self._levers:
                self._blocked_throttles.add(target)
                self._clear_lever(target)

    def tick(self, now):
        with self.input_operation():
            super().tick(now)

    def fires_on_press(self, target):
        with self.input_operation():
            return super().fires_on_press(target)

    def _controls_only(self, action):
        pane = self._target_gui(action.target)
        if pane is not None and pane.controls_visible:
            role = self.profile.ui_action("help", action)
            if role == "scroll":
                pane.host.helpScrollRequested.emit(action.target, float(action.value))
                return True
            if role == "tabs":
                key = (action.target, action.name)
                if abs(action.value) <= self.profile.direction_threshold - self.profile.hysteresis:
                    self._help_tab_latches.discard(key)
                elif abs(action.value) >= self.profile.direction_threshold and key not in self._help_tab_latches:
                    self._help_tab_latches.add(key)
                    pane.host.helpTabRequested.emit(1 if action.value > 0 else -1)
                return True
            if role in {"tab_previous", "tab_next"}:
                if action.phase == "pressed":
                    pane.host.helpTabRequested.emit(1 if role == "tab_next" else -1)
                return True
        return super()._controls_only(action)

    def _route_builder_only(self, action):
        key = (action.name, action.button)
        if action.phase == "released" and key in self._route_edit_buttons:
            self._route_edit_buttons.pop(key)
            self._route_reorder_modifiers.discard(key)
            return True
        pane = self._target_gui(action.target)
        if pane is None or pane.controls_visible or not pane.input_state.get("routeBuilder"):
            return False
        self._sync_list_scrolling(action.target)
        self._list_scrolls.pop(action.target, None)
        self._list_pads.pop(action.target, None)
        self._held_commands.pop(action.button, None)
        role = self.profile.ui_action("route_builder", action)
        if role == "elements":
            latch = (action.target, action.name)
            if abs(action.value) <= self.profile.direction_threshold - self.profile.hysteresis:
                self._route_element_latches.discard(latch)
            elif abs(action.value) >= self.profile.direction_threshold and latch not in self._route_element_latches:
                self._route_element_latches.add(latch)
                pane.edit_route("move" if self._route_reorder_modifiers else "select", 1 if action.value > 0 else -1)
        elif action.phase == "pressed":
            self._route_edit_buttons[key] = role
            if role == "reorder_modifier":
                self._route_reorder_modifiers.add(key)
            elif role in {"element_previous", "element_next"}:
                pane.edit_route("select", -1 if role == "element_previous" else 1)
            elif role in {"out", "thru", "toggle_out", "close"}:
                pane.edit_route(role)
        return True

    def ui_claims(self, action):
        with self.input_operation():
            return self._ui_claims(action)

    def _ui_claims(self, action):
        pane = self._target_gui(action.target)
        if pane is not None and pane.input_state.get("routeBuilder"):
            return True
        if pane is not None and pane.input_state.get("stateSlider"):
            return True
        if super().ui_claims(action):
            return True
        pane = self._target_gui(action.target)
        return (
            pane is not None
            and self.profile.ui_action("accessory", action) == "back"
            and pane.input_state.get("scope") == "ACCESSORY"
        )

    def handle(self, action):
        with self.input_operation():
            self._handle(action)

    def _handle(self, action):
        if action.name == QUILLING_HORN and action.touchpad in (0, 1) and action.value <= 0:
            self._quill_feedback.pop((action.touchpad, action.target), None)
        pane = self._target_gui(action.target)
        if pane is not None and not pane.controls_visible and pane.input_state.get("stateSlider"):
            role = self.profile.ui_action("state_slider", action)
            if role == "adjust":
                direction = (
                    1
                    if action.value >= self.profile.direction_threshold
                    else (-1 if action.value <= -self.profile.direction_threshold else 0)
                )
                pane.input_action("adjustPopup", direction, round(self.profile.repeat_interval * 1000))
                return
        if self._route_builder_only(action):
            return
        if self.profile.ui_action("accessory", action) == "back" and action.phase == "pressed":
            pane = self._target_gui(action.target)
            if pane is not None and not pane.controls_visible and pane.input_action("accessoryBack"):
                return
        if action.name in {"throttle", "direction"}:
            pane = self._target_gui(action.target)
            if pane is not None:
                if action.name == "throttle" and pane.cab.relativePointerThrottleActive:
                    self.claim_pointer_throttle(pane)
                    if action.value:
                        self._blocked_throttles.add(action.target)
                    else:
                        self._blocked_throttles.discard(action.target)
                    return
                if pane.on_slider_axis(action, self.profile):
                    return
        super().handle(action)
        self._feedback_quilling(action)

    def _feedback_quilling(self, action):
        if action.name != QUILLING_HORN or action.touchpad not in (0, 1):
            return
        key = (action.touchpad, action.target)
        pane = self._target_gui(action.target)
        if (
            action.value <= 0
            or action.target not in self._quills
            or pane is None
            or pane.input_contexts
            or pane.catalog_visible
        ):
            self._quill_feedback.pop(key, None)
            return
        level = max(0, min(HORN_MAX_INTENSITY, round(action.value * HORN_MAX_INTENSITY)))
        token = (pane.input_token, level)
        if self._quill_feedback.get(key) == token:
            return
        self._quill_feedback[key] = token
        feedback = getattr(pane, "on_haptic_level", None)
        if feedback is not None:
            feedback(level, HORN_MAX_INTENSITY, action.touchpad)


class QtDeckController(QObject):
    """Poll one physical Deck and route actions to left, right, or focused pane."""

    focusChanged = Signal()
    controlsChanged = Signal()
    helpPageRequested = Signal(int)
    helpTabRequested = Signal(int)
    helpScrollRequested = Signal(str, float)
    helpInputReset = Signal()

    def __init__(self, left, right, profile_path=None, parent=None, *, provider_factory=SteamDeckInputProvider):
        super().__init__(parent)
        self.left = QtDeckPane(left)
        self.right = QtDeckPane(right)
        self.left.host = self.right.host = self
        self._controls_visible = False
        self._controls_context = "Engine / Train"
        self._controls_scope = "ENGINE"
        self._focused = "right"
        self._profile = ControlProfile.load(profile_path)
        self._controls_guide = build_controls_guide(self._profile)
        self._controls_close_key, self._controls_navigation_hint = guide_shortcuts(self._profile)
        self._router = QtDeckInputRouter(
            self._profile,
            left=lambda: self.left,
            right=lambda: self.right,
            focused=lambda: self.left if self._focused == "left" else self.right,
            global_actions={
                "halt": self.halt,
                "focus_left": lambda: self.activatePane("left"),
                "focus_right": lambda: self.activatePane("right"),
                "focus_toggle": self.toggleFocus,
                "show_controls": self.showControls,
            },
        )
        for pane in (self.left, self.right):
            pane.cab.relativeThrottleChanged.connect(lambda pane=pane: self._router.claim_pointer_throttle(pane))
        self._provider = provider_factory(self._profile, fires_on_press=self._router.fires_on_press)
        if hasattr(self._provider, "set_ui_resolver"):
            self._provider.set_ui_resolver(self._router.ui_claims)
        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self.poll)
        self._tokens = None

    @Property(str, notify=focusChanged)
    def focusedPane(self):
        return self._focused

    def attach(self, window):
        self.left.workspace = window.property("leftPane")
        self.right.workspace = window.property("rightPane")
        try:
            self._provider.start()
            self._timer.start()
        except Exception as exc:
            log.warning("Steam Deck controller unavailable; touchscreen remains active: %s", exc)

    @Slot()
    def emergencyStop(self):
        self.release()
        self._router.emergency_stop()

    @Slot()
    def halt(self):
        pane = self.left if self._focused == "left" else self.right
        pane.cab.halt()

    def activatePane(self, pane):
        if pane == self._focused:
            if not self._controls_visible:
                self.showControls()
        else:
            self.focusPane(pane)

    @Slot(str)
    def focusPane(self, pane):
        if pane not in ("left", "right") or pane == self._focused:
            return
        self.release()
        self._focused = pane
        self.focusChanged.emit()

    @Slot()
    def toggleFocus(self):
        self.focusPane("left" if self._focused == "right" else "right")

    @Property(bool, notify=controlsChanged)
    def controlsVisible(self):
        return self._controls_visible

    @Property(str, notify=controlsChanged)
    def controlsContext(self):
        return self._controls_context

    @Property(str, notify=controlsChanged)
    def controlsContextTitle(self):
        if self._controls_context == "Rosters":
            scope = {
                "ENGINE": "Engine",
                "TRAIN": "Train",
                "SWITCH": "Switch",
                "ROUTE": "Route",
                "ACCESSORY": "Accessory",
            }.get(self._controls_scope)
            if scope:
                return scope + " Roster"
        return guide_heading(self._controls_context)

    @Property("QVariantList", notify=controlsChanged)
    def controlsGuide(self):
        return self._controls_guide

    @Property(str, notify=controlsChanged)
    def controlsCategory(self):
        return guide_category(self._controls_context, self._controls_scope)

    @Property(str, constant=True)
    def controlsCloseKey(self):
        return self._controls_close_key

    @Property(str, constant=True)
    def controlsNavigationHint(self):
        return self._controls_navigation_hint

    @Property(str, notify=controlsChanged)
    def controlsText(self):
        rows = ["Steam Deck controls", "Touch a pane to focus it. HALT affects the entire layout."]
        sections = binding_context_sections(self._profile)
        for section in sections:
            if section.title == self._controls_context:
                rows.extend(["", section.title])
                rows.extend(f"{entry.input}: {entry.action}" for entry in section.entries)
        for title, bindings, label in (
            ("Sticks and triggers", self._profile.axes, axis_label),
            ("Trackpads", self._profile.touchpads, touchpad_label),
            ("Buttons", self._profile.buttons, button_label),
        ):
            rows.extend(["", title])
            for index, binding in bindings.items():
                note = action_note(binding.action, self._profile)
                if getattr(binding, "repeat", False):
                    interval = binding.repeat_interval or self._profile.repeat_interval
                    note = f"{note}; repeats every {interval:g} seconds".strip("; ")
                rows.append(
                    f"{label(index)}: {action_label(binding.action)} ({binding.target})"
                    + (f" — {note}" if note else "")
                )
        rows.extend(["", "D-pad (operating controls)"])
        for direction, binding in self._profile.dpad.items():
            rows.append(f"{direction.removeprefix('dpad_').title()}: {action_label(binding.action)} ({binding.target})")
        rows.extend(["", "Button chords"])
        for chord in self._profile.chords:
            rows.append(f"{chord_label(chord.buttons)}: {action_label(chord.action)} ({chord.target})")
        rows.append("Maintenance chords work only in Manage PyTrain; hold for three seconds. Release early to cancel.")
        for section in sections:
            if section.title == self._controls_context:
                continue
            rows.extend(["", section.title])
            rows.extend(f"{entry.input}: {entry.action}" for entry in section.entries)
        rows.extend(
            [
                "",
                "Analog controls",
                "Accessory sliders use the matching stick axis; the other axis operates Dir when shown.",
                "Relative sliders return to zero on release. Absolute throttle retains the selected speed.",
                "AMC2 motors and lights use on-screen controls.",
                "Steam, Quick Access, hardware volume, Power, and trackpad clicks have no PyCab assignment.",
            ]
        )
        return "\n".join(rows)

    @Slot()
    def showControls(self):
        if not self._controls_visible:
            pane = self.left if self._focused == "left" else self.right
            state = pane.input_state
            self._controls_scope = state.get("scope", "ENGINE")
            kind = state.get("accessory", {}).get("kind")
            self._controls_context = next(
                (
                    title
                    for condition, title in (
                        (state.get("chooser"), "Info choices"),
                        (state.get("lcs"), "LCS configurator"),
                        (state.get("routePicker"), "Route picker"),
                        (state.get("routeBuilder"), "Route Builder"),
                        (state.get("manage"), "Manage PyTrain"),
                        (state.get("blocked"), "Popups"),
                        (state.get("scope") == "SWITCH" and state.get("catalog"), "Switch roster"),
                        (state.get("scope") == "SWITCH", "Switch controls"),
                        (state.get("scope") == "ROUTE", "Route controls"),
                        (state.get("catalog"), "Rosters"),
                        (state.get("scope") == "ACCESSORY" and kind == "SENSOR", "Sensor Track"),
                        (state.get("scope") == "ACCESSORY" and kind == "BPC2", "BPC2/ASC2 power"),
                        (state.get("scope") == "ACCESSORY" and kind == "ASC2", "ASC2 momentary output"),
                        (state.get("scope") == "ACCESSORY" and kind == "TMCC", "TMCC accessories"),
                        (state.get("scope") == "ACCESSORY", "Accessory navigation"),
                    )
                    if condition
                ),
                "Engine / Train",
            )
            self._controls_guide = build_controls_guide(self._profile, self._controls_context)
        self.release()
        self._controls_visible = not self._controls_visible
        self.controlsChanged.emit()

    @Slot()
    def closeControls(self):
        self.helpInputReset.emit()
        self._controls_visible = False
        self.controlsChanged.emit()

    @Slot()
    def release(self):
        self._router.clear()
        self.helpInputReset.emit()
        self.left.release()
        self.right.release()

    @Slot()
    def poll(self):
        try:
            with self._router.input_operation():
                tokens = tuple(pane.input_token for pane in (self.left, self.right))
            if self._tokens is not None and tokens != self._tokens:
                self.release()
            self._tokens = tokens
            for action in self._provider.poll():
                if action.name == "disconnect":
                    self.release()
                else:
                    self._router.handle(action)
            self._router.tick(time.monotonic())
        except Exception as exc:
            self.release()
            log.warning("Steam Deck input poll failed: %s", exc)

    def close(self):
        self._timer.stop()
        self.release()
        self._provider.stop()
