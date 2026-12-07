"""Steam Deck profile routing for two independent Qt cab workspaces.

Only the toolkit-neutral profile/provider/router is shared with the older frontend.
No Tk application or accessory GUI classes are constructed here.
"""

from __future__ import annotations

import json
import logging
import time

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Property, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QEventPoint, QMouseEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression

from pytrain.gui.controller.control_labels import (
    action_label,
    action_note,
    axis_label,
    button_label,
    chord_label,
    touchpad_label,
)
from pytrain.gui.controller.steam_deck_input import (
    ControlProfile,
    DeckInputRouter,
    SteamDeckInputProvider,
)
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.multibyte.multibyte_constants import TMCC2EffectsControl

log = logging.getLogger(__name__)


class QtDeckPane:
    """Translate the existing semantic Deck bindings into Qt controllers."""

    smooth_throttle = True

    def __init__(self, controllers: dict) -> None:
        self.controllers = controllers
        self.workspace = None
        self._pending_speed = None
        self._queued_throttle = None
        self._committed_speed = None
        self._committed_at = 0.0
        self._committed_generation = None
        self._roster_scroll_pixels = 0
        self._held_relay = None
        self.host = None
        self._admin_press = None

    @property
    def cab(self):
        return self.controllers["cabController"]

    def evaluate(self, source):
        if self.workspace is None:
            return None
        # The first visual child belongs to CabWorkspace's component context,
        # which contains its private IDs; the instance itself has the host context.
        context = QQmlEngine.contextForObject(self.workspace.childItems()[0])
        expression = QQmlExpression(context, self.workspace, source)
        result = expression.evaluate()
        if expression.hasError():
            log.warning("Steam Deck workspace action failed: %s", expression.error().toString())
            return None
        return result[0] if isinstance(result, tuple) else result

    @property
    def input_state(self):
        value = self.evaluate("JSON.stringify(window.controllerInputState)")
        return json.loads(value) if value else {}

    @property
    def popup_visible(self):
        return self.input_state.get("blocked", False)

    def close_popup(self):
        self.evaluate("window.controllerClosePopup()")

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
        self.evaluate(f"window.controllerInfo.controllerMoveChoice({1 if forward else -1})")

    def select_chooser(self):
        self.evaluate("window.controllerInfo.controllerSelectChoice()")

    def cancel_chooser(self):
        self.evaluate("window.controllerInfo.controllerCancelChoice()")

    @property
    def lcs_config_visible(self):
        return self.input_state.get("lcs", False)

    def move_lcs_config(self, forward=True):
        self.evaluate(f"window.controllerLcs.controllerMove({1 if forward else -1})")

    def mark_lcs_config(self):
        self.evaluate("window.controllerLcs.controllerMark()")

    def revert_lcs_config(self):
        self.evaluate("window.controllerLcs.controllerRevert()")

    def advance_lcs_config(self):
        self.evaluate("window.controllerLcs.controllerAdvance()")

    def back_lcs_config(self):
        self.evaluate("window.controllerLcs.controllerBack()")

    def scroll_lcs_config(self, pixels):
        self.evaluate(f"window.controllerLcs.controllerScroll({int(pixels)})")

    @property
    def route_picker(self):
        return self if self.input_state.get("routePicker") else None

    @property
    def pad_ready(self):
        return self.input_state.get("routePicker", False)

    def pad_step(self, delta):
        return self.evaluate(f"routeOpsView.controllerPickerMove({int(delta)})")

    def pad_add(self):
        self.evaluate("routeOpsView.controllerPickerAdd()")

    def pad_clear(self):
        self.evaluate("routeOpsView.controllerPickerClear()")

    def cancel(self):
        self.evaluate("routeOpsView.controllerPickerCancel()")

    @property
    def catalog_visible(self):
        state = self.input_state
        return state.get("catalog", False) and not state.get("blocked", False)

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
    def _own_claim_finishing(self):
        state = self.throttle_state
        claim = getattr(state, "ramp_claim", None)
        ramp = getattr(state, "ramp", None)
        return (
            claim is not None
            and ramp is not None
            and getattr(ramp, "claim", None) == claim
            and ramp.is_active is False
            and ramp.abort_reason is None
        )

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
            self._queued_throttle = None
            return False
        if self._own_claim_finishing:
            self._queued_throttle = (value, self.throttle_generation)
            return True
        state = self.throttle_state
        ramp = getattr(state, "ramp", None)
        current = getattr(state, "speed", None)
        ramp_speed = ramp.requested_speed if ramp is not None and ramp.is_active else None
        try:
            # Match the legacy facade: no new request when both speed and ramp agree.
            if current != value or (ramp_speed is not None and ramp_speed != value):
                self.cab.setControllerTargetSpeed(value)
        except ValueError:
            # Completion can race the check above. Preserve intent until the existing
            # claim is released; never send through the core ownership guard.
            if not self._own_claim_finishing:
                raise
            self._queued_throttle = (value, self.throttle_generation)
        else:
            self._queued_throttle = None
        return True

    def flush_throttle(self):
        if self._queued_throttle is None:
            return
        value, generation = self._queued_throttle
        if generation != self.throttle_generation or self.input_state.get("blocked") or self.catalog_visible:
            self._queued_throttle = None
            return
        self._submit_throttle(value)

    def _committed_throttle_valid(self):
        return (
            self._committed_speed is not None
            and self._committed_generation == self.throttle_generation
            and time.monotonic() - self._committed_at < 1.5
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
                log.info(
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
        if self.throttle_remote_owner:
            self._queued_throttle = None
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
                "RESET",
                "FORWARD_DIRECTION",
                "REVERSE_DIRECTION",
                "TOGGLE_DIRECTION",
                "STOP_IMMEDIATE",
                "EMERGENCY_STOP",
            }
            for name in names
        ):
            self.cab.cancelControllerThrottle()
            self._queued_throttle = None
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

    def show_scope_catalog(self):
        self.evaluate("window.controllerToggleRoster()")

    def hide_scope_catalog(self):
        self.evaluate("window.controllerHideRoster()")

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
            self.evaluate(f"routeOpsView.controllerRouteScroll({int(delta)})")
            return
        if self.input_state.get("manageScroll"):
            self.evaluate(f"window.controllerScrollAdmin({int(delta)})")
            return
        # Accumulate the router's continuous stick/pad travel into whole roster rows.
        stride = self.evaluate(
            "window.controllerRoster.inputRoster.currentItem "
            "? window.controllerRoster.inputRoster.currentItem.height + window.controllerRoster.inputRoster.spacing : 70"
        )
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
        self.evaluate(f"window.controllerNavigate({int(delta)})")

    def scroll_catalog_to_end(self, to_top):
        self.evaluate(f"window.controllerNavigate(0, {-1 if to_top else 1})")

    def select_catalog_entry(self):
        self.evaluate("window.controllerSelect()")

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

    def on_acc_speed_command(self, value):
        self.on_acc_command("RELATIVE_SPEED", value)

    def on_lcs_command(self, on):
        state = self.input_state
        accessory = state.get("accessory", {})
        if not state.get("blocked"):
            self.controllers["accessoryCatalogController"].quickAction(
                "ON" if on else "OFF",
                accessory.get("tmccId", accessory.get("primaryTmccId", 0)),
                accessory.get("kind", ""),
            )

    def on_asc2_momentary(self, pressed):
        controller = self.controllers["accessoryCatalogController"]
        if not pressed:
            if self._held_relay is not None:
                controller.holdQuickAction(self._held_relay, False)
                self._held_relay = None
        elif not self.input_state.get("blocked"):
            address = self.accessory.get("tmccId", self.accessory.get("primaryTmccId", 0))
            if address:
                self._held_relay = address
                controller.holdQuickAction(address, True)

    def on_sensor_track_step(self, delta):
        self.evaluate(f"window.controllerStepSensor({int(delta)})")

    def on_sensor_track_select(self):
        self.evaluate("window.controllerSelectSensor()")

    def on_sensor_track_revert(self):
        self.evaluate("window.controllerRevertSensor()")

    def release(self):
        self._queued_throttle = None
        self._committed_speed = None
        self._roster_scroll_pixels = 0
        self._release_admin_press()
        self.on_asc2_momentary(False)
        self.controllers["accessoryCatalogController"].releaseConfiguredHolds(self.accessory.get("key", ""))
        self.cab.cancelRelativeThrottle()
        self.clear_throttle()


class QtDeckController(QObject):
    """Poll one physical Deck and route actions to left, right, or focused pane."""

    focusChanged = Signal()
    controlsChanged = Signal()
    helpPageRequested = Signal(int)

    def __init__(self, left, right, profile_path=None, parent=None, *, provider_factory=SteamDeckInputProvider):
        super().__init__(parent)
        self.left = QtDeckPane(left)
        self.right = QtDeckPane(right)
        self.left.host = self.right.host = self
        self._controls_visible = False
        self._focused = "right"
        self._profile = ControlProfile.load(profile_path)
        self._router = DeckInputRouter(
            self._profile,
            left=lambda: self.left,
            right=lambda: self.right,
            focused=lambda: self.left if self._focused == "left" else self.right,
            global_actions={
                "halt": self.halt,
                "focus_left": lambda: self.focusPane("left"),
                "focus_right": lambda: self.focusPane("right"),
                "focus_toggle": self.toggleFocus,
                "show_controls": self.showControls,
            },
        )
        self._provider = provider_factory(self._profile, fires_on_press=self._router.fires_on_press)
        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self.poll)
        self._tokens = None
        self._window = None
        self._stop_feedback = {}

    @Property(str, notify=focusChanged)
    def focusedPane(self):
        return self._focused

    def attach(self, window):
        self._window = window
        window.installEventFilter(self)
        self.left.workspace = window.property("leftPane")
        self.right.workspace = window.property("rightPane")
        try:
            self._provider.start()
            self._timer.start()
        except Exception as exc:
            log.warning("Steam Deck controller unavailable; touchscreen remains active: %s", exc)

    def _release_stop_feedback(self, key=None):
        keys = list(self._stop_feedback) if key is None else [key]
        for token in keys:
            button = self._stop_feedback.pop(token, None)
            if button is not None and button not in self._stop_feedback.values():
                try:
                    button.setProperty("externalPressed", False)
                except RuntimeError:
                    pass  # The pane may have replaced its header during this press.

    def eventFilter(self, watched, event):
        if watched is self._window:
            presses = []
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                presses = [("mouse", event.position())]
            elif event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self._release_stop_feedback("mouse")
            elif event.type() in (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate, QEvent.Type.TouchEnd):
                for point in event.points():
                    key = ("touch", point.id())
                    if point.state() == QEventPoint.State.Pressed:
                        presses.append((key, point.position()))
                    elif point.state() == QEventPoint.State.Released:
                        self._release_stop_feedback(key)
            elif event.type() in (QEvent.Type.TouchCancel, QEvent.Type.WindowDeactivate):
                self._release_stop_feedback()
            if presses:

                def stops(item):
                    if item.objectName() == "allStopButton" and item.isVisible():
                        yield item
                    for child in item.childItems():
                        yield from stops(child)

                acted = False
                for key, point in presses:
                    for pane in (self.left, self.right):
                        for button in stops(pane.workspace):
                            if button.contains(button.mapFromScene(point)):
                                self._stop_feedback[key] = button
                                button.setProperty("externalPressed", True)
                                self.halt()
                                acted = True
                                break
                if acted:
                    return True
        return super().eventFilter(watched, event)

    @Slot()
    def halt(self):
        self.right.cab.halt()
        self._router.cancel_throttles_until_neutral()
        for pane in (self.left, self.right):
            pane.release()
            pane.evaluate("operatingCabView.cancelHeldControls()")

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

    @Property(str, constant=True)
    def controlsText(self):
        rows = ["Steam Deck controls", "Touch a pane to focus it. HALT affects the entire layout."]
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
        rows.extend(
            [
                "Maintenance chords work only in Manage PyTrain; hold for three seconds. Release early to cancel.",
                "",
                "Rosters",
                "D-pad Up/Down: move highlight. R1 + Up/Down: first/last entry.",
                "Each vertical stick and trackpad navigates its own pane, regardless of focus.",
                "A or Right: open Engine/Train/Accessory; operate highlighted Switch/Route.",
                "Switch: sequence-control key = Thru; horn key = Out; L2/R2 = Thru/Out.",
                "Route: sequence-control key or either trigger = Fire; horn key does nothing.",
                "Left or Menu again: return to retained cab/accessory where available.",
                "",
                "Accessory controls",
                "TMCC: stick = relative speed/direction; coupler keys and Boost/Brake retain their meanings.",
                "BPC2/ASC2: R2 or Right = On; L2 or Left = Off, immediately on squeeze/press.",
                "ASC2: A, Up, or vertical stick holds the output; release turns it off.",
                "Sensor Track: Up/Down previews a Sequence; A/Right applies; X/Left restores the previous choice.",
                "AMC2: use the touch controls; no dedicated motor/light bindings.",
                "Info choices: Up/Down highlights; A/Right saves; Left cancels.",
                "LCS: Up/Down highlights; Right marks; Left undoes; A Next/Configure; B Back.",
                "LCS sticks/trackpads scroll. Route picker: Up/Down highlights; A/Right adds; B clears; Left/X cancels.",
                "Joystick throttle ramps while held; centering settles at the selected speed.",
                "",
                "Popups and help",
                "X closes the top popup. Other pane commands are blocked while an overlay is open.",
                "D-pad Up/Down scrolls this help; X closes it. Both stick clicks toggle help.",
                "Steam, Quick Access, hardware volume, Power, and trackpad clicks have no PyCab assignment.",
            ]
        )
        return "\n".join(rows)

    @Slot()
    def showControls(self):
        self.release()
        self._controls_visible = not self._controls_visible
        self.controlsChanged.emit()

    @Slot()
    def closeControls(self):
        self._controls_visible = False
        self.controlsChanged.emit()

    @Slot()
    def release(self):
        self._router.clear()
        self.left.release()
        self.right.release()

    @Slot()
    def poll(self):
        try:
            tokens = tuple(
                (
                    pane.throttle_generation,
                    pane.input_state.get("scope"),
                    pane.input_state.get("blocked"),
                    pane.input_state.get("manage"),
                    pane.input_state.get("catalog"),
                    pane.accessory.get("key") if not pane.input_state.get("catalog") else None,
                )
                for pane in (self.left, self.right)
            )
            if self._tokens is not None and tokens != self._tokens:
                self.release()
            self._tokens = tokens
            for action in self._provider.poll():
                if action.name == "disconnect":
                    self.release()
                else:
                    self._router.handle(action)
            self.left.flush_throttle()
            self.right.flush_throttle()
            self._router.tick(time.monotonic())
        except Exception as exc:
            self.release()
            log.warning("Steam Deck input poll failed: %s", exc)

    def close(self):
        self._release_stop_feedback()
        if self._window is not None:
            self._window.removeEventFilter(self)
        self._timer.stop()
        self.release()
        self._provider.stop()
