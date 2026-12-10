#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import glob
import importlib
import json
import logging
import math
import os
import queue
import struct
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Literal, Mapping

from .accessory_bindings import (
    AXIS_DIRECTION_NAMES,
    AXIS_VARIANT_ACTIONS,
    DEFAULT_CONTEXTS,
    ROUTE_CONTEXT,
    SWITCH_CONTEXT,
    VERB_ACC_COMMAND,
    VERB_ACC_THROTTLE,
    VERB_ASC2_MOMENTARY,
    VERB_CLAIM,
    VERB_ENGINE_COMMAND,
    VERB_LCS_OFF,
    VERB_LCS_ON,
    VERB_ROUTE_FIRE,
    VERB_SENSOR_TRACK_REVERT,
    VERB_SENSOR_TRACK_SELECT,
    VERB_SENSOR_TRACK_STEP,
    VERB_SWITCH_OUT,
    VERB_SWITCH_THRU,
    ContextSpec,
    Dispatch,
    actions_with_verb,
    axis_actions,
    bound_actions,
    merge_contexts,
    resolve,
    resolve_axis,
)

from .ui_bindings import UiBindings

log = logging.getLogger(__name__)

Target = Literal["left", "right", "focused", "global"]
SUPPORTED_ACTIONS = {
    "throttle",
    "direction",
    "halt",
    "reset",
    "horn",
    "bell",
    "focus_left",
    "focus_right",
    "focus_toggle",
    "scope_catalog",
    "startup",
    "shutdown",
    "quilling_horn",
    "sequence_control",
    "front_coupler",
    "rear_coupler",
    "volume_up",
    "volume_down",
    "engineer_chatter",
    "tower_chatter",
    "admin_quit",
    "admin_update",
    "admin_reboot",
    "admin_shutdown",
    "show_controls",
}
AXIS_ACTIONS = {"throttle", "direction", "quilling_horn"}
# Discrete navigation actions that may be bound to an analog trigger axis
# (L2/R2). Unlike the analog axis actions above, these fire a single one-shot
# command each time the trigger is squeezed past its dead zone; the trigger
# must be released and squeezed again before it fires anew. They target the
# global panel router, mirroring the same actions when bound to a button.
TRIGGER_BUTTON_ACTIONS = {"focus_left", "focus_right", "focus_toggle"}
# Compatibility aliases for the default layout; runtime UI routing uses profile.ui.
# SDL "A" button. While the catalog panel is open it confirms the highlighted
# entry; otherwise it performs whatever action the profile assigns to it.
SELECT_BUTTON = 0
# SDL "B" button. While a panel that is worked through page by page is up -- the LCS module
# configuration panel, the only one today -- it turns back a page; otherwise it performs
# whatever action the profile assigns to it (the bell, in the bundled profile).
BACK_PAGE_BUTTON = 1
# SDL "X" button. While a popup panel is displayed it closes the popup;
# otherwise it performs whatever action the profile assigns to it.
CLOSE_POPUP_BUTTON = 2
# SDL D-pad (hat). On the Steam Deck the D-pad is reported as an SDL hat rather
# than as buttons, and arrives as hat motion. The Deck's joystick reports 20
# buttons in total: 0-10 are the face/shoulder buttons, View, Menu, Steam and the
# stick clicks; 15 is the "..." button below the right trackpad; and 16-19 are the
# back paddles (16 = R4, 17 = L4, 18 = R5, 19 = L5). None of them is the D-pad.
# Confirmed with scripts/deckinfo.py, which mirrors this module's SDL setup.
# While the catalog panel is open, up/down scroll the highlighted entry in
# the focused pane one at a time (or jump to the first/last entry when the
# CATALOG_JUMP_MODIFIER button is held), right confirms the highlighted entry, and left
# cancels/closes the catalog panel. Otherwise (no catalog), up/down boost/brake
# the engine or train speed (auto-repeating while held) and left/right
# lower/raise the smoke output (SMOKE_OFF/SMOKE_ON, one-shot per press).
DPAD_UP = "dpad_up"
DPAD_DOWN = "dpad_down"
DPAD_LEFT = "dpad_left"
DPAD_RIGHT = "dpad_right"
# The profile keys a dpad section uses, and the runtime action each one emits. Spelled
# without the prefix in the profile because "up" reads better next to a button index than
# "dpad_up" does; the runtime name keeps the prefix because it travels with every other
# action name.
DPAD_DIRECTIONS = {
    "up": DPAD_UP,
    "down": DPAD_DOWN,
    "left": DPAD_LEFT,
    "right": DPAD_RIGHT,
}
# The commands a D-pad direction may be bound to that no button offers. Boost and brake
# resolve for both Legacy and TMCC; SMOKE_ON/SMOKE_OFF step a Legacy target's smoke level
# up and down (Off/Low/Medium/High) and simply switch a non-Legacy target's smoke on and off.
DPAD_COMMANDS = {
    "boost": "BOOST_SPEED",
    "brake": "BRAKE_SPEED",
    "smoke_up": "SMOKE_ON",
    "smoke_down": "SMOKE_OFF",
}
# A button assigned the "startup" or "shutdown" action distinguishes a short
# press from a long press: a short press emits the *_IMMEDIATE action
# (START_UP_IMMEDIATE / SHUTDOWN_IMMEDIATE) while a hold of at least the
# profile's long_press_seconds (LONG_PRESS_SECONDS when it says nothing)
# emits the *_DELAYED action (START_UP_DELAYED /
# SHUTDOWN_DELAYED, each falling back to its immediate variant for TMCC engines
# that lack it). The command is emitted once: the delayed one the moment the
# hold passes that threshold, with the control still down, so the operator
# sees the dialog come up as they hold rather than after letting go; the
# immediate one on the release of anything shorter, that release being the only
# thing that tells a short press apart from a hold still in progress.
STARTUP_IMMEDIATE = "startup_immediate"
STARTUP_DELAYED = "startup_delayed"
SHUTDOWN_IMMEDIATE = "shutdown_immediate"
SHUTDOWN_DELAYED = "shutdown_delayed"
# The furthest an accessory's relative speed goes either way, matching the on-screen speed
# slider's range (KeypadView's ACCESSORY_THROTTLE_MIN/MAX). A stick pushed to its stop asks
# for the same step the slider's end offers, so the pad and the slider cannot ask for
# different things.
ACC_RELATIVE_SPEED_MAX = 5
# The default hold, in seconds, that separates a tap from a hold on a control bound to
# startup/shutdown. A profile may override it with long_press_seconds; this is what one
# that says nothing gets.
LONG_PRESS_SECONDS = 0.75
# Backwards-compatible alias for the shared long-press threshold.
STARTUP_LONG_PRESS_SECONDS = LONG_PRESS_SECONDS
# The range a profile's long_press_seconds must fall in. 0.1 s is five polls at
# CONTROLLER_POLL_MS, the shortest hold that can honestly be told from a tap; anything
# past 5 s reads as broken hardware.
LONG_PRESS_SECONDS_MIN = 0.1
LONG_PRESS_SECONDS_MAX = 5.0
# Profile actions whose button distinguishes a short press from a long press,
# mapped to the (immediate, delayed) runtime action names they emit.
LONG_PRESS_ACTIONS = {
    "startup": (STARTUP_IMMEDIATE, STARTUP_DELAYED),
    "shutdown": (SHUTDOWN_IMMEDIATE, SHUTDOWN_DELAYED),
}
# The runtime names those emit, flattened. A context binds these as well as the profile-level
# startup / shutdown, because a trigger acting on a panel with no engine in it never waits to
# tell a short press from a held one and so arrives under either name.
LONG_PRESS_RUNTIME_ACTIONS = frozenset(name for pair in LONG_PRESS_ACTIONS.values() for name in pair)
# Every long-press diagnostic in this module starts with this, so a -debug session's log
# can be reduced to the timing alone: grep "deckpress" pytrain.log. Two things are traced,
# and neither can be recovered after the fact. First the hold: what it measured, against
# what threshold, and how the polls fell while it ran -- a hold is timed from the poll that
# drains the press rather than from the event itself, so a Tk loop that stalls makes the
# measurement start late and run short, and the control has to be held longer than the
# configured threshold to cross it. Second an analog trigger's travel: the raw axis value and
# the fraction it normalizes to, next to the dead zone and the release threshold they are
# tested against, because a squeeze that is never seen to let go and a resting trigger that
# reads as squeezed both look from the outside like a hold of the wrong length.
#
# What it costs, measured rather than claimed. dual_logging derives the root level from the
# handler levels, so with -debug off log.isEnabledFor(logging.DEBUG) is genuinely false and
# every helper here short-circuits on its first line: 0.041 us, the guard being memoized in
# Logger._cache. With -debug on the tracing adds 0.089 us to an idle poll and 0.156 us to one
# taken while a control is held, against the 20,000 us the GUI's CONTROLLER_POLL_MS allows --
# about 0.003% of the budget, and no allocation on an idle poll. The reason the gate has to
# close for real: a log.debug() nobody will read costs 0.062 us when the root declines it and
# 2.139 us when the root admits it and both handlers then throw the LogRecord away.
DIAG = "deckpress"
# A gap between polls at least this wide earns a line of its own while a control is held: a
# tenth of the threshold is enough of the measurement to matter, and well clear of the 20 ms
# the GUI polls at.
DIAG_POLL_STALL_FRACTION = 0.1
# A squeezed trigger's travel is traced no more often than this. Both edges are always
# traced; in between, the Deck reports axis motion far faster than the log needs, and a line
# every quarter second is enough to follow the fraction back down toward rest.
DIAG_TRIGGER_INTERVAL_SECONDS = 0.25
# Actions no context may rebind or swallow. HALT has to work whatever is on screen, and the
# focus and help actions are how an operator gets out of a pane that is misbehaving -- the
# same reasoning that makes _validate_action_target refuse a HALT that is not global.
PROTECTED_ACTIONS = frozenset({"halt", "focus_left", "focus_right", "focus_toggle", "show_controls"})
# What a panel showing a track switch or a route does with the controls that would otherwise
# drive an engine now lives in accessory_bindings as data -- one table entry per control per
# panel type, rather than a pair of module constants and a hand-written handler apiece.
# _handle_contexts below reads that table; the names in this block are derived from it and kept
# because control_labels renders the help screen from them.
#
# The switch entries: the face button that runs an engine's sequence control (A in the bundled
# profile) and the trigger that shuts one down (L2) throw it through, the button that sounds the
# horn (Y) and the trigger that starts one up (R2) throw it out, and each stick throws its own
# panel's switch -- pushed left or right (the direction axis) through, up or down (the throttle
# axis) out. The route entries are the same controls with one thing to do rather than two.
_SWITCH_SPEC = DEFAULT_CONTEXTS[SWITCH_CONTEXT]
_ROUTE_SPEC = DEFAULT_CONTEXTS[ROUTE_CONTEXT]
# The two face buttons are named apart from the rest for two reasons. The open catalog has
# to be able to take them back -- a switch is chosen from that catalog and A is how an entry
# in it is confirmed, so a context declines both while it is up. And a route tells them
# apart where a switch does not: the sets below hand it the "thru" button to fire with and
# leave it the other to swallow.
SWITCH_BUTTON_ACTIONS = _SWITCH_SPEC.yields_to_catalog
SWITCH_THRU_ACTIONS = actions_with_verb(_SWITCH_SPEC, VERB_SWITCH_THRU)
SWITCH_OUT_ACTIONS = actions_with_verb(_SWITCH_SPEC, VERB_SWITCH_OUT)
SWITCH_THRU_BUTTON_ACTIONS = SWITCH_THRU_ACTIONS & SWITCH_BUTTON_ACTIONS
SWITCH_OUT_BUTTON_ACTIONS = SWITCH_OUT_ACTIONS & SWITCH_BUTTON_ACTIONS
# The two of those that arrive as a stick position rather than as a press. They latch: one
# throw per deflection, re-armed only once the stick comes back near center, so holding a
# stick over is a single push of the on-screen key rather than a burst of them.
SWITCH_AXIS_ACTIONS = axis_actions(_SWITCH_SPEC)
# Of the two face buttons only the one that throws a switch through fires a route -- A in the
# bundled profile, the button that confirms an entry in the catalog and so already reads as
# "do it". Y is not made a second way to say the one thing, a route having no un-fire for it to
# mean; it is claimed all the same and does nothing, which is the swallow the down and left
# stick deflections get and is taken for their reason: the panel has no engine in it, so a horn
# passed on would sound at whichever engine the panel held before the route was picked.
ROUTE_BUTTON_ACTIONS = _ROUTE_SPEC.yields_to_catalog
ROUTE_FIRE_ACTIONS = actions_with_verb(_ROUTE_SPEC, VERB_ROUTE_FIRE)
ROUTE_FIRE_BUTTON_ACTIONS = ROUTE_FIRE_ACTIONS & ROUTE_BUTTON_ACTIONS
ROUTE_SWALLOW_BUTTON_ACTIONS = ROUTE_BUTTON_ACTIONS - ROUTE_FIRE_ACTIONS
# The two of those that arrive as a stick position. They latch as the switch ones do, but
# the test is signed rather than absolute: only up (a positive throttle, the sticks being
# inverted in the profile) and right (a positive direction) fire. The other two deflections
# are still claimed, so a stick pulled back on a route panel cannot ramp an engine that is not
# there; they simply fire nothing.
ROUTE_AXIS_ACTIONS = axis_actions(_ROUTE_SPEC)
# Everything a panel showing a route takes: what fires it, plus what is swallowed so that it
# cannot reach an engine which is not there. That comes out equal to what a panel showing a
# switch takes -- the two panel types claim the same controls and differ in what those
# controls then do -- but each is read off its own context, so moving one of them cannot
# quietly unclaim a control.
ROUTE_CLAIMED_ACTIONS = bound_actions(_ROUTE_SPEC)
PANEL_COMMANDS = {
    "reset": "RESET",
    "horn": "BLOW_HORN_ONE",
    "bell": "RING_BELL",
    # The L1/R1 shoulder buttons open the engine's couplers: L1 the rear
    # coupler and R1 the front coupler.
    "front_coupler": "FRONT_COUPLER",
    "rear_coupler": "REAR_COUPLER",
    # Bound to the back paddles in the bundled profile. Each of these resolves for
    # both Legacy (TMCC2) and non-Legacy (TMCC1) engines/trains, so the same command
    # works regardless of control type. Volume is a relative step, so those two are
    # flagged repeat in the profile and re-send while held; the chatter commands are
    # one-shot.
    "volume_up": "VOLUME_UP",
    "volume_down": "VOLUME_DOWN",
    "engineer_chatter": "ENGINEER_CHATTER",
    "tower_chatter": "TOWER_CHATTER",
}
# What a D-pad direction may be bound to: its own four commands plus anything a button can
# send, there being no reason a direction should not ring the bell if that is what somebody
# wants of it.
DPAD_ACTIONS = {**DPAD_COMMANDS, **PANEL_COMMANDS}
# The A button runs the engine's "automatic sequence control": it sends the
# AUX1_OPTION_ONE command every repeat_interval (100 ms) for
# SEQUENCE_CONTROL_DURATION seconds, mirroring holding the physical AUX1
# button. AUX1_OPTION_ONE resolves for both Legacy (TMCC2) and non-Legacy
# (TMCC1) engines/trains, so the same command works regardless of control type.
SEQUENCE_CONTROL = "sequence_control"
SEQUENCE_CONTROL_COMMAND = "AUX1_OPTION_ONE"
SEQUENCE_CONTROL_DURATION = 3.1
# While the catalog panel is open, holding the D-pad up/down auto-repeats the
# highlighted-entry scroll. The first scroll fires immediately on press; the
# auto-repeat then only begins after the key has been held for
# CATALOG_SCROLL_INITIAL_DELAY seconds and thereafter advances one entry
# every CATALOG_SCROLL_REPEAT_INTERVAL seconds. These are deliberately slower
# than the 100 ms repeat_interval so catalog selection is not too quick to
# control.
CATALOG_SCROLL_INITIAL_DELAY = 0.5
CATALOG_SCROLL_REPEAT_INTERVAL = 0.2
# While the LCS configuration panel is up, that pane's stick and trackpad scroll its page --
# a page can be taller than the screen has room for, and the keys work the controls on it
# rather than the page itself; see DeckInputRouter._config_panel_scrolled.
#
# How fast a stick held over moves it: pixels a second at full deflection, and proportionally
# under that, so a stick eased over creeps and one pushed to its stop runs. The panel's window
# holds back 124px at the worst and a whole page of it is under 900px, so this crosses
# anything it can be asked to cross in about two seconds -- fast enough not to feel stuck,
# slow enough that a line can be stopped on. Unlike the catalog's scroll above, it is not
# slowed on purpose: a page moved too far is read by moving it back, where an entry stepped
# past is a thing to hunt for.
CONFIG_SCROLL_RATE = 360.0
# And how far the page moves when a finger is drawn the whole length of a trackpad. More than
# any page is tall, deliberately: a pad stroke is short and can be repeated, and a gesture
# that moves the page less than the finger reads as slipping rather than as dragging.
CONFIG_PAD_TRAVEL_PX = 800
# Profile buttons indices are *joystick* numbers (JOYBUTTONDOWN/ event.button), which
# is the only button numbering this module reads. SDL's game controller API numbers
# the same buttons differently (its fixed SDL_CONTROLLER_BUTTON_* enum: on the Deck,
# Steam is joystick 8 but controller 5) and exposes extras the joystick API may omit
# -- misc1 = the Deck's "..." button, paddle1-paddle4 = L4/R4/L5/R5. Those numbers
# are NOT usable here. scripts/deckinfo.py prints both, labeled, when a physical
# button's index needs identifying.
#
# Being *reported* is not the same as being *available*: pressing "..." opens Steam's
# Quick Settings panel and the app never sees the button, not even as a momentary press.
# Confirmed on-device -- a binding on index 15 does nothing at all. So "..." is unusable
# for anything: not as a chord modifier, and not as a plain button.
# Analog action for the L2/R2 triggers. While a trigger is held past its dead
# zone the router emits HORN_COMMAND every repeat_interval (100 ms).
# on_engine_command resolves the fallback list per engine generation: a
# Legacy engine sounds the Quilling Horn with the supplied intensity while a
# non-Legacy engine (TMCC/Cab-1/R100) falls through to the plain Blow Horn
# (intensity ignored).
QUILLING_HORN = "quilling_horn"
HORN_MAX_INTENSITY = 15
HORN_COMMAND = ["QUILLING_HORN", "BLOW_HORN_ONE"]
# Triggers (L2/R2) rest at one extreme and travel to the other, so they don't
# suffer from the resting jitter that the sticks do. They therefore use their
# own, much smaller dead zone than dead_zone (which the sticks need) so the
# horn responds almost as soon as the trigger leaves its resting position. It
# is kept just above zero as a guard against a trigger whose idle value drifts
# slightly off its resting extreme. Profiles may override it via
# trigger_dead_zone.
#
# This fallback assumes an *analog* trigger, where a responsive onset is the
# point. The bundled profile puts startup/shutdown on both triggers and the
# quilling horn on the trackpads, so it raises trigger_dead_zone to 0.10: a
# digital trigger loses nothing by needing more travel, and the extra margin
# keeps a resting value that drifts from reading as squeezed (and keeps the
# release threshold, trigger_dead_zone - hysteresis, off zero).
DEFAULT_TRIGGER_DEAD_ZONE = 0.02
# The Steam Deck trackpads surface through SDL's Game Controller *touchpad*
# events (CONTROLLERTOUCHPADDOWN/MOTION/UP), not the joystick API the rest of
# the provider uses, so they are captured through a separate controller-
# subsystem path. Each pad is identified by its touch_id (index 0 = left, 1 =
# right on the Steam Deck) and reports a finger position whose y runs 0.0
# (top) -> 1.0 (bottom). A profile touchpads section maps a pad index to the
# quilling_horn action so pulling a finger down the pad sounds the horn,
# mirroring the on-screen vertical horn slider.
TOUCHPAD_ACTIONS = {"quilling_horn"}
# Admin panel operations, reachable as L1 + a face button *only while the admin panel
# is on screen* -- the router drops them otherwise, so no chord can reboot or shut
# down the machine from an operating screen. Each maps to the TMCC1SyncCommandEnum
# member the panel's own buttons send, resolved GUI-side like the PANEL_COMMANDS above.
#
# NOTE: these are destructive, so a chord does not bypass the hold guard the panel's
# on-screen buttons impose. The press starts the matching button's own 3-second hold
# (hold_threshold, with its visible "Hold for 3 seconds" progress bar) and the command
# fires only once that completes; releasing either button first cancels it. A chord
# therefore gets the same dwell and the same feedback as a finger, with no second copy
# of the timing logic -- see _handle_admin_command.
ADMIN_COMMANDS = {
    "admin_quit": "QUIT",
    "admin_update": "UPDATE",
    "admin_reboot": "REBOOT",
    "admin_shutdown": "SHUTDOWN",
}
# While the admin panel is open, L1 is the chord modifier and opens no coupler, the
# same way R1 becomes the catalog-jump modifier while the catalog is open. Keyed by
# profile action so it follows whichever button carries the rear coupler.
ADMIN_CHORD_MODIFIER = "rear_coupler"
# Opens the controls help screen. Bound to L3 + R3 (click both sticks) in the bundled
# profile: every single button is taken, "..." never reaches the app, and a chord's first
# button still fires its own action -- so the modifier has to be one whose action is
# harmless. L3/R3 only move pane focus, where an R1 chord would open a real coupler.
# Global rather than per-pane: the bindings it lists are the same either side.
SHOW_CONTROLS = "show_controls"
# While the catalog panel is open, holding R1 turns D-pad up/down into a jump to the
# first/last entry instead of a one-entry scroll: R1+up jumps to the top, R1+down to
# the end. The jump only moves the highlight -- the user confirms the entry
# separately, so the catalog stays open.
#
# R1 is the modifier because it is delivered to the app reliably. The Deck's obvious
# modifier candidates are not: Steam consumes "..." (and the whole controller with it)
# for its Quick Access overlay, so neither that button nor any D-pad press reaches the
# app while it is held.
#
# While the catalog is open R1 does not also open its coupler -- browsing a catalog
# and uncoupling cars are never useful at the same moment, and this mirrors how the A
# button confirms the highlighted entry while the catalog is open rather than running
# its assigned action. L1 keeps its coupler throughout.
#
# Keyed by profile action rather than by button index, so the modifier follows
# whichever button a profile assigns the front coupler to.
CATALOG_JUMP_MODIFIER = "front_coupler"
# Fraction of the pad, measured from the top edge, treated as "off" so a finger
# resting at the very top does not sound the horn. Profiles may override it via
# touch_dead_zone.
DEFAULT_TOUCH_DEAD_ZONE = 0.05
# The throttle lever's lead. The first command of a stick gesture aims at where the lever
# will be this many seconds from now rather than where it is, so the ramp has somewhere to
# travel and the engine is visibly under way while the thumb is still on the stick. At the
# bundled throttle_rate of 36 steps a second, two seconds is a gap of about 70 steps.
DEFAULT_THROTTLE_LEAD_TIME = 2.0
# Past this a "lead" is no longer a lead but the whole speed range, which is the direct
# speed command the ramp exists to avoid.
THROTTLE_LEAD_TIME_MAX = 10.0
# The floor on how often a held stick may re-aim its lead once the lever has overrun it.
DEFAULT_THROTTLE_COMMIT_MIN_INTERVAL = 1.0
# How long a stick must be held still before the dwell policy sends what the lever has
# reached. Short enough that a deliberate pause reads as one, long enough that the travel
# through a position on the way to another one does not.
DEFAULT_THROTTLE_DWELL = 0.35
# Past this the pause is longer than the gestures it is meant to punctuate, and the policy
# is indistinguishable from committing on release alone.
THROTTLE_DWELL_MAX = 5.0
DEFAULT_PROFILE = Path(__file__).with_name("steam_deck_default.json")


class ThrottleCommit(Enum):
    """When a throttle gesture turns into a speed request.

    The stick moves the lever the same way under all three: what differs is only where in
    the gesture the command goes out. Selectable from the profile because which of them a
    given layout wants is a question about the feel of real hardware, and the answer is not
    the same for every operator.
    """

    # A command at the first deflection, aimed ahead of the lever, and one more when the
    # thumb comes off. The engine is visibly under way during the gesture, which is what a
    # model railroad needs and a simulator's virtual cab does not.
    LEAD = "lead"
    # Nothing until the thumb comes off. The lever travels silently and the one command is
    # for where it came to rest -- the strictest reading of "one gesture, one command".
    RELEASE = "release"
    # The settle command, plus one whenever the stick is held still for throttle_dwell. A
    # pause is read as "this is the speed I mean", so a long hold can be steered in stages
    # without letting go.
    DWELL = "dwell"


# ---------------------------------------------------------------------------
# Raw hidraw trackpad reader for the Steam Deck's built-in controller.
#
# SDL never surfaces the Deck's built-in trackpads as controller touchpads, so
# the CONTROLLERTOUCHPAD* events the provider listens for never fire on the
# Deck. As an alternative input path we read the controller's raw 64-byte HID
# input reports directly from its /dev/hidraw* node -- those reports carry
# absolute trackpad coordinates. A dedicated daemon thread performs the blocking
# reads and hands each report to the (single-threaded) provider through a
# thread-safe queue.Queue, keeping the reader fully decoupled from pygame. This
# mirrors the probe proven out in scripts/deckinfo.py.
# ---------------------------------------------------------------------------
_DECK_VID = 0x28DE
_DECK_PID = 0x1205  # Steam Deck built-in controller
# The same reports also carry every digital button, which is the only way to reach
# the back paddles. Steam Input decides what the SDL layer sees, and in Gaming Mode
# it hands the app a virtual pad on which an unbound paddle emits *nothing at all* --
# not a remapped button, not an unknown index. (Run from a Desktop Mode shell, SDL
# does report the physical device's 20 buttons, paddles included, which is what
# scripts/deckinfo.py sees. That path is not available to the app under Steam.)
# Reading the raw HID report bypasses Steam Input entirely.
#
# Bits measured with scripts/deckinfo.py, which names the byte and bit of any button
# pressed. The dict is keyed by the button index SDL uses for the same paddle on the
# physical device, so one profile binding covers both routes.
_DECK_PADDLE_BUTTONS = {
    16: (13, 1 << 2),  # R4
    17: (13, 1 << 1),  # L4
    18: (10, 1 << 0),  # R5
    19: (9, 1 << 7),  # L5
}
# Byte offsets into the Deck's 64-byte input "state" report. The report begins
# with 0x01 0x00 0x09 0x40 (unReportVersion=0x0001, ucType=0x09, ucLength=0x40).
# These offsets mirror the Linux hid-steam driver's decode.
_DECK_STATE_TYPE = 0x09
_DECK_TOUCH_BYTE = 10  # bit3 = left pad touched, bit4 = right pad touched
_DECK_LPAD_TOUCH_BIT = 1 << 3
_DECK_RPAD_TOUCH_BIT = 1 << 4
_DECK_LPAD_OFFSET = 16  # s16 LE x immediately followed by s16 LE y
_DECK_RPAD_OFFSET = 20  # s16 LE x immediately followed by s16 LE y
# Physical sticks, not Steam Input's virtual axes. Keys use the profile's joystick
# order (LX, LY, LT, RX, RY, RT); HID Y runs upward, opposite SDL's Y.
_DECK_STICK_AXES = {0: (48, 1), 1: (50, -1), 3: (52, 1), 4: (54, -1)}
_DECK_INPUT_TIMEOUT = 1.0
# The Deck reports each pad coordinate as a signed 16-bit value; the pad's y
# axis runs from +32767 at the top edge to -32768 at the bottom edge.
_DECK_PAD_MIN = -32768
_DECK_PAD_MAX = 32767
_DECK_PAD_RANGE = _DECK_PAD_MAX - _DECK_PAD_MIN
# The provider maps the left pad to touch_id 0 and the right pad to 1,
# matching the SDL touchpad indices the touchpads profile section uses.
_DECK_LEFT_TOUCH_ID = 0
_DECK_RIGHT_TOUCH_ID = 1


def _find_deck_hidraw_paths() -> list[str]:
    # Locate every /dev/hidraw* node that belongs to the Deck controller by
    # matching its VID/PID in the sysfs uevent (HID_ID=0003:000028DE:00001205).
    # Returns an empty list off the Deck (or anywhere without matching sysfs),
    # so the reader stays inert on non-Deck hardware.
    paths: list[str] = []
    hid_id = f":{_DECK_VID:08X}:{_DECK_PID:08X}".lower()
    for sys_path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent = os.path.join(sys_path, "device", "uevent")
        try:
            with open(uevent, encoding="ascii", errors="replace") as handle:
                text = handle.read().lower()
        except OSError:
            continue
        if hid_id in text:
            paths.append("/dev/" + os.path.basename(sys_path))
    return paths


def _decode_deck_pads(report: bytes) -> tuple[bool, tuple[int, int], bool, tuple[int, int]] | None:
    # Return (lpad_touched, (lx, ly), rpad_touched, (rx, ry)) for a Deck "state"
    # packet, or None for any other report type / a report too short to decode.
    if len(report) < _DECK_RPAD_OFFSET + 4:
        return None
    if report[0] != 0x01 or report[2] != _DECK_STATE_TYPE:
        return None
    touch = report[_DECK_TOUCH_BYTE]
    lpad_touched = bool(touch & _DECK_LPAD_TOUCH_BIT)
    rpad_touched = bool(touch & _DECK_RPAD_TOUCH_BIT)
    lx, ly = struct.unpack_from("<hh", report, _DECK_LPAD_OFFSET)
    rx, ry = struct.unpack_from("<hh", report, _DECK_RPAD_OFFSET)
    return lpad_touched, (lx, ly), rpad_touched, (rx, ry)


def _decode_deck_paddles(report: bytes) -> dict[int, bool] | None:
    # Return {button index: pressed} for the back paddles in a state packet, or
    # None for any other report type / a report too short to decode.
    if len(report) <= max(byte for byte, _mask in _DECK_PADDLE_BUTTONS.values()):
        return None
    if report[0] != 0x01 or report[2] != _DECK_STATE_TYPE:
        return None
    return {index: bool(report[byte] & mask) for index, (byte, mask) in _DECK_PADDLE_BUTTONS.items()}


def _decode_deck_controls(report: bytes) -> tuple[dict[int, float], tuple[int, int]] | None:
    """Physical sticks and D-pad from SDL's SteamDeckStatePacket_t wire layout."""
    if len(report) < 64 or report[:3] != b"\x01\x00\x09":
        return None
    axes = {}
    for axis, (offset, sign) in _DECK_STICK_AXES.items():
        raw = struct.unpack_from("<h", report, offset)[0]
        axes[axis] = sign * raw / (32768.0 if raw < 0 else 32767.0)
    buttons = report[9]
    hat = (int(bool(buttons & 0x02)) - int(bool(buttons & 0x04)), int(bool(buttons & 0x01)) - int(bool(buttons & 0x08)))
    return axes, hat


def _deck_pad_y_fraction(raw_y: int) -> float:
    # Convert a raw pad y (+32767 top .. -32768 bottom) into the 0.0 (top) ..
    # 1.0 (bottom) fraction _normalize_touch_y expects, so dragging a finger
    # *down* the pad increases the horn -- mirroring the on-screen vertical horn
    # slider.
    fraction = (_DECK_PAD_MAX - raw_y) / _DECK_PAD_RANGE
    return max(0.0, min(1.0, fraction))


class _HidrawTrackpadReader(threading.Thread):
    """Read 64-byte HID reports from one Deck hidraw node and queue them.

    The blocking os.read runs on its own daemon thread so it never stalls
    the provider's poll loop; each report (or a one-off error) is delivered via
    out_queue as ("report", path, bytes) or ("error", path, message).
    """

    def __init__(self, path: str, out_queue: "queue.Queue") -> None:
        super().__init__(name=f"hidraw:{path}", daemon=True)
        self._path = path
        self._queue = out_queue
        self._stop = threading.Event()
        self._fd: int | None = None

    def run(self) -> None:
        try:
            self._fd = os.open(self._path, os.O_RDONLY)
        except OSError as exc:
            self._queue.put(("error", self._path, f"cannot open ({exc}); a udev rule or root may be required"))
            return
        while not self._stop.is_set():
            try:
                report = os.read(self._fd, 64)
            except OSError as exc:
                if not self._stop.is_set():
                    self._queue.put(("error", self._path, f"read failed: {exc}"))
                break
            if report:
                self._queue.put(("report", self._path, report))

    def stop(self) -> None:
        self._stop.set()
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


class ProfileError(ValueError):
    pass


class ControllerUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class DeckAction:
    name: str
    target: Target
    value: float
    phase: str
    button: int | None = None
    # True when the CATALOG_JUMP_MODIFIER button (R1) was held as this action was
    # produced. Button and D-pad presses set it. The provider reports only the
    # physical fact that the modifier was held, so the router keeps sole ownership of
    # what is on screen -- the flag is ignored when the catalog is closed.
    jump_modifier: bool = False
    # Physical provenance is feedback metadata, not part of the command identity.
    touchpad: int | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class AxisBinding:
    action: str
    target: Target
    invert: bool = False
    trigger: bool = False


@dataclass(frozen=True)
class ButtonBinding:
    action: str
    target: Target
    repeat: bool = False
    # Seconds between re-sends while the button is held. None uses the profile's
    # global repeat_interval; set it per button where that rate is wrong for the
    # command (volume steps, say, want a slower cadence than the horn).
    repeat_interval: float | None = None


@dataclass(frozen=True)
class DpadBinding:
    """What one D-pad direction sends when nothing modal has taken the D-pad first.

    The catalog and the chooser still claim the D-pad ahead of this, as they always did: those
    are modal panels rather than remaps, and a direction that scrolled a list one moment and
    boosted an engine the next would be unusable.
    """

    action: str
    target: Target = "focused"
    repeat: bool = False


# The D-pad's behavior before it was bindable, kept as the default so a profile without a
# dpad section -- the bundled one until this change, and any hand-written one still --
# behaves exactly as it did: up boosts and down brakes, each repeating while held, and
# right/left raise and lower the smoke output one press at a time.
DEFAULT_DPAD: Mapping[str, DpadBinding] = {
    DPAD_UP: DpadBinding("boost", "focused", True),
    DPAD_DOWN: DpadBinding("brake", "focused", True),
    DPAD_RIGHT: DpadBinding("smoke_up", "focused"),
    DPAD_LEFT: DpadBinding("smoke_down", "focused"),
}


@dataclass(frozen=True)
class TouchpadBinding:
    action: str
    target: Target


@dataclass(frozen=True)
class ChordBinding:
    buttons: frozenset[int]
    action: str
    target: Target


@dataclass(frozen=True)
class ControlProfile:
    axes: Mapping[int, AxisBinding]
    buttons: Mapping[int, ButtonBinding]
    chords: tuple[ChordBinding, ...]
    dead_zone: float
    hysteresis: float
    throttle_rate: float
    repeat_interval: float
    direction_threshold: float
    trigger_dead_zone: float = DEFAULT_TRIGGER_DEAD_ZONE
    # How far ahead of the lever the first command of a gesture aims, in seconds of travel at
    # throttle_rate. Commanding where the lever already is would leave the ramp no room to
    # work: it would arrive at once and the momentum the ramp exists to show would not be
    # seen. Leading it gives the engine somewhere to be going while the thumb is still on the
    # stick, and the settle commit at the end of the gesture is what is authoritative.
    throttle_lead_time: float = DEFAULT_THROTTLE_LEAD_TIME
    # The floor on how often a held stick may re-aim that lead. Without it a lever that has
    # overrun its lead target would re-command every tick -- the very per-poll stream the
    # lever was introduced to stop.
    throttle_commit_min_interval: float = DEFAULT_THROTTLE_COMMIT_MIN_INTERVAL
    # Where in a throttle gesture the speed request goes out. See ThrottleCommit: the lever
    # travels identically under all three, and DWELL is the one that sends the lever's own
    # position -- what the handle is already showing -- rather than a projection ahead of it.
    throttle_commit: ThrottleCommit = ThrottleCommit.DWELL
    # How still, and for how long, a stick must be held for the DWELL policy to send what
    # the lever has reached. Ignored by the other two.
    throttle_dwell: float = DEFAULT_THROTTLE_DWELL
    # The hold at which a control bound to startup/shutdown emits its *_DELAYED action.
    long_press_seconds: float = LONG_PRESS_SECONDS
    touchpads: Mapping[int, TouchpadBinding] = field(default_factory=dict)
    touch_dead_zone: float = DEFAULT_TOUCH_DEAD_ZONE
    # The D-pad, which was hard-coded until it became as bindable as everything else. The
    # default is what it did before, so a profile that says nothing about it is unaffected.
    dpad: Mapping[str, DpadBinding] = field(default_factory=lambda: dict(DEFAULT_DPAD))
    # The per-panel-type remap tables, the Python defaults with the profile's contexts
    # section laid over them.
    contexts: Mapping[str, ContextSpec] = field(default_factory=lambda: dict(DEFAULT_CONTEXTS))

    ui: UiBindings = field(default_factory=UiBindings)

    def ui_action(self, context, action):
        if action.target == "global":
            return None
        return self.ui.action(context, action.name, action.button)

    @property
    def catalog_jump_modifier_buttons(self) -> frozenset[int]:
        # Button indices whose action makes them the catalog-jump modifier (R1 in the
        # bundled profile). Usually one, but a profile may bind several and any of
        # them held enables the jump.
        return self.ui.buttons_for("catalog", "jump_modifier", {i: b.action for i, b in self.buttons.items()})

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ControlProfile":
        dead_zone = cls._number(data, "dead_zone")
        hysteresis = cls._number(data, "hysteresis")
        throttle_rate = cls._number(data, "throttle_rate")
        repeat_interval = cls._number(data, "repeat_interval")
        direction_threshold = cls._number(data, "direction_threshold")
        trigger_dead_zone = (
            cls._number(data, "trigger_dead_zone") if "trigger_dead_zone" in data else DEFAULT_TRIGGER_DEAD_ZONE
        )
        touch_dead_zone = cls._number(data, "touch_dead_zone") if "touch_dead_zone" in data else DEFAULT_TOUCH_DEAD_ZONE
        long_press_seconds = (
            cls._number(data, "long_press_seconds") if "long_press_seconds" in data else LONG_PRESS_SECONDS
        )
        throttle_lead_time = (
            cls._number(data, "throttle_lead_time") if "throttle_lead_time" in data else DEFAULT_THROTTLE_LEAD_TIME
        )
        throttle_commit_min_interval = (
            cls._number(data, "throttle_commit_min_interval")
            if "throttle_commit_min_interval" in data
            else DEFAULT_THROTTLE_COMMIT_MIN_INTERVAL
        )
        throttle_dwell = cls._number(data, "throttle_dwell") if "throttle_dwell" in data else DEFAULT_THROTTLE_DWELL
        throttle_commit = cls._throttle_commit(data)
        if not 0.0 <= dead_zone < 1.0:
            raise ProfileError("dead_zone must be between 0 and 1")
        if not 0.0 <= trigger_dead_zone < 1.0:
            raise ProfileError("trigger_dead_zone must be between 0 and 1")
        if not 0.0 <= touch_dead_zone < 1.0:
            raise ProfileError("touch_dead_zone must be between 0 and 1")
        if not 0.0 <= hysteresis < dead_zone:
            raise ProfileError("hysteresis must be non-negative and less than dead_zone")
        if throttle_rate <= 0.0:
            raise ProfileError("throttle_rate must be positive")
        if not 0.02 <= repeat_interval <= 1.0:
            raise ProfileError("repeat_interval must be between 0.02 and 1 second")
        if not 0.0 <= throttle_lead_time <= THROTTLE_LEAD_TIME_MAX:
            raise ProfileError("throttle_lead_time must be between 0 and 10 seconds")
        if throttle_commit_min_interval < 0.0:
            raise ProfileError("throttle_commit_min_interval must be non-negative")
        if not 0.0 < throttle_dwell <= THROTTLE_DWELL_MAX:
            raise ProfileError("throttle_dwell must be greater than 0 and at most 5 seconds")
        if not dead_zone < direction_threshold <= 1.0:
            raise ProfileError("direction_threshold must be greater than dead_zone and at most 1")
        if not LONG_PRESS_SECONDS_MIN <= long_press_seconds <= LONG_PRESS_SECONDS_MAX:
            raise ProfileError("long_press_seconds must be between 0.1 and 5 seconds")
        if trigger_dead_zone <= hysteresis:
            # _normalize_trigger releases at trigger_dead_zone - hysteresis, floored at zero, so a
            # dead zone no bigger than the hysteresis collapses the release threshold to 0.0: the
            # trigger is only seen to let go at its exact resting extreme, and a resting value that
            # drifts reads as permanently squeezed. Loading still succeeds -- the profile may want
            # that -- but it says so rather than presenting later as stuck hardware.
            log.warning(
                "trigger_dead_zone %.3f is not above hysteresis %.3f: a squeezed trigger is only "
                "seen to let go at its exact resting value",
                trigger_dead_zone,
                hysteresis,
            )

        axes: dict[int, AxisBinding] = {}
        for raw_index, raw_binding in cls._mapping(data, "axes").items():
            index = cls._index(raw_index, "axis")
            action, target = cls._binding(raw_binding)
            trigger = bool(raw_binding.get("trigger", False))
            if action in AXIS_ACTIONS:
                if target not in ("left", "right"):
                    raise ProfileError(f"Axis {index} requires a fixed panel target")
            elif action in TRIGGER_BUTTON_ACTIONS or action in LONG_PRESS_ACTIONS:
                # A discrete action on an axis is only meaningful for a trigger,
                # which rests at one extreme and travels to the other; a stick
                # axis rests centered and cannot cleanly emulate a button. This
                # covers both the one-shot navigation actions and the
                # startup/shutdown actions that distinguish a short press from a
                # long press (L2/R2 acting as buttons rather than analog axes).
                if not trigger:
                    raise ProfileError(f"Axis {index} action {action!r} requires trigger to be true")
                cls._validate_action_target(action, target)
            else:
                raise ProfileError(f"Action {action!r} cannot be assigned to an axis")
            axes[index] = AxisBinding(
                action,
                target,
                bool(raw_binding.get("invert", False)),
                trigger,
            )

        buttons: dict[int, ButtonBinding] = {}
        for raw_index, raw_binding in cls._mapping(data, "buttons").items():
            index = cls._index(raw_index, "button")
            action, target = cls._binding(raw_binding)
            if action in AXIS_ACTIONS:
                raise ProfileError(f"Action {action!r} cannot be assigned to a button")
            cls._validate_action_target(action, target)
            repeat = bool(raw_binding.get("repeat", False))
            button_repeat_interval = None
            if "repeat_interval" in raw_binding:
                button_repeat_interval = cls._number(raw_binding, "repeat_interval")
                if not repeat:
                    raise ProfileError(f"Button {index} sets repeat_interval but is not flagged repeat")
                if not 0.02 <= button_repeat_interval <= 5.0:
                    raise ProfileError(f"Button {index} repeat_interval must be between 0.02 and 5 seconds")
            buttons[index] = ButtonBinding(action, target, repeat, button_repeat_interval)

        touchpads: dict[int, TouchpadBinding] = {}
        for raw_index, raw_binding in cls._mapping(data, "touchpads").items():
            index = cls._index(raw_index, "touchpad")
            action, target = cls._binding(raw_binding)
            if action not in TOUCHPAD_ACTIONS:
                raise ProfileError(f"Action {action!r} cannot be assigned to a touchpad")
            if target not in ("left", "right"):
                raise ProfileError(f"Touchpad {index} requires a fixed panel target")
            touchpads[index] = TouchpadBinding(action, target)

        # The D-pad. A profile that says nothing keeps what it always did; one that names a
        # direction replaces that direction alone, so a section binding only "left" leaves the
        # other three as they were. A direction bound to null is switched off.
        dpad: dict[str, DpadBinding] = dict(DEFAULT_DPAD)
        for raw_direction, raw_binding in cls._mapping(data, "dpad").items():
            name = DPAD_DIRECTIONS.get(str(raw_direction))
            if name is None:
                raise ProfileError(f"Unknown dpad direction: {raw_direction!r}")
            if raw_binding is None:
                dpad.pop(name, None)
                continue
            if not isinstance(raw_binding, Mapping):
                raise ProfileError(f"dpad {raw_direction} must be an object")
            action = raw_binding.get("action")
            if action not in DPAD_ACTIONS:
                raise ProfileError(f"Action {action!r} cannot be assigned to the dpad")
            target = raw_binding.get("target", "focused")
            if target not in ("left", "right", "focused"):
                raise ProfileError(f"dpad {raw_direction} requires a panel target")
            dpad[name] = DpadBinding(action, target, bool(raw_binding.get("repeat", False)))

        # The per-panel-type remap tables. Unlike everything above, a malformed entry here is
        # logged and skipped rather than raised: the tables are additive over Python defaults
        # that are already known good, so one bad line costs that line and not the profile.
        contexts = merge_contexts(
            data.get("contexts"),
            known_actions=(
                SUPPORTED_ACTIONS
                | set(LONG_PRESS_RUNTIME_ACTIONS)
                | set(DPAD_DIRECTIONS.values())
                | set(AXIS_DIRECTION_NAMES)
                | AXIS_VARIANT_ACTIONS
            ),
            protected_actions=PROTECTED_ACTIONS,
        )

        chords = []
        raw_chords = data.get("chords", [])
        if not isinstance(raw_chords, list):
            raise ProfileError("chords must be a list")
        for raw_chord in raw_chords:
            action, target = cls._binding(raw_chord)
            cls._validate_action_target(action, target)
            raw_buttons = raw_chord.get("buttons")
            if not isinstance(raw_buttons, list) or len(raw_buttons) < 2:
                raise ProfileError("A chord requires at least two buttons")
            buttons_set = frozenset(cls._index(button, "button") for button in raw_buttons)
            chords.append(ChordBinding(buttons_set, action, target))

        try:
            ui = UiBindings.from_dict(data.get("ui"), SUPPORTED_ACTIONS | set(DPAD_DIRECTIONS.values()))
        except ValueError as exc:
            raise ProfileError(str(exc)) from exc

        return cls(
            ui=ui,
            axes=axes,
            buttons=buttons,
            chords=tuple(chords),
            dead_zone=dead_zone,
            hysteresis=hysteresis,
            throttle_rate=throttle_rate,
            repeat_interval=repeat_interval,
            direction_threshold=direction_threshold,
            trigger_dead_zone=trigger_dead_zone,
            throttle_lead_time=throttle_lead_time,
            throttle_commit_min_interval=throttle_commit_min_interval,
            throttle_commit=throttle_commit,
            throttle_dwell=throttle_dwell,
            long_press_seconds=long_press_seconds,
            touchpads=touchpads,
            touch_dead_zone=touch_dead_zone,
            dpad=dpad,
            contexts=contexts,
        )

    @classmethod
    def load(cls, path: str | Path | None = None, *, fallback: bool = True) -> "ControlProfile":
        profile_path = Path(path).expanduser() if path else DEFAULT_PROFILE
        try:
            with profile_path.open(encoding="utf-8") as profile_file:
                return cls.from_dict(json.load(profile_file))
        except (OSError, json.JSONDecodeError, ProfileError, TypeError) as exc:
            if not fallback or profile_path == DEFAULT_PROFILE:
                raise ProfileError(f"Invalid controller profile {profile_path}: {exc}") from exc
            log.warning("Invalid controller profile %s; using bundled default: %s", profile_path, exc)
            return cls.load(DEFAULT_PROFILE, fallback=False)

    @staticmethod
    def _number(data: Mapping[str, Any], key: str) -> float:
        value = data.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ProfileError(f"{key} must be numeric")
        return float(value)

    @staticmethod
    def _throttle_commit(data: Mapping[str, Any]) -> ThrottleCommit:
        # Named in the profile by the enum's value ("lead", "release", "dwell") rather than
        # by its member, so what an operator writes is the word the help screen and this
        # module's documentation use. A profile saying nothing gets DWELL -- the same answer
        # the bundled profile writes out, so "the default" means one thing in both places.
        raw = data.get("throttle_commit")
        if raw is None:
            return ThrottleCommit.DWELL
        try:
            return ThrottleCommit(str(raw).strip().lower())
        except ValueError as exc:
            known = ", ".join(policy.value for policy in ThrottleCommit)
            raise ProfileError(f"Unknown throttle_commit: {raw!r} (expected one of {known})") from exc

    @staticmethod
    def _mapping(data: Mapping[str, Any], key: str) -> Mapping:
        value = data.get(key, {})
        if not isinstance(value, Mapping):
            raise ProfileError(f"{key} must be an object")
        return value

    @staticmethod
    def _index(value: Any, label: str) -> int:
        try:
            index = int(value)
        except (TypeError, ValueError) as exc:
            raise ProfileError(f"Invalid {label} index: {value!r}") from exc
        if index < 0:
            raise ProfileError(f"Invalid {label} index: {value!r}")
        return index

    @staticmethod
    def _binding(data: Any) -> tuple[str, Target]:
        if not isinstance(data, Mapping):
            raise ProfileError("A control binding must be an object")
        action = data.get("action")
        target = data.get("target")
        if action not in SUPPORTED_ACTIONS:
            raise ProfileError(f"Unknown action: {action!r}")
        if target not in ("left", "right", "focused", "global"):
            raise ProfileError(f"Unknown target: {target!r}")
        return action, target

    @staticmethod
    def _validate_action_target(action: str, target: Target) -> None:
        if action == "halt" and target != "global":
            raise ProfileError("halt must target global")
        if action.startswith("focus_") and target != "global":
            raise ProfileError(f"{action} must target global")
        if action in LONG_PRESS_ACTIONS and target not in ("left", "right", "focused"):
            raise ProfileError(f"{action} must target a panel")
        if action == SHOW_CONTROLS and target != "global":
            raise ProfileError(f"{SHOW_CONTROLS} must target global")


class SteamDeckInputProvider:
    def __init__(
        self,
        profile: ControlProfile,
        *,
        pygame_module=None,
        clock: Callable[[], float] | None = None,
        fires_on_press: Callable[[Target], bool] | None = None,
    ) -> None:
        self.profile = profile
        self._pygame = pygame_module
        self._clock = clock or time.monotonic
        # Resolves whether the panel a binding targets is showing a track switch or a route,
        # so a trigger bound to startup/shutdown can work that panel on the squeeze instead
        # of waiting for the release. Supplied by the router, which owns the panel lookup;
        # None means every panel holds an engine, which is what the profile-only tests and
        # any non-landscape caller want.
        self._fires_on_press = fires_on_press
        self._ui_resolver: Callable[[DeckAction], bool] | None = None
        self._ui_held_buttons: set[int] = set()
        self._joysticks: dict[int, Any] = {}
        # The optional pygame._sdl2.controller module used to open devices as
        # game controllers (required for touchpad events); None when SDL's
        # game-controller support is unavailable.
        self._controller_module: Any = None
        # Devices opened as SDL game controllers so their touchpad events fire;
        # kept separate from the joystick handles above.
        self._controllers: dict[int, Any] = {}
        # Per-pad finger tracking: touch_id -> {finger_index: y}. A pad's horn
        # sounds while it has at least one finger and stops when the last lifts.
        self._touch_fingers: dict[int, dict[int, float]] = {}
        self._active_axes: set[int] = set()
        # Discrete actions bound to analog triggers (L2/R2) fire once per
        # squeeze; this tracks which trigger axes are currently engaged so the
        # command is emitted only on the rising edge.
        self._trigger_pressed: set[int] = set()
        # When a trigger carries a startup/shutdown (long-press) action it
        # behaves like the equivalent button: this records when each such
        # trigger was squeezed so the release can tell a short press from a long
        # one.
        self._trigger_long_press_pressed_at: dict[int, float] = {}
        # The trigger axes whose hold has already passed the long-press threshold and
        # so have had their delayed command sent while still squeezed. Their
        # release adds nothing.
        self._trigger_long_press_fired: set[int] = set()
        self._held_buttons: set[int] = set()
        # Indices already reported as unbound, so the discovery log names each button
        # once rather than on every press. This runs inside the Tk-driven poll, which
        # is also the thread servicing the touch screen, so it must stay bounded.
        self._logged_unbound: set[int] = set()
        self._fired_chords: set[ChordBinding] = set()
        self._hat_y = 0
        self._hat_x = 0
        self._long_press_buttons = {
            index for index, binding in profile.buttons.items() if binding.action in LONG_PRESS_ACTIONS
        }
        self._long_press_pressed_at: dict[int, float] = {}
        # The same for buttons: those already reported as a hold, whose release
        # is therefore a no-op.
        self._long_press_fired: set[int] = set()
        self._long_press_chorded: set[int] = set()
        # Long-press diagnostics, gathered only under -debug (see DIAG): when the last poll
        # ran, the gap since the one before it, and -- for as long as a control is held --
        # how many polls have run and the widest gap between two of them. Along with when
        # each trigger axis was last traced, so a squeeze reports its travel at a readable
        # cadence rather than once per axis event. None of it is cleared with the press state
        # on a stop or a disconnect: every number is recomputed from the next poll, and a
        # trace cadence means nothing beyond the axis it belongs to.
        self._diag_poll_at: float | None = None
        self._diag_poll_gap = 0.0
        self._diag_poll_worst_gap = 0.0
        self._diag_polls = 0
        self._diag_trigger_at: dict[int, float] = {}
        # Raw hidraw trackpad reader state (Steam Deck built-in pads). On the
        # Deck SDL never delivers the built-in trackpads as controller touchpad
        # events, so their reports are read directly from /dev/hidraw* on a
        # background thread and translated into the same quilling_horn touch
        # actions in poll(). All inert off the Deck / when no pad is bound.
        self._hidraw_queue: queue.Queue | None = None
        self._hidraw_readers: list[_HidrawTrackpadReader] = []
        # touch_id -> whether the pad currently has a finger down, so a release
        # is emitted exactly once when the finger lifts.
        self._hidraw_pad_touched: dict[int, bool] = {}
        # Last seen pressed/released state of each back paddle, so only edges are
        # emitted from the stream of HID reports.
        self._hidraw_buttons: dict[int, bool] = {}
        # Once native reports arrive, Steam's virtual sticks/D-pad are no longer
        # authoritative: a trackpad can be mapped to either by the user's Steam layout.
        self._native_deck_active = False
        self._native_deck_axes: dict[int, float] = {}
        self._native_deck_report_at: float | None = None
        # hidraw nodes whose open/read error has already been logged, so a
        # permission problem is reported once rather than every poll.
        self._hidraw_errors: set[str] = set()
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        sdl_environment = {
            "SDL_VIDEODRIVER": os.environ.get("SDL_VIDEODRIVER"),
            "SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS": os.environ.get("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"),
        }
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"
        try:
            if self._pygame is None:
                os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
                self._pygame = importlib.import_module("pygame")
            self._pygame.display.init()
            self._pygame.joystick.init()
            # Initialize the SDL game-controller subsystem alongside the
            # joystick subsystem so the Steam Deck trackpads emit touchpad
            # events. It is optional: if the pygame._sdl2.controller module is
            # unavailable the horn simply loses its trackpad source while all
            # other (joystick) controls keep working.
            self._init_controller_subsystem()
            controller_events = [
                self._pygame.JOYAXISMOTION,
                self._pygame.JOYBUTTONDOWN,
                self._pygame.JOYBUTTONUP,
                self._pygame.JOYHATMOTION,
                self._pygame.JOYDEVICEADDED,
                self._pygame.JOYDEVICEREMOVED,
            ]
            for name in (
                "CONTROLLERTOUCHPADDOWN",
                "CONTROLLERTOUCHPADMOTION",
                "CONTROLLERTOUCHPADUP",
            ):
                event_type = getattr(self._pygame, name, None)
                if event_type is not None:
                    controller_events.append(event_type)
            self._pygame.event.set_blocked(None)
            self._pygame.event.set_allowed(controller_events)
            for device_index in range(self._pygame.joystick.get_count()):
                self._add_device(device_index)
            self._start_hidraw_readers()
            self._started = True
        except ImportError as exc:
            raise ControllerUnavailable("pygame is not installed; touch controls remain available") from exc
        except RuntimeError as exc:
            raise ControllerUnavailable(f"SDL controller initialization failed: {exc}") from exc
        finally:
            for name, value in sdl_environment.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def _init_controller_subsystem(self) -> None:
        # Locate the optional pygame._sdl2.controller module and initialize it
        # so devices can be opened as game controllers (a prerequisite for
        # touchpad events). Prefer importing the submodule of whatever pygame
        # package we are using; fall back to an already-attached _sdl2
        # attribute (used by the tests' fake pygame). Any failure simply leaves
        # the trackpad horn disabled without affecting the joystick controls.
        self._controller_module = None
        controller = None
        module_name = getattr(self._pygame, "__name__", None)
        if module_name:
            try:
                controller = importlib.import_module(f"{module_name}._sdl2.controller")
            except ImportError:
                controller = None
        if controller is None:
            controller = getattr(getattr(self._pygame, "_sdl2", None), "controller", None)
        if controller is None:
            log.info("SDL game-controller touchpad support unavailable; trackpad horn disabled")
            return
        try:
            controller.init()
        except (RuntimeError, AttributeError) as exc:
            log.warning("Unable to initialize SDL game-controller subsystem: %s", exc)
            return
        self._controller_module = controller

    def _start_hidraw_readers(self) -> None:
        # Start a background reader per Steam Deck hidraw node so the built-in
        # trackpads can drive the horn even though SDL never surfaces them as
        # controller touchpads. This only does anything when a pad is actually
        # bound to an action *and* a Deck controller is present, so it stays
        # completely inert on other hardware (_find_deck_hidraw_paths returns
        # nothing there).
        if not self.profile.touchpads:
            return
        paths = _find_deck_hidraw_paths()
        if not paths:
            return
        self._hidraw_queue = queue.Queue()
        for path in paths:
            reader = _HidrawTrackpadReader(path, self._hidraw_queue)
            reader.start()
            self._hidraw_readers.append(reader)
        log.debug("Reading Steam Deck trackpads directly from hidraw: %s", ", ".join(paths))

    def _stop_hidraw_readers(self) -> None:
        for reader in self._hidraw_readers:
            reader.stop()
        self._hidraw_readers.clear()
        self._hidraw_queue = None
        self._hidraw_pad_touched.clear()
        self._hidraw_buttons.clear()
        self._hidraw_errors.clear()
        self._native_deck_active = False
        self._native_deck_axes.clear()
        self._native_deck_report_at = None

    def _drain_hidraw_pads(self) -> list[DeckAction]:
        # Translate any queued Deck HID reports into the same quilling_horn
        # touch actions the SDL touchpad path produces. Each report carries both
        # pads' current touch state and coordinates, so only the most recent one
        # per node matters: drain the queue, keep the latest, then diff it
        # against the last-known touch state to emit motion while a finger is
        # down and a single release when it lifts.
        if self._hidraw_queue is None:
            return []
        latest: dict[str, bytes] = {}
        while True:
            try:
                kind, path, payload = self._hidraw_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "error":
                if path not in self._hidraw_errors:
                    self._hidraw_errors.add(path)
                    log.warning("Steam Deck trackpad hidraw %s: %s", path, payload)
                continue
            latest[path] = payload
        actions: list[DeckAction] = []
        for payload in latest.values():
            actions.extend(self._hidraw_paddle_actions(payload))
            controls = _decode_deck_controls(payload)
            if controls is not None:
                actions.extend(self._native_deck_control_actions(*controls))
            decoded = _decode_deck_pads(payload)
            if decoded is None:
                continue
            lpad_touched, (_lx, ly), rpad_touched, (_rx, ry) = decoded
            actions.extend(self._hidraw_pad_action(_DECK_LEFT_TOUCH_ID, lpad_touched, ly))
            actions.extend(self._hidraw_pad_action(_DECK_RIGHT_TOUCH_ID, rpad_touched, ry))
        if (
            self._native_deck_report_at is not None
            and self._clock() - self._native_deck_report_at > _DECK_INPUT_TIMEOUT
        ):
            # Fail closed if the reader stops: never resume Steam-emulated throttle
            # input, and never leave a native throttle or horn held indefinitely.
            self._native_deck_report_at = None
            self._native_deck_axes.clear()
            self._active_axes.clear()
            self._hat_x = self._hat_y = 0
            actions.append(DeckAction("disconnect", "global", 0.0, "disconnected"))
        return actions

    def _native_deck_control_actions(self, axes: dict[int, float], hat: tuple[int, int]) -> list[DeckAction]:
        actions = []
        if not self._native_deck_active and (
            self._active_axes.intersection(_DECK_STICK_AXES) or self._hat_x or self._hat_y
        ):
            # Cancel, rather than settle/commit, a virtual gesture that arrived
            # before the first native report. The physical controls start fresh.
            actions.append(DeckAction("disconnect", "global", 0.0, "disconnected"))
            self._active_axes.difference_update(_DECK_STICK_AXES)
            self._hat_x = self._hat_y = 0
        self._native_deck_active = True
        self._native_deck_report_at = self._clock()
        for axis, raw in axes.items():
            previous = self._native_deck_axes.get(axis, 0.0)
            self._native_deck_axes[axis] = raw
            binding = self.profile.axes.get(axis)
            if binding is None or binding.trigger or (raw == previous and axis not in self._active_axes):
                continue
            value = self._normalize_axis(axis, raw)
            if binding.invert:
                value = -value
            actions.append(DeckAction(binding.action, binding.target, value, "changed"))
        actions.extend(self._hat_actions(hat))
        return actions

    def _uses_native_deck_controls(self, event) -> bool:
        if not self._native_deck_active:
            return False
        joystick = self._joysticks.get(getattr(event, "instance_id", None))
        if joystick is None:
            return False
        name = joystick.get_name().lower()
        if "steam deck" in name or "steam virtual gamepad" in name:
            return True
        # SDL may substitute a display name; the GUID still contains Valve's VID
        # and either the Deck PID or Steam Input's virtual-gamepad PID.
        guid = joystick.get_guid().lower() if hasattr(joystick, "get_guid") else ""
        return guid[8:16] == "de280000" and guid[16:24] in {"05120000", "ff110000"}

    def _hidraw_paddle_actions(self, payload: bytes) -> list[DeckAction]:
        # Turn the paddle bits of one report into press/release actions, feeding them
        # through the same _button_actions path the SDL buttons use so a paddle is
        # bound, repeated and chorded exactly like any other button. Only edges are
        # emitted; a held paddle produces nothing until it changes.
        pressed_by_index = _decode_deck_paddles(payload)
        if pressed_by_index is None:
            return []
        actions: list[DeckAction] = []
        for index, pressed in pressed_by_index.items():
            if self._hidraw_buttons.get(index) == pressed:
                continue
            self._hidraw_buttons[index] = pressed
            actions.extend(self._button_actions(index, pressed))
        return actions

    def _hidraw_pad_action(self, touch_id: int, touched: bool, raw_y: int) -> list[DeckAction]:
        # Bridge one pad's raw HID state into the existing touch handlers so the
        # horn behaves identically to the SDL touchpad path: a bound, touched pad
        # feeds its vertical fraction through _touch_moved (finger 0), and a lift
        # emits a single _touch_up.
        if self.profile.touchpads.get(touch_id) is None:
            return []
        if touched:
            self._hidraw_pad_touched[touch_id] = True
            return self._touch_moved(touch_id, 0, _deck_pad_y_fraction(raw_y))
        if self._hidraw_pad_touched.get(touch_id):
            self._hidraw_pad_touched[touch_id] = False
            return self._touch_up(touch_id, 0)
        return []

    def stop(self) -> None:
        self._stop_hidraw_readers()
        for joystick in self._joysticks.values():
            try:
                joystick.quit()
            except RuntimeError:
                pass
        self._joysticks.clear()
        for controller in self._controllers.values():
            try:
                controller.quit()
            except (RuntimeError, AttributeError):
                pass
        self._controllers.clear()
        self._touch_fingers.clear()
        self._active_axes.clear()
        self._trigger_pressed.clear()
        self._trigger_long_press_pressed_at.clear()
        self._trigger_long_press_fired.clear()
        self._held_buttons.clear()
        self._ui_held_buttons.clear()
        self._fired_chords.clear()
        self._hat_y = 0
        self._hat_x = 0
        self._long_press_pressed_at.clear()
        self._long_press_fired.clear()
        self._long_press_chorded.clear()
        self._started = False

    def poll(self) -> list[DeckAction]:
        if self._pygame is None:
            return []
        # Before anything is drained, so a press this poll is about to see can report how
        # late the poll that will time it ran. Inert unless -debug is on.
        self._diag_poll()
        # The Steam Deck trackpads arrive as SDL game-controller touchpad
        # events. Resolve their (optional) type constants once so the decode
        # branches below never touch a missing attribute on an older SDL/pygame
        # build or on the joystick-only test fakes.
        touch_down = getattr(self._pygame, "CONTROLLERTOUCHPADDOWN", None)
        touch_motion = getattr(self._pygame, "CONTROLLERTOUCHPADMOTION", None)
        touch_up = getattr(self._pygame, "CONTROLLERTOUCHPADUP", None)
        # On the Steam Deck the built-in trackpads never arrive as SDL touchpad
        # events, so fold in any pad motion read directly from hidraw first (a
        # no-op on other hardware / when no reader is running).
        actions: list[DeckAction] = self._drain_hidraw_pads()
        for event in self._pygame.event.get():
            if event.type == self._pygame.JOYAXISMOTION:
                if event.axis in _DECK_STICK_AXES and self._uses_native_deck_controls(event):
                    continue
                binding = self.profile.axes.get(event.axis)
                if binding is not None:
                    if binding.action in TRIGGER_BUTTON_ACTIONS:
                        actions.extend(self._trigger_button_actions(event.axis, binding, float(event.value)))
                    elif binding.action in LONG_PRESS_ACTIONS:
                        if self._target_fires_on_press(binding):
                            # The panel is showing a track switch or a route, so this trigger
                            # throws or fires it rather than starting or shutting down an
                            # engine: act on the squeeze, and leave the short-vs-held
                            # distinction (which only exists to pick a startup/shutdown
                            # dialog) out of it.
                            actions.extend(self._trigger_button_actions(event.axis, binding, float(event.value)))
                        else:
                            actions.extend(self._trigger_long_press_actions(event.axis, binding, float(event.value)))
                    else:
                        if binding.trigger:
                            value = self._normalize_trigger(event.axis, float(event.value))
                            if binding.invert:
                                value = 1.0 - value if value else 0.0
                        else:
                            value = self._normalize_axis(event.axis, float(event.value))
                            if binding.invert:
                                value = -value
                        actions.append(DeckAction(binding.action, binding.target, value, "changed"))
            elif event.type in (self._pygame.JOYBUTTONDOWN, self._pygame.JOYBUTTONUP):
                actions.extend(self._button_actions(event.button, event.type == self._pygame.JOYBUTTONDOWN))
            elif event.type == self._pygame.JOYHATMOTION:
                if not self._uses_native_deck_controls(event):
                    actions.extend(self._hat_actions(event.value))
            elif event.type == self._pygame.JOYDEVICEADDED:
                self._add_device(event.device_index)
            elif event.type == self._pygame.JOYDEVICEREMOVED:
                self._remove_device(event.instance_id)
                actions.append(DeckAction("disconnect", "global", 0.0, "disconnected"))
            elif touch_up is not None and event.type == touch_up:
                # A finger lifted from a trackpad; the horn keeps sounding while
                # other fingers remain and stops when the last one lifts.
                actions.extend(self._touch_up(event.touch_id, event.finger))
            elif (touch_down is not None and event.type == touch_down) or (
                touch_motion is not None and event.type == touch_motion
            ):
                # A finger touched or moved on a trackpad; the horn fraction
                # tracks its absolute vertical position (top ~ off, bottom ~ full).
                actions.extend(self._touch_moved(event.touch_id, event.finger, float(event.y)))
        # Last, because nothing in the event stream reports the passing of time: a
        # startup/shutdown held past the profile's long-press threshold is heard here, on the poll that
        # crosses the threshold, rather than waiting for a release that may be seconds away.
        actions.extend(self._held_long_press_actions())
        return actions

    def set_ui_resolver(self, resolver: Callable[[DeckAction], bool]) -> None:
        """Let navigation keys bypass command hold timing in the active UI context."""
        self._ui_resolver = resolver

    def capability_warnings(self, *, axis_count: int, button_count: int) -> str:
        warnings = [f"axis {axis}" for axis in self.profile.axes if axis >= axis_count]
        configured_buttons = set(self.profile.buttons) | self.profile.ui.button_indices
        for chord in self.profile.chords:
            configured_buttons.update(chord.buttons)
        # The back paddles are served by the raw HID reader, not SDL, so they are
        # available even though Steam Input keeps them out of the button count.
        configured_buttons -= set(_DECK_PADDLE_BUTTONS)
        warnings.extend(f"button {button}" for button in sorted(configured_buttons) if button >= button_count)
        return ", ".join(warnings)

    def _normalize_axis(self, axis: int, value: float) -> float:
        magnitude = abs(value)
        if axis in self._active_axes:
            if magnitude <= self.profile.dead_zone - self.profile.hysteresis:
                self._active_axes.discard(axis)
                return 0.0
        elif magnitude <= self.profile.dead_zone:
            return 0.0
        else:
            self._active_axes.add(axis)
        scaled = max(0.0, (magnitude - self.profile.dead_zone) / (1.0 - self.profile.dead_zone))
        return math.copysign(min(1.0, scaled), value) if scaled else 0.0

    def _normalize_trigger(self, axis: int, value: float) -> float:
        # SDL analog triggers rest at -1.0 and travel to +1.0 when fully
        # depressed, unlike sticks that rest centered at 0.0. Map that [-1, +1]
        # travel onto [0, 1]. Triggers use their own, much smaller
        # trigger_dead_zone (rather than the stick dead_zone) so the horn
        # responds almost as soon as the trigger leaves its resting position,
        # while still guarding against a released trigger whose idle value
        # drifts slightly off -1.0.
        fraction = (value + 1.0) / 2.0
        fraction = max(0.0, min(1.0, fraction))
        dead_zone = self.profile.trigger_dead_zone
        release = max(0.0, dead_zone - self.profile.hysteresis)
        if axis in self._active_axes:
            if fraction <= release:
                self._active_axes.discard(axis)
                return 0.0
        elif fraction <= dead_zone:
            return 0.0
        else:
            self._active_axes.add(axis)
        scaled = (fraction - dead_zone) / (1.0 - dead_zone)
        return min(1.0, max(0.0, scaled))

    def _trigger_button_actions(self, axis: int, binding: AxisBinding, value: float) -> list[DeckAction]:
        # A discrete action (e.g. focus_left/focus_right) bound to an analog
        # trigger fires once each time the trigger is squeezed past its dead
        # zone. _normalize_trigger applies the trigger dead zone and hysteresis
        # (returning 0.0 while the trigger rests), so any non-zero fraction
        # means the trigger is engaged. The command is emitted only on the
        # rising edge; the trigger must return to its resting position before
        # it can fire again.
        fraction = self._normalize_trigger(axis, value)
        if fraction > 0.0:
            if axis in self._trigger_pressed:
                return []
            self._trigger_pressed.add(axis)
            return [DeckAction(binding.action, binding.target, 1.0, "pressed")]
        self._trigger_pressed.discard(axis)
        # A trigger whose panel took a switch or a route while it was squeezed was timed as
        # a long press on the way down and comes back here on the way up. Drop that timing
        # with the release rather than leaving a startup/shutdown waiting to fire at a panel
        # that has since acted on the squeeze.
        pressed_at = self._trigger_long_press_pressed_at.pop(axis, None)
        fired = axis in self._trigger_long_press_fired
        self._trigger_long_press_fired.discard(axis)
        if pressed_at is not None or fired:
            self._diag("hold", f"dropped axis={axis} fired={fired}; the panel acted on the squeeze")
        return []

    def _trigger_long_press_actions(self, axis: int, binding: AxisBinding, value: float) -> list[DeckAction]:
        # A startup/shutdown action bound to an analog trigger makes the trigger
        # behave like the equivalent button: squeezing it past the dead zone is
        # a press and letting it return to rest is a release. As with the
        # button, the command is emitted once and distinguishes a short press
        # (*_IMMEDIATE, on the release) from a hold of at least the profile's
        # long_press_seconds (*_DELAYED, sent by _held_long_press_actions as
        # soon as the hold reaches it, which leaves this release with nothing to
        # add). _normalize_trigger applies the trigger dead zone and hysteresis,
        # so any non-zero fraction means the trigger is engaged.
        fraction = self._normalize_trigger(axis, value)
        self._diag_trigger(axis, value, fraction)
        immediate, delayed = LONG_PRESS_ACTIONS[binding.action]
        if fraction > 0.0:
            if axis in self._trigger_pressed:
                return []
            self._trigger_pressed.add(axis)
            self._trigger_long_press_pressed_at[axis] = self._clock()
            self._trigger_long_press_fired.discard(axis)
            self._diag(
                "hold",
                f"squeeze axis={axis} action={binding.action} threshold={self._long_press_seconds:.3f}s "
                f"{self._diag_cadence()}",
            )
            return []
        if axis not in self._trigger_pressed:
            return []
        self._trigger_pressed.discard(axis)
        pressed_at = self._trigger_long_press_pressed_at.pop(axis, None)
        if axis in self._trigger_long_press_fired:
            self._trigger_long_press_fired.discard(axis)
            self._diag("hold", f"release axis={axis} emitted nothing; the hold already reported")
            return []
        if pressed_at is None:
            return []
        # The threshold is still tested here as well as in the poll sweep: a poll that ran
        # late enough to see the squeeze and the release together never had a chance to
        # report the hold on its own, and a hold is what it was.
        held = self._clock() - pressed_at
        name = delayed if held >= self._long_press_seconds else immediate
        self._diag(
            "hold",
            f"release axis={axis} action={name} held={held:.3f}s threshold={self._long_press_seconds:.3f}s "
            f"{self._diag_cadence()}",
        )
        return [DeckAction(name, binding.target, 1.0, "pressed")]

    @property
    def _long_press_seconds(self) -> float:
        """The hold, in seconds, this profile asks for on a startup/shutdown control.

        Read through the profile at every decision point and in every diagnostic, so the
        threshold acted on and the threshold reported cannot drift apart.
        """
        return self.profile.long_press_seconds

    def _held_long_press_actions(self) -> list[DeckAction]:
        """The *_DELAYED commands for controls that have just been held long enough.

        Called from poll() rather than from the release so the engine hears the delayed
        startup or shutdown the moment the hold passes the profile's long_press_seconds: the operator
        gets the dialog while still holding the trigger, and letting go adds nothing. A
        press let go before then still reports its *_IMMEDIATE command on the release,
        which remains the only way a short press can be told apart from a hold.
        """
        if not self._long_press_pressed_at and not self._trigger_long_press_pressed_at:
            # Nothing is being held, which is the usual case: leave the clock unread rather
            # than time a poll that has nothing to time.
            return []
        now = self._clock()
        actions: list[DeckAction] = []
        for button, pressed_at in self._long_press_pressed_at.items():
            # A button that took part in a chord while held has already given up its
            # startup/shutdown to that chord, as it would have on the release.
            if button in self._long_press_fired or button in self._long_press_chorded:
                continue
            if now - pressed_at < self._long_press_seconds:
                continue
            binding = self.profile.buttons.get(button)
            if binding is None or binding.action not in LONG_PRESS_ACTIONS:
                continue
            self._long_press_fired.add(button)
            _immediate, delayed = LONG_PRESS_ACTIONS[binding.action]
            self._diag(
                "hold",
                f"fired button={button} action={delayed} held={now - pressed_at:.3f}s "
                f"threshold={self._long_press_seconds:.3f}s {self._diag_cadence()}",
            )
            actions.append(DeckAction(delayed, binding.target, 1.0, "pressed", button))
        for axis, pressed_at in self._trigger_long_press_pressed_at.items():
            if axis in self._trigger_long_press_fired:
                continue
            if now - pressed_at < self._long_press_seconds:
                continue
            binding = self.profile.axes.get(axis)
            if binding is None or binding.action not in LONG_PRESS_ACTIONS:
                continue
            self._trigger_long_press_fired.add(axis)
            _immediate, delayed = LONG_PRESS_ACTIONS[binding.action]
            self._diag(
                "hold",
                f"fired axis={axis} action={delayed} held={now - pressed_at:.3f}s "
                f"threshold={self._long_press_seconds:.3f}s {self._diag_cadence()}",
            )
            actions.append(DeckAction(delayed, binding.target, 1.0, "pressed"))
        return actions

    def _diag(self, event: str, detail: str) -> None:
        """Write one long-press diagnostic line, under PyTrain's -debug flag.

        Nothing traced here can be worked out after the fact -- what a hold measured, how
        late the poll that timed it ran, what a trigger's raw value was on the way back to
        rest -- so each decision point reports the numbers it acted on. See DIAG.
        """
        if not log.isEnabledFor(logging.DEBUG):
            return
        log.debug("%s[%s] %s", DIAG, event, detail)

    def _diag_poll(self) -> None:
        """Note this poll for the diagnostics: the gap since the last one, and the count.

        A hold is timed from the poll that drains the press rather than from the event that
        arrived, so what says whether a hold measured what the operator felt is how the polls
        fell around it. The counts cover one hold and start again with the next.

        Timed by time.monotonic() rather than by the injected clock: gathering diagnostics
        must not consume a canned test clock, and on the Deck the two are the same function.

        The cadence starts cold when -debug is turned on mid-session. Nothing is gathered
        while the gate is closed, so the first poll after it opens has no previous poll to
        measure against and the next deckpress line reports polls=1 gap=0.000s. That is a
        missing history, not a stall; the previous is None branch below is what produces it.
        """
        if not log.isEnabledFor(logging.DEBUG):
            return
        now = time.monotonic()
        previous = self._diag_poll_at
        self._diag_poll_at = now
        self._diag_poll_gap = 0.0 if previous is None else now - previous
        if not self._long_press_pressed_at and not self._trigger_long_press_pressed_at:
            self._diag_polls = 0
            self._diag_poll_worst_gap = 0.0
            return
        self._diag_polls += 1
        self._diag_poll_worst_gap = max(self._diag_poll_worst_gap, self._diag_poll_gap)
        if self._diag_poll_gap >= self._long_press_seconds * DIAG_POLL_STALL_FRACTION:
            self._diag("poll", f"stalled gap={self._diag_poll_gap:.3f}s polls={self._diag_polls} into a hold")

    def _diag_cadence(self) -> str:
        """The poll numbers behind a hold's timing: how many since the press, how far apart."""
        return f"polls={self._diag_polls} gap={self._diag_poll_gap:.3f}s worst_gap={self._diag_poll_worst_gap:.3f}s"

    def _diag_trigger(self, axis: int, value: float, fraction: float) -> None:
        """Trace a trigger's travel against the thresholds it is tested against.

        Both edges are always traced, and the travel between them every
        DIAG_TRIGGER_INTERVAL_SECONDS, because the fraction on the way back down is what says
        whether the release is seen at all: _normalize_trigger calls a squeezed trigger
        released only once the fraction falls to trigger_dead_zone - hysteresis, floored at
        zero. The bundled profile keeps its dead zone above the hysteresis so that threshold
        is a real 0.05, but a profile whose dead zone is no bigger than the hysteresis pins it
        at exactly 0.0 (and says so at load time). A trigger whose resting value drifts off
        -1.0 is then never seen to let go, and while it counts as squeezed no later squeeze
        can start a hold of its own -- so the next release reports a hold measured from a much
        earlier squeeze.
        """
        if not log.isEnabledFor(logging.DEBUG):
            return
        engaged = fraction > 0.0
        # Read before the caller acts on it, so this is the state the squeeze or the release
        # is about to change.
        pressed = axis in self._trigger_pressed
        edge = "squeeze" if engaged and not pressed else "release" if pressed and not engaged else None
        now = time.monotonic()
        if edge is None:
            traced_at = self._diag_trigger_at.get(axis)
            if traced_at is not None and now - traced_at < DIAG_TRIGGER_INTERVAL_SECONDS:
                return
        self._diag_trigger_at[axis] = now
        dead_zone = self.profile.trigger_dead_zone
        release = max(0.0, dead_zone - self.profile.hysteresis)
        self._diag(
            "trigger",
            f"{edge or ('held' if engaged else 'rest')} axis={axis} raw={value:+.3f} "
            f"fraction={fraction:.3f} dead_zone={dead_zone:.3f} release={release:.3f} "
            f"engaged={engaged} was_pressed={pressed} {self._diag_cadence()}",
        )

    def _target_fires_on_press(self, binding: AxisBinding) -> bool:
        """Whether this binding's panel acts the moment the trigger is squeezed.

        Asked of the router rather than worked out here: the provider has no view of the
        panels, and all it needs to know is that this squeeze acts now. That matters because
        the two behave differently in time -- startup/shutdown waits to tell a short press
        from a held one, while a switch throw or a route fire should happen the moment the
        trigger moves.
        """
        return bool(self._fires_on_press is not None and self._fires_on_press(binding.target))

    def _normalize_touch_y(self, y: float) -> float:
        # A trackpad reports a finger position with y running 0.0 at the top
        # edge to 1.0 at the bottom. Map that onto a horn fraction so the top of
        # the pad is off/soft and the bottom is full, with a small top dead zone
        # so a finger resting near the top does not sound the horn. This mirrors
        # the on-screen vertical horn slider (drag down for more).
        y = max(0.0, min(1.0, y))
        dead_zone = self.profile.touch_dead_zone
        if y <= dead_zone:
            return 0.0
        return (y - dead_zone) / (1.0 - dead_zone)

    def _touch_moved(self, touch_id: int, finger: int, y: float) -> list[DeckAction]:
        binding = self.profile.touchpads.get(touch_id)
        if binding is None:
            return []
        # Track the finger's position so a later lift can tell whether any
        # fingers remain on this pad; the most recently moved finger drives the
        # horn intensity.
        self._touch_fingers.setdefault(touch_id, {})[finger] = y
        fraction = self._normalize_touch_y(y)
        return [DeckAction(binding.action, binding.target, fraction, "changed", touchpad=touch_id)]

    def _touch_up(self, touch_id: int, finger: int) -> list[DeckAction]:
        binding = self.profile.touchpads.get(touch_id)
        if binding is None:
            return []
        fingers = self._touch_fingers.get(touch_id)
        if not fingers:
            return []
        fingers.pop(finger, None)
        if fingers:
            # Other fingers remain on the pad, so keep the horn sounding, now
            # tracking a remaining finger's position (last one inserted wins).
            remaining_y = next(reversed(list(fingers.values())))
            return [
                DeckAction(
                    binding.action, binding.target, self._normalize_touch_y(remaining_y), "changed", touchpad=touch_id
                )
            ]
        # The last finger lifted: stop the horn.
        self._touch_fingers.pop(touch_id, None)
        return [DeckAction(binding.action, binding.target, 0.0, "changed", touchpad=touch_id)]

    def _button_actions(self, button: int, pressed: bool) -> list[DeckAction]:
        actions: list[DeckAction] = []
        # A button can reach this from two routes -- SDL, and the raw HID reader for
        # the back paddles -- and in Desktop Mode both see the same paddle. Treat
        # _held_buttons as the single source of truth so whichever route reports the
        # edge first wins and the other is a no-op, rather than firing twice.
        if pressed == (button in self._held_buttons):
            return actions
        completed_chord = False
        if pressed:
            self._held_buttons.add(button)
            for chord in self.profile.chords:
                if chord not in self._fired_chords and chord.buttons.issubset(self._held_buttons):
                    self._fired_chords.add(chord)
                    actions.append(DeckAction(chord.action, chord.target, 1.0, "pressed"))
                    completed_chord = completed_chord or button in chord.buttons
                    # Remember that a long-press button took part in a chord so
                    # its release does not additionally fire a startup/shutdown
                    # command.
                    self._long_press_chorded.update(self._long_press_buttons & chord.buttons)
        else:
            self._held_buttons.discard(button)
            # Emit a release for any chord that is no longer fully held. A chord that
            # stands in for a press-and-hold (the admin panel chords) needs the
            # release to cancel the hold it started.
            still_held = set()
            for chord in self._fired_chords:
                if chord.buttons.issubset(self._held_buttons):
                    still_held.add(chord)
                else:
                    actions.append(DeckAction(chord.action, chord.target, 0.0, "released"))
            self._fired_chords = still_held
        if completed_chord:
            # This press completed a chord, which is its own gesture: don't also fire
            # the button's individual command. Otherwise L1+A would shut the machine
            # down *and* run sequence control on the engine.
            return actions
        binding = self.profile.buttons.get(button)
        if binding is None and button in self.profile.ui.button_indices:
            return actions + [
                DeckAction("ui_control", "focused", float(pressed), "pressed" if pressed else "released", button)
            ]
        if binding is None:
            if pressed and button not in self._logged_unbound:
                # Log unbound presses so the physical-button-to-index mapping of a
                # particular controller can be discovered from the log when adding a
                # binding for a button whose SDL index is not known up front. Once per
                # index, not per press.
                self._logged_unbound.add(button)
                log.info("Steam Deck button %s pressed but not bound by the profile", button)
            return actions
        event = DeckAction(binding.action, binding.target, float(pressed), "pressed" if pressed else "released", button)
        if pressed and self._ui_resolver is not None and self._ui_resolver(event):
            self._ui_held_buttons.add(button)
        if button in self._ui_held_buttons:
            if not pressed:
                self._ui_held_buttons.discard(button)
            return actions + [event]
        if binding.action in LONG_PRESS_ACTIONS:
            actions.extend(self._long_press_button_actions(button, binding, pressed))
            return actions
        actions.append(event)
        return actions

    def _long_press_button_actions(self, button: int, binding: ButtonBinding, pressed: bool) -> list[DeckAction]:
        # Distinguish a short press (*_IMMEDIATE, emitted on the release) from a
        # long press (*_DELAYED, emitted by _held_long_press_actions the moment
        # the hold reaches the profile's long_press_seconds, leaving this release nothing to
        # add). If the button also completes a chord while held (e.g. the L1+R1
        # halt chord), the startup/shutdown command is suppressed so an
        # emergency stop never also starts or shuts down the engine.
        immediate, delayed = LONG_PRESS_ACTIONS[binding.action]
        if pressed:
            self._long_press_pressed_at[button] = self._clock()
            self._long_press_fired.discard(button)
            self._diag(
                "hold",
                f"press button={button} action={binding.action} threshold={self._long_press_seconds:.3f}s "
                f"{self._diag_cadence()}",
            )
            return []
        pressed_at = self._long_press_pressed_at.pop(button, None)
        chorded = button in self._long_press_chorded
        self._long_press_chorded.discard(button)
        fired = button in self._long_press_fired
        self._long_press_fired.discard(button)
        if fired or chorded or pressed_at is None:
            self._diag(
                "hold",
                f"release button={button} emitted nothing: reported={fired} chorded={chorded} "
                f"timed={pressed_at is not None}",
            )
            return []
        # As on the trigger, the threshold is tested here too: a poll that saw the press and
        # the release together never had a poll of its own in which to report the hold.
        held = self._clock() - pressed_at
        name = delayed if held >= self._long_press_seconds else immediate
        self._diag(
            "hold",
            f"release button={button} action={name} held={held:.3f}s "
            f"threshold={self._long_press_seconds:.3f}s {self._diag_cadence()}",
        )
        return [DeckAction(name, binding.target, 1.0, "pressed", button)]

    def _hat_actions(self, value: Any) -> list[DeckAction]:
        # The D-pad reports as an SDL hat; value is an (x, y) tuple with y == 1
        # up, y == -1 down, x == 1 right, and x == -1 left. Emit a single
        # one-shot action each time a direction changes to a non-neutral position
        # so the catalog scrolls/selects one step per press.
        try:
            x, y = value
        except (TypeError, ValueError):
            return []
        x = int(x)
        y = int(y)
        actions: list[DeckAction] = []

        def target_for(name: str) -> Target:
            # The panel the profile aims this direction at. "focused" for all four in the
            # bundled profile, which is what the D-pad did before it was bindable, but a
            # profile may pin a direction to one pane as it can an axis or a button.
            binding = self.profile.dpad.get(name)
            return binding.target if binding is not None else "focused"

        jump = bool(self.profile.catalog_jump_modifier_buttons & self._held_buttons)
        if y != self._hat_y:
            previous_y = self._hat_y
            self._hat_y = y
            # Report whether the catalog-jump modifier (R1) is held as this direction
            # is pressed, so the router can turn the press into a jump to the
            # first/last catalog entry rather than a one-entry scroll.
            # Emit a release for the previously held vertical direction so the
            # router can stop repeating the catalog scroll it fires while the
            # D-pad up/down is held.
            if previous_y > 0:
                actions.append(DeckAction(DPAD_UP, target_for(DPAD_UP), 0.0, "released"))
            elif previous_y < 0:
                actions.append(DeckAction(DPAD_DOWN, target_for(DPAD_DOWN), 0.0, "released"))
            if y > 0:
                actions.append(DeckAction(DPAD_UP, target_for(DPAD_UP), 1.0, "pressed", jump_modifier=jump))
            elif y < 0:
                actions.append(DeckAction(DPAD_DOWN, target_for(DPAD_DOWN), 1.0, "pressed", jump_modifier=jump))
        if x != self._hat_x:
            previous_x = self._hat_x
            self._hat_x = x
            # Emit a release for the previously held horizontal direction so the
            # router can stop repeating the boost/brake command it fires while
            # the D-pad left/right is held.
            if previous_x > 0:
                actions.append(DeckAction(DPAD_RIGHT, target_for(DPAD_RIGHT), 0.0, "released"))
            elif previous_x < 0:
                actions.append(DeckAction(DPAD_LEFT, target_for(DPAD_LEFT), 0.0, "released"))
            if x > 0:
                actions.append(DeckAction(DPAD_RIGHT, target_for(DPAD_RIGHT), 1.0, "pressed", jump_modifier=jump))
            elif x < 0:
                actions.append(DeckAction(DPAD_LEFT, target_for(DPAD_LEFT), 1.0, "pressed", jump_modifier=jump))
        return actions

    def _add_device(self, device_index: int) -> None:
        try:
            joystick = self._pygame.joystick.Joystick(device_index)
            joystick.init()
            instance_id = joystick.get_instance_id()
            current = self._joysticks.get(instance_id)
            if current is not None:
                if joystick is not current:
                    joystick.quit()
                return
            self._joysticks[instance_id] = joystick
            warning = self.capability_warnings(
                axis_count=joystick.get_numaxes(), button_count=joystick.get_numbuttons()
            )
            log.debug(
                "SDL controller connected: name=%s guid=%s axes=%s buttons=%s",
                joystick.get_name(),
                joystick.get_guid(),
                joystick.get_numaxes(),
                joystick.get_numbuttons(),
            )
            if warning:
                log.warning("Configured Steam Deck controls unavailable: %s", warning)
            self._open_controller(device_index, instance_id)
        except RuntimeError as exc:
            log.warning("Unable to open SDL controller %s: %s", device_index, exc)

    def _open_controller(self, device_index: int, instance_id: int) -> None:
        # Additionally open the device as an SDL game controller. This activates
        # SDL's controller mapping, which renumbers the joystick axes to the
        # standard game-controller order the profile is calibrated against (e.g.
        # on a Steam Deck L2 = axis 2 and R2 = axis 5). It is best-effort: a
        # build without game-controller support simply leaves the raw axis order
        # in place while every joystick control keeps working. On the Steam Deck
        # the built-in trackpads are read directly from hidraw (see
        # _HidrawTrackpadReader), not through this controller handle.
        if self._controller_module is None or instance_id in self._controllers:
            return
        try:
            controller = self._controller_module.Controller(device_index)
            controller.init()
        except (RuntimeError, AttributeError) as exc:
            log.info("Unable to open SDL game controller %s: %s", device_index, exc)
            return
        self._controllers[instance_id] = controller

    def _remove_device(self, instance_id: int) -> None:
        joystick = self._joysticks.pop(instance_id, None)
        if joystick is not None:
            log.info("SDL controller disconnected: name=%s", joystick.get_name())
            try:
                joystick.quit()
            except RuntimeError:
                pass
        controller = self._controllers.pop(instance_id, None)
        if controller is not None:
            try:
                controller.quit()
            except (RuntimeError, AttributeError):
                pass
        self._touch_fingers.clear()
        self._active_axes.clear()
        self._trigger_pressed.clear()
        self._trigger_long_press_pressed_at.clear()
        self._trigger_long_press_fired.clear()
        self._held_buttons.clear()
        self._ui_held_buttons.clear()
        self._fired_chords.clear()
        self._hat_y = 0
        self._hat_x = 0
        self._long_press_pressed_at.clear()
        self._long_press_fired.clear()
        self._long_press_chorded.clear()


@dataclass
class ThrottleLever:
    """What one pane's throttle stick is asking of the engine's virtual lever.

    A spring-centered stick cannot hold a position, so what it works is a rate: the
    deflection is integrated into a pending target speed -- the lever -- which the pane's
    Speed slider displays and which holds its value when the thumb comes off. The command
    goes out at the ends of the gesture rather than on every tick, so a held stick moves the
    lever without generating a RampSpeedReq per poll.

    value is the deflection, -1.0 .. 1.0, and lever is the position the GUI last reported.
    settling is set when the stick returns to center: the record is kept rather than dropped
    so that tick has one last visit in which to commit what was selected.
    """

    value: float = 0.0
    generation: int = 0
    lever: float = 0.0
    lead_target: int | None = None
    last_commit: float | None = None
    steady_since: float | None = None
    # The deflection the dwell clock started at. What "held still" is measured against, so
    # the wobble of a thumb resting on a stick is not read as the thumb moving.
    steady_value: float | None = None
    last_update: float | None = None
    settling: bool = False


def lead_target(lever: float, value: float, profile: ControlProfile, speed_max: int) -> int:
    """Where the first command of a gesture aims: the lever projected forward.

    A command for the lever's own position would be arrived at as soon as it was sent -- no
    gap, no ramp, no momentum to see. Projecting throttle_lead_time seconds of travel ahead
    in the direction the thumb is pushing gives the ramp room to work, and the settle commit
    at the end of the gesture is what finally says where the engine should be.
    """
    projected = lever + value * profile.throttle_rate * profile.throttle_lead_time
    return max(0, min(speed_max, round(projected)))


class DeckInputRouter:
    def __init__(
        self,
        profile: ControlProfile,
        *,
        left: Callable[[], Any],
        right: Callable[[], Any],
        focused: Callable[[], Any],
        global_actions: Mapping[str, Callable[[], None]],
    ) -> None:
        self.profile = profile
        self._left = left
        self._right = right
        self._focused = focused
        self._global_actions = global_actions
        # One throttle lever per pane whose stick is working an engine, holding both the
        # deflection and the pending target it has integrated to.
        self._levers: dict[Target, ThrottleLever] = {}
        self._blocked_throttles: set[Target] = set()
        self._quills: dict[Target, float] = {}
        self._boosts: dict[Target, str] = {}
        self._boost_generations: dict[Target, int] = {}
        # A stick working an accessory's speed, as a fraction of full deflection. Kept apart
        # from _levers because the two ramp differently: an engine's throttle accumulates
        # a speed to hold, while an accessory is asked for a relative step at the slider's
        # own cadence.
        self._acc_throttles: dict[Target, float] = {}
        # A repeat-flagged context binding, keyed by the target and action holding it down.
        # tick re-sends each one, which is how a context's D-pad entry repeats without
        # borrowing _boosts, whose commands go to an engine this pane does not have.
        self._context_repeats: dict[tuple[Target, str], tuple[DeckAction, Dispatch]] = {}
        # The controls holding a momentary output on, keyed by the target and action holding
        # them. Remembered so the release can be delivered even if the pane has changed scope
        # in the meantime: without it a pane re-scoped between press and release would leave
        # an ASC2 output energized with nothing left to turn it off.
        self._momentary_holds: dict[tuple[Target, str], Any] = {}
        # Maps a target to [delta, next_scroll_time] for a held catalog scroll.
        # next_scroll_time is None until the auto-repeat is armed on the first
        # tick() after the press (arming it tick()-side keeps the timing on the
        # same clock tick() uses).
        self._scrolls: dict[Target, list] = {}
        # Keep picker repeats tied to the panel that received the press, even if focus moves.
        self._picker_scrolls: dict[Target, list] = {}
        # A stick held over while the LCS configuration panel is up on that pane, as a
        # fraction of full deflection; tick() moves the panel's page by it. Kept apart from
        # _scrolls, which steps a catalog highlight on its own slow cadence: this moves a page
        # by pixels and wants every tick, being an analog control rather than a key.
        self._config_scrolls: dict[Target, float] = {}
        # And where the finger was on that pane's trackpad when it was last heard from, so
        # the next report can be read as the distance it has traveled. A pad says where the
        # finger *is*; what a page follows is where it has *gone*.
        self._config_pads: dict[Target, float] = {}
        # List gestures belong to one panel/view, not to whichever replaces it on that pane.
        self._list_contexts: dict[Target, tuple[Any, Any]] = {}
        self._list_scrolls: dict[Target, float] = {}
        self._list_pads: dict[Target, float] = {}
        # Maps a held button to [target, command, interval, next_send_time] so
        # each repeating button keeps its own cadence.
        self._held_commands: dict[int, list] = {}
        self._sequences: dict[Target, int] = {}
        self._direction_latches: set[Target] = set()
        # (target, action) pairs whose stick is currently deflected far enough to have acted,
        # one set per context. Keyed by action as well as target because a panel's two axes
        # act in opposite directions and each latches on its own, and kept per context so a
        # panel that changes from one to another cannot arrive holding the other's latch.
        self._switch_latches: set[tuple[Target, str]] = set()
        self._route_latches: set[tuple[Target, str]] = set()
        self._context_latches: dict[str, set[tuple[Target, str]]] = {
            SWITCH_CONTEXT: self._switch_latches,
            ROUTE_CONTEXT: self._route_latches,
        }
        # The context table this router dispatches through. A profile may replace it with one
        # of its own merged over the defaults; until then it is the defaults.
        self.contexts: Mapping[str, ContextSpec] = getattr(profile, "contexts", None) or DEFAULT_CONTEXTS
        self._last_tick: float | None = None
        self._last_inputs: dict[tuple, float] = {}
        self._halted_inputs: set[tuple] = set()

    def emergency_stop(self) -> None:
        """Drop repeats and require held controls to return to neutral before rearming."""
        self._halted_inputs = {key for key, value in self._last_inputs.items() if value}
        self.clear()

    def handle(self, action: DeckAction) -> None:
        if action.target != "global":
            key = (action.target, action.name, action.button)
            value = 0.0 if action.phase == "released" else action.value
            self._last_inputs[key] = value
            if key in self._halted_inputs:
                if value and not (action.phase == "changed" and abs(value) <= self.profile.dead_zone):
                    return
                self._halted_inputs.discard(key)
                if action.phase != "changed":
                    return
                # Let neutral finish the ordinary slider lifecycle without sending motion.
        if action.name == "disconnect":
            self._last_inputs.clear()
            self._halted_inputs.clear()
            self.clear()
            return
        if action.phase == "released" and (action.target, action.name) in self._momentary_holds:
            # Releases keep ownership when a popup or roster opens over a held output.
            self._release_momentary((action.target, action.name))
            return
        list_context = self._sync_list_scrolling(action.target)
        if self._controls_only(action):
            return
        if self._chooser_only(action):
            return
        if self._config_panel_only(action):
            return
        if self._route_picker_only(action):
            return
        if self._list_scrolled(action, list_context):
            return
        if self._popup_only(action) or self._catalog_only(action):
            return
        gui = self._target_gui(action.target)
        if getattr(gui, "admin_visible", False) and self.profile.ui_action("admin", action) == "modifier":
            self._held_commands.pop(action.button, None)
            return
        if action.name in ADMIN_COMMANDS:
            # Both phases matter: the press starts the panel button's hold and the
            # release cancels it, so handle this before the pressed-only guard.
            self._handle_admin_command(action)
            return
        if self._handle_contexts(action):
            return
        if action.name == "throttle":
            self._acc_throttles.pop(action.target, None)
            self._record_deflection(action.target, action.value)
            return
        if action.name == "direction":
            self._handle_direction(action)
            return
        if action.name == QUILLING_HORN:
            # Store the current trigger fraction; tick() re-sends the horn
            # every repeat_interval while it is held. A fraction of 0.0 means
            # the trigger returned to its dead zone, so stop sounding.
            if action.value > 0.0:
                self._quills[action.target] = min(1.0, action.value)
            else:
                self._quills.pop(action.target, None)
            return
        if action.name in (DPAD_UP, DPAD_DOWN):
            # D-pad up/down must react to both press and release so tick() can
            # repeat the boost/brake (no catalog) or catalog-scroll (catalog
            # open) command while the key is held and stop on release; handle it
            # before the pressed-only guard below.
            self._handle_scroll_boost(action)
            return
        if action.name in (DPAD_LEFT, DPAD_RIGHT):
            # D-pad left/right select/close the catalog (when open) or adjust the
            # smoke output (one-shot); neither repeats, but route it here to keep
            # the D-pad handling together.
            self._handle_select_smoke(action)
            return
        if action.button is not None and action.name in PANEL_COMMANDS:
            binding = self.profile.buttons.get(action.button)
            if binding is not None and binding.repeat:
                # A repeat-flagged panel button (e.g. the X/Y buttons) must react
                # to both press and release so tick() can re-send its command
                # while it is held and stop on release; handle it before the
                # pressed-only guard below.
                self._handle_repeat_command(action)
                return
        if action.phase != "pressed":
            return
        if action.target == "global":
            callback = self._global_actions.get(action.name)
            if callback is not None:
                callback()
            return
        gui = self._target_gui(action.target)
        if gui is None:
            return
        if action.name == STARTUP_IMMEDIATE:
            # A short press of a startup button starts the engine immediately.
            gui.on_engine_command("START_UP_IMMEDIATE")
            return
        if action.name == STARTUP_DELAYED:
            # A long press requests the delayed start-up sequence, falling back
            # to the immediate start-up for TMCC engines that lack it.
            gui.on_engine_command(["START_UP_DELAYED", "START_UP_IMMEDIATE"])
            return
        if action.name == SHUTDOWN_IMMEDIATE:
            # A short press of a shutdown button shuts the engine down immediately.
            gui.on_engine_command("SHUTDOWN_IMMEDIATE")
            return
        if action.name == SHUTDOWN_DELAYED:
            # A long press requests the delayed shut-down sequence, falling back
            # to the immediate shut-down for TMCC engines that lack it.
            gui.on_engine_command(["SHUTDOWN_DELAYED", "SHUTDOWN_IMMEDIATE"])
            return
        if action.name == SEQUENCE_CONTROL:
            # The A button runs the engine's automatic sequence control. While
            # the catalog panel is open it confirms the highlighted entry
            # (mirroring the A button's catalog behavior); otherwise it sends
            # AUX1_OPTION_ONE every repeat_interval (100 ms) for
            # SEQUENCE_CONTROL_DURATION seconds. The command is fired once
            # immediately and tick() re-sends the remainder of the burst.
            if getattr(gui, "catalog_visible", False):
                return
            repeats = max(1, round(SEQUENCE_CONTROL_DURATION / self.profile.repeat_interval))
            gui.on_engine_command(SEQUENCE_CONTROL_COMMAND)
            if repeats > 1:
                self._sequences[action.target] = repeats - 1
            else:
                self._sequences.pop(action.target, None)
            return
        if action.name == "scope_catalog":
            gui.show_scope_catalog()
            return
        if self.profile.ui_action("catalog", action) == "select" and getattr(gui, "catalog_visible", False):
            # While the catalog panel is open, the A button confirms the
            # highlighted entry instead of performing its assigned action.
            gui.select_catalog_entry()
            return
        if self.profile.ui_action("popup", action) == "close" and getattr(gui, "popup_visible", False):
            # While a popup panel is displayed, the X button closes it instead
            # of performing its assigned action.
            gui.close_popup()
            return
        if self.profile.ui_action("admin", action) == "modifier" and getattr(gui, "admin_visible", False):
            # L1 is the admin chord modifier while that panel is up: no coupler.
            return
        if self.profile.ui_action("catalog", action) == "jump_modifier" and getattr(gui, "catalog_visible", False):
            # While the catalog panel is open, R1 is the jump modifier rather than a
            # coupler button: it performs no action of its own, and the D-pad press
            # made while it is held does the jumping.
            return
        command = PANEL_COMMANDS.get(action.name)
        if command is not None:
            gui.on_engine_command(command)

    def tick(self, now: float) -> None:
        for target in ("left", "right", "focused"):
            self._sync_list_scrolling(target)
            gui = self._target_gui(target)
            remote_ramp = self._remote_throttle_owner(gui)
            generation = getattr(gui, "throttle_generation", 0)
            lever = self._levers.get(target)
            if lever is not None and (remote_ramp or lever.generation != generation):
                if not lever.settling:
                    self._blocked_throttles.add(target)
                self._clear_lever(target)
            if self._boosts.get(target) in {"BOOST_SPEED", "BRAKE_SPEED"} and (
                remote_ramp or self._boost_generations.get(target, generation) != generation
            ):
                self._boosts.pop(target, None)
                self._boost_generations.pop(target, None)
        # Qt opts into display-only lever updates at its 20 ms poll cadence. Commands
        # and every legacy frontend keep the existing profile repeat interval.
        for target, lever in tuple(self._levers.items()):
            gui = self._target_gui(target)
            state = getattr(gui, "throttle_state", None) if gui is not None else None
            if getattr(gui, "smooth_throttle", False) is not True or state is None or getattr(state, "is_cab1", False):
                continue
            if lever.last_update is None:
                lever.last_update = self._last_tick if self._last_tick is not None else now
            lever_elapsed = now - lever.last_update
            if lever_elapsed > 0:
                lever.last_update = now
                self._tick_throttle_lever(target, gui, state, lever, now, min(lever_elapsed, 0.25))
        if self._last_tick is None:
            self._last_tick = now
            return
        elapsed = now - self._last_tick
        if elapsed + 1e-9 < self.profile.repeat_interval:
            return
        self._last_tick = now
        elapsed = min(elapsed, max(0.25, self.profile.repeat_interval))
        for target, value in tuple(self._list_scrolls.items()):
            panel, _view = self._list_contexts[target]
            panel.scroll_by_pixels(-round(value * CONFIG_SCROLL_RATE * elapsed))
        for target in ("left", "right", "focused"):
            if getattr(self._target_gui(target), "route_picker", None) is not None:
                self._stop_picker_commands(target)
        for target, entry in tuple(self._picker_scrolls.items()):
            panel, delta, next_scroll_time = entry
            gui = self._target_gui(target)
            if getattr(gui, "route_picker", None) is not panel or not panel.pad_ready:
                self._picker_scrolls.pop(target, None)
                continue
            if next_scroll_time is None:
                entry[2] = now + CATALOG_SCROLL_INITIAL_DELAY
            elif now + 1e-9 >= next_scroll_time:
                panel.pad_step(delta)
                entry[2] = now + CATALOG_SCROLL_REPEAT_INTERVAL
        for target, lever in tuple(self._levers.items()):
            gui = self._target_gui(target)
            state = getattr(gui, "throttle_state", None) if gui is not None else None
            if state is None:
                continue
            if getattr(gui, "smooth_throttle", False) is True and not getattr(state, "is_cab1", False):
                continue
            self._tick_throttle_lever(target, gui, state, lever, now, elapsed)
        for target, fraction in tuple(self._quills.items()):
            gui = self._target_gui(target)
            if gui is None:
                continue
            # Emit the fallback list with an intensity: a Legacy engine sounds
            # the Quilling Horn scaled to the trigger position (clamped to a
            # minimum of 1 so a light hold is still audible) while a non-Legacy
            # engine falls through to the plain Blow Horn (intensity ignored).
            intensity = max(1, min(HORN_MAX_INTENSITY, round(fraction * HORN_MAX_INTENSITY)))
            gui.on_engine_command(HORN_COMMAND, data=intensity)
        for target, value in tuple(self._acc_throttles.items()):
            # Re-send the accessory's relative speed every repeat_interval while the stick is
            # held over, the same way the on-screen slider repeats while it is held away from
            # zero.
            gui = self._target_gui(target)
            if gui is None:
                continue
            gui.on_acc_speed_command(self._acc_relative_speed(value))
        for (target, name), (repeat_action, dispatch) in tuple(self._context_repeats.items()):
            # Re-send a repeat-flagged context binding while its control is held: the D-pad's
            # Boost and Brake on an accessory panel, where _boosts would send at an engine
            # this pane does not have.
            gui = self._target_gui(target)
            if gui is None:
                continue
            if self._catalog_has_taken(gui, name):
                # The catalog opened under a held D-pad. It is opened from Menu, so the key
                # doing the repeating has no event of its own to notice that with -- the next
                # word from it is the release -- and the carve-out in _handle_contexts would
                # not run until then. Asked here as well, the repeat stops the moment the
                # list comes up rather than when the thumb comes off.
                self._context_repeats.pop((target, name), None)
                continue
            self._dispatch(gui, repeat_action, dispatch, pressed=True)
        for target, command in tuple(self._boosts.items()):
            # Re-send the boost/brake command every repeat_interval (100 ms) for
            # as long as the D-pad left/right is held.
            gui = self._target_gui(target)
            if gui is None:
                continue
            gui.on_engine_command(command)
        for target, value in tuple(self._config_scrolls.items()):
            # Move the LCS configuration panel's page while the pane's stick is held over.
            # Pixels a second rather than a step a tick, so how far the page goes is what the
            # thumb says and not how often this happens to run; up the stick is up the page.
            gui = self._target_gui(target)
            if gui is None or not getattr(gui, "lcs_config_visible", False):
                # The panel closed under a held stick. Dropped here rather than waited for:
                # the stick's own next word may be its return to center, which by then is the
                # engine's again.
                self._config_scrolls.pop(target, None)
                self._config_pads.pop(target, None)
                continue
            gui.scroll_lcs_config(-round(value * CONFIG_SCROLL_RATE * elapsed))
        for target, entry in tuple(self._scrolls.items()):
            # Auto-repeat the catalog scroll while the D-pad up/down is held, but
            # only after an initial CATALOG_SCROLL_INITIAL_DELAY (500 ms) hold and
            # then only once every CATALOG_SCROLL_REPEAT_INTERVAL (200 ms) so
            # catalog selection is not too quick. Stop if the catalog panel is no
            # longer open.
            gui = self._target_gui(target)
            if gui is None or not getattr(gui, "catalog_visible", False):
                self._scrolls.pop(target, None)
                continue
            delta, next_scroll_time = entry
            if next_scroll_time is None:
                # First tick after the press: arm the auto-repeat to begin one
                # initial delay from now (the immediate scroll already happened
                # on press).
                entry[1] = now + CATALOG_SCROLL_INITIAL_DELAY
                continue
            if now + 1e-9 >= next_scroll_time:
                gui.scroll_catalog(delta)
                entry[1] = now + CATALOG_SCROLL_REPEAT_INTERVAL
        for _button, entry in tuple(self._held_commands.items()):
            # Re-send a held panel command (e.g. the X/Y buttons) for as long as the
            # button is held, at that button's own cadence. Time is accumulated from
            # the elapsed figure this tick already computed rather than compared
            # against an absolute deadline, so the repeat does not depend on the
            # caller's clock matching any clock read at press time. tick() itself
            # only runs every repeat_interval, so an interval is honored to within
            # one tick.
            target, command, interval, waited = entry
            waited += elapsed
            entry[3] = waited
            if waited + 1e-9 < interval:
                continue
            gui = self._target_gui(target)
            if gui is None:
                continue
            gui.on_engine_command(command)
            entry[3] = 0.0
        for target, remaining in tuple(self._sequences.items()):
            # Continue the automatic sequence control started by the A button:
            # emit AUX1_OPTION_ONE once per tick (every repeat_interval) until
            # the SEQUENCE_CONTROL_DURATION burst has completed.
            gui = self._target_gui(target)
            if gui is None:
                self._sequences.pop(target, None)
                continue
            gui.on_engine_command(SEQUENCE_CONTROL_COMMAND)
            if remaining <= 1:
                self._sequences.pop(target, None)
            else:
                self._sequences[target] = remaining - 1

    def _tick_throttle_lever(self, target, gui, state, lever, now, elapsed):
        if getattr(state, "is_cab1", False):
            # A Cab-1 engine has no ramp to aim at and so no lever: the stick asks for a
            # relative step every interval for as long as it is held, and its return to
            # center simply stops the asking.
            if lever.settling:
                self._levers.pop(target, None)
                return
            relative_speed = int(math.copysign(max(1, round(abs(lever.value) * 5)), lever.value))
            gui.on_speed_command(relative_speed)
            return
        if lever.settling:
            # The thumb has come off: one command for where the lever came to rest, and
            # the record goes with it. The lever is dropped as well as committed, so the
            # pane's Speed slider is free to follow the engine again.
            self._levers.pop(target, None)
            self._commit_lever(gui)
            return
        position = self._nudge_lever(gui, lever.value * self.profile.throttle_rate * elapsed)
        if position is not None:
            lever.lever = float(position)
        if lever.steady_since is None:
            # The thumb has just arrived where it is (_record_deflection clears this on
            # every change), so the hold the dwell policy measures starts now.
            lever.steady_since = now
        policy = self.profile.throttle_commit
        if policy is ThrottleCommit.LEAD:
            self._lead(gui, lever, state, now)
        elif policy is ThrottleCommit.DWELL:
            self._dwell(gui, lever, now)

    def clear(self) -> None:
        # Dropped rather than committed: a pad that disconnects mid-gesture has said nothing
        # about what speed it wanted, so the pending target is abandoned and the panes' Speed
        # sliders go back to showing the engines.
        for target in tuple(self._levers):
            self._clear_lever(target)
        self._blocked_throttles.clear()
        self._quills.clear()
        self._boosts.clear()
        self._boost_generations.clear()
        self._acc_throttles.clear()
        self._context_repeats.clear()
        # Released rather than forgotten: a pad that disconnects with the stick pushed over
        # would otherwise leave an accessory output energized, and this is the one case where
        # no further input arrives to correct it.
        self._release_all_momentary()
        # Nothing is dropped here for the Sensor Track: a Sequence the pad has stepped to but
        # not selected has been written nowhere and is waiting on nothing, so a disconnect has
        # nothing to flush. Sending it would put a choice on the wire that was never asked for.
        self._scrolls.clear()
        self._picker_scrolls.clear()
        self._config_scrolls.clear()
        self._config_pads.clear()
        self._list_contexts.clear()
        self._list_scrolls.clear()
        self._list_pads.clear()
        self._held_commands.clear()
        self._sequences.clear()
        self._direction_latches.clear()
        for latches in self._context_latches.values():
            latches.clear()
        self._last_tick = None

    def _handle_repeat_command(self, action: DeckAction) -> None:
        if action.phase != "pressed":
            # Button released: stop repeating its command.
            self._held_commands.pop(action.button, None)
            return
        gui = self._target_gui(action.target)
        if gui is None:
            return
        if self.profile.ui_action("popup", action) == "close" and getattr(gui, "popup_visible", False):
            # While a popup panel is displayed, the X button closes it instead of
            # performing (or repeating) its assigned command.
            self._held_commands.pop(action.button, None)
            gui.close_popup()
            return
        # Fire the panel command once immediately for responsiveness, then
        # tick() re-sends it until the button is released -- every
        # repeat_interval from the profile, or the button's own override where it
        # sets one (volume steps want a slower cadence than the horn).
        command = PANEL_COMMANDS[action.name]
        binding = self.profile.buttons.get(action.button)
        interval = self.profile.repeat_interval
        if binding is not None and binding.repeat_interval is not None:
            interval = binding.repeat_interval
        repeat_command = "RESET_ONLY" if command == "RESET" else command
        self._held_commands[action.button] = [action.target, repeat_command, interval, 0.0]
        gui.on_engine_command(command)

    def _controls_only(self, action: DeckAction) -> bool:
        """True when the controls screen is up and this action must not reach the layout.

        Reading the help screen should not drive the train. Everything analog and every
        engine command is dropped while it is displayed; the D-pad is turned into page
        navigation, and X still closes the panel through the popup handling below.
        """
        if action.name == SHOW_CONTROLS:
            return False
        gui = self._target_gui(action.target)
        if gui is None or not getattr(gui, "controls_visible", False):
            # Global-target actions (HALT, focus) resolve no gui and are never gated:
            # HALT in particular has to work whatever is on screen.
            return False
        role = self.profile.ui_action("help", action)
        if role in {"previous", "next"}:
            if action.phase == "pressed":
                gui.page_controls(forward=role == "next")
            return True
        if role in {"close", "back"}:
            # The controls screen is owned by the host GUI, not by this pane's popup
            # manager, so the popup_visible path below would not see it.
            if action.phase == "pressed" and hasattr(gui, "close_controls"):
                gui.close_controls()
            return True
        return True

    def _popup_only(self, action: DeckAction) -> bool:
        gui = self._target_gui(action.target)
        if gui is None or not getattr(gui, "popup_visible", False):
            return False
        role = self.profile.ui_action("popup", action)
        handler = getattr(gui, {"save": "save_popup", "back": "back_popup", "close": "close_popup"}.get(role, ""), None)
        if handler is None:
            return False
        self._held_commands.pop(action.button, None)
        if action.phase == "pressed":
            handler()
        return True

    def _catalog_only(self, action: DeckAction) -> bool:
        gui = self._target_gui(action.target)
        if gui is None or not getattr(gui, "catalog_visible", False):
            return False
        context = self._catalog_context(gui)
        role = self.profile.ui_action(context, action)
        if role is None:
            return False
        self._context_repeats.pop((action.target, action.name), None)
        self._held_commands.pop(action.button, None)
        self._sequences.pop(action.target, None)
        self._boosts.pop(action.target, None)
        if action.phase != "pressed":
            if role in {"previous", "next"}:
                self._scrolls.pop(action.target, None)
            return True
        if role == "hold":
            if self._begin_momentary(gui, (action.target, action.name)):
                gui.on_asc2_momentary(True)
        elif role in {"previous", "next"}:
            if action.jump_modifier:
                self._scrolls.pop(action.target, None)
                gui.scroll_catalog_to_end(to_top=role == "previous")
            else:
                delta = -1 if role == "previous" else 1
                self._scrolls[action.target] = [delta, None]
                gui.scroll_catalog(delta)
        elif role == "select":
            gui.select_catalog_entry()
        elif role == "back":
            gui.hide_scope_catalog()
        elif role in {"out", "thru"}:
            gui.on_switch_command(role == "thru")
        elif role in {"on", "off"}:
            gui.on_lcs_command(role == "on")
        elif role == "edit":
            edit = getattr(gui, "edit_catalog_entry", None)
            if edit is not None:
                edit()
        return True

    @staticmethod
    def _catalog_context(gui) -> str:
        context = getattr(gui, "catalog_context", None)
        if isinstance(context, str):
            return context
        if getattr(gui, "switch_active", False):
            return "switch_catalog"
        if getattr(gui, "route_active", False):
            return "route_catalog"
        return "catalog"

    def _chooser_only(self, action: DeckAction) -> bool:
        """True when a choice list is open on this pane and the action belongs to it.

        A choice list is a modal thing: while it is up, the D-pad picks an option rather than
        boosting the engine, and nothing else on that pane should act either. Same shape as
        _controls_only, and the same exemption -- a global-target action such as HALT resolves no
        gui and is never gated, because HALT has to work whatever is on screen.

        Up and down move the highlight, right commits, left abandons, and A commits as well, which
        is what the catalog panel already does with the A button.
        """
        gui = self._target_gui(action.target)
        if gui is None or not getattr(gui, "chooser_visible", False):
            return False
        if action.phase != "pressed":
            # Swallowed rather than ignored: a release that reached the layout would clear a
            # throttle or latch that the press never set.
            return True
        role = self.profile.ui_action("chooser", action)
        if role in {"previous", "next"}:
            gui.move_chooser(forward=role == "next")
            return True
        if role == "select":
            gui.select_chooser()
            return True
        if role in {"cancel", "close", "back"}:
            gui.cancel_chooser()
            return True
        return True

    def _sync_list_scrolling(self, target: Target) -> tuple[Any, Any] | None:
        gui = self._target_gui(target)
        panel = getattr(gui, "list_scroll_panel", None)
        if any(getattr(gui, name, False) for name in ("controls_visible", "chooser_visible", "lcs_config_visible")):
            panel = None
        context = (panel, panel.scroll_view) if panel is not None else None
        if self._list_contexts.get(target) != context:
            self._list_scrolls.pop(target, None)
            self._list_pads.pop(target, None)
            self._list_contexts.pop(target, None)
            if context is not None:
                self._list_contexts[target] = context
        if panel is not None:
            # Stop commands even when the list opens under an already-held control, before
            # another axis event arrives. A trigger with no pad binding keeps its horn.
            if target in self._levers:
                self._clear_lever(target)
            self._acc_throttles.pop(target, None)
            self._direction_latches.discard(target)
            for name in ("throttle", "direction"):
                self._release_momentary((target, name))
                self._clear_context_latches(target, name)
            if any(b.action == QUILLING_HORN and b.target == target for b in self.profile.touchpads.values()):
                self._quills.pop(target, None)
        return context

    def _list_scrolled(self, action: DeckAction, context: tuple[Any, Any] | None) -> bool:
        if context is None:
            return False
        role = self.profile.ui_action("list", action)
        if role == "ignore":
            # A diagonal scroll gesture must not change direction or switch accessory power.
            return True
        stick = role == "scroll"
        if not stick and not (role == "scroll_pad" and self._touchpad_bound(action)):
            return False
        panel, view = context
        if view is None:
            # An inline editor owns the panel; consume analog input without scrolling or
            # letting it fall through to the layout underneath the keyboard.
            return True
        if stick:
            if action.value:
                self._list_scrolls[action.target] = max(-1.0, min(1.0, action.value))
            else:
                self._list_scrolls.pop(action.target, None)
        else:
            fraction = max(0.0, min(1.0, float(action.value)))
            if not fraction:
                self._list_pads.pop(action.target, None)
            else:
                last = self._list_pads.get(action.target)
                self._list_pads[action.target] = fraction
                if last is not None:
                    panel.scroll_by_pixels(round((fraction - last) * CONFIG_PAD_TRAVEL_PX))
        return True

    def _route_picker_only(self, action: DeckAction) -> bool:
        if action.phase != "pressed":
            if self.profile.ui_action("route_picker", action) in {"previous", "next"}:
                self._picker_scrolls.pop(action.target, None)
            # Let releases clean up any layout command held before the picker opened.
            return False
        panel = getattr(self._target_gui(action.target), "route_picker", None)
        if panel is None or not self._picker_control(action):
            return False
        self._stop_picker_commands(action.target)
        role = self.profile.ui_action("route_picker", action)
        if role in {"previous", "next"}:
            delta = -1 if role == "previous" else 1
            if panel.pad_step(delta):
                self._picker_scrolls[action.target] = [panel, delta, None]
        elif role == "clear":
            panel.pad_clear()
        elif role == "add":
            self._picker_scrolls.pop(action.target, None)
            panel.pad_add()
        elif role in {"cancel", "close", "back"}:
            self._picker_scrolls.pop(action.target, None)
            panel.cancel()
        return True

    def _picker_control(self, action: DeckAction) -> bool:
        return self.profile.ui_action("route_picker", action) is not None

    def _stop_picker_commands(self, target: Target) -> None:
        # These keys now work the picker, not commands started behind it before it opened.
        self._boosts.pop(target, None)
        self._scrolls.pop(target, None)
        self._sequences.pop(target, None)
        for key, (action, _dispatch) in tuple(self._context_repeats.items()):
            if key[0] == target and self._picker_control(action):
                self._context_repeats.pop(key, None)
        for button, entry in tuple(self._held_commands.items()):
            if (
                entry[0] == target
                and self.profile.ui.action(
                    "route_picker",
                    self.profile.buttons[button].action if button in self.profile.buttons else "ui_control",
                    button,
                )
                is not None
            ):
                self._held_commands.pop(button, None)

    def _config_panel_only(self, action: DeckAction) -> bool:
        """True when the LCS configuration panel is up on this pane and owns the action.

        That panel is worked *through* rather than glanced at -- four pages of radio rows with
        Back and Next below them -- so while it is up the pad drives the panel rather than the
        train: up and down move the highlight down the page's list, right marks the row it is
        on -- and turns the page with it, on a page whose list is the whole of what it asks --
        left puts back what that mark displaced, A marks and turns the page whether or not
        right would have, or presses Configure on the last page, which has no page after it,
        and B turns it back. What each of those means is the panel's own; see LcsConfigPanel's
        Gamepad section.

        Asked after the chooser, so a choice list opened over the panel still gets first
        refusal -- the topmost thing wins -- and, like it, a global-target action such as
        HALT resolves no gui and is never gated: HALT has to work whatever is on screen.

        The pane's own stick and trackpad are taken too, to scroll the page rather than to
        work anything on it; that is a rule of its own and the one thing here that is not a
        press, so see _config_panel_scrolled.

        Where this differs from the chooser is what it leaves alone. Only those five keys and
        those two analog controls are claimed, and the keys only on the press. The paddles and
        triggers still do their work, the stick's other axis still turns the engine round, and
        X still closes the panel through the popup handling every panel is closed by -- no
        second way to say it is written here, which could only come to disagree with the first.

        Releases fall through for a reason of their own: a control held *before* the panel
        came up is still held, and its release is the only word that it is not. Swallowed,
        it would leave a boost repeating or a horn sounding behind the panel, and every key
        the panel is worked with does its work on the press, so none of them needs one. The
        two analog controls are the exception that proves it: they are claimed in both phases
        because a stick's return to center is not a release of anything but the word that it
        has stopped, and what they were holding is let go as they are taken.
        """
        gui = self._target_gui(action.target)
        if gui is None or not getattr(gui, "lcs_config_visible", False):
            self._forget_config_scrolling(action.target)
            return False
        if self._config_panel_scrolled(action, gui):
            return True
        if action.phase != "pressed":
            return False
        role = self.profile.ui_action("lcs", action)
        if role in {"previous", "next"}:
            gui.move_lcs_config(forward=role == "next")
            return True
        if role == "mark":
            gui.mark_lcs_config()
            return True
        if role == "revert":
            gui.revert_lcs_config()
            return True
        if role == "advance":
            gui.advance_lcs_config()
            return True
        if role == "back":
            gui.back_lcs_config()
            return True
        return False

    def _config_panel_scrolled(self, action: DeckAction, gui: Any) -> bool:
        """True when this action is a pane's stick or trackpad scrolling its panel's page.

        The two analog controls each pane has of its own. Unlike the keys, which follow the
        focus, these are bound in the profile to one pane apiece -- axis 1 and the left pad to
        the left, axis 4 and the right pad to the right -- so the hand nearer a panel is the
        hand that scrolls it, and two panels can be read at once.

        The stick is held rather than pressed: its position is remembered and tick() moves the
        page by it every interval, the way a throttle is held. A trackpad reports where the
        finger is, so what is remembered is the last place it was and what is scrolled is the
        distance since -- the page follows the finger, as it does under a finger on the glass.

        Claimed by what the profile binds rather than by what the action is called: the pad's
        action is the quilling horn's, that being what a pad does when no panel is up, so it
        is taken only where a *touchpad* is bound to it for this very pane. A trigger bound to
        the same action keeps sounding the horn, which is the one the operator is holding.

        What is claimed is also released. A stick already pushed over when the panel came up
        has an entry in _throttles that tick() would go on ramping the engine from, and its
        return to center now arrives here instead of there, where it would have cleared it --
        so the engine's hold is dropped the moment the panel takes the control over. The same
        for the pad and a horn already sounding.
        """
        role = self.profile.ui_action("lcs", action)
        if role == "scroll":
            self._release_engine_analog(action.target)
            if action.value:
                self._config_scrolls[action.target] = max(-1.0, min(1.0, action.value))
            else:
                self._config_scrolls.pop(action.target, None)
            return True
        if role == "scroll_pad" and self._touchpad_bound(action):
            self._release_engine_analog(action.target)
            self._scroll_config_by_pad(action, gui)
            return True
        return False

    def _touchpad_bound(self, action: DeckAction) -> bool:
        """Whether a trackpad is what this pane's action was bound to in the profile."""
        return any(
            binding.action == action.name and binding.target == action.target
            for binding in self.profile.touchpads.values()
        )

    def _scroll_config_by_pad(self, action: DeckAction, gui: Any) -> None:
        """Move the panel's page by however far the finger has traveled down the pad.

        A fraction of zero is the finger lifted -- and equally the finger resting in the pad's
        top dead zone, which is why it is read as neither up nor down but as "start again":
        the stroke is forgotten, and the next report is a place rather than a distance. Which
        is also what keeps a finger set down in a new spot from throwing the page across it.
        """
        fraction = max(0.0, min(1.0, float(action.value)))
        if not fraction:
            self._config_pads.pop(action.target, None)
            return
        last = self._config_pads.get(action.target)
        self._config_pads[action.target] = fraction
        if last is not None:
            gui.scroll_lcs_config(round((fraction - last) * CONFIG_PAD_TRAVEL_PX))

    def _forget_config_scrolling(self, target: Target) -> None:
        """Let go of what a pane's stick and pad were doing to a panel that is no longer up.

        Where the finger was is remembered so the next report can be read as the distance it
        has traveled, and that reading only holds within one stroke on one page. A finger down
        when the panel closes goes on to work the horn, whose reports come nowhere near here,
        so without this the first touch after the panel reopened would be read as the travel
        since a place the finger left long ago -- the page thrown the length of a stroke
        nobody made.
        """
        self._config_scrolls.pop(target, None)
        self._config_pads.pop(target, None)

    @staticmethod
    def _remote_throttle_owner(gui) -> bool:
        # Qt distinguishes its own finishing claim from a foreign takeover. Legacy
        # frontends keep the existing state-based guard unless they explicitly opt in.
        owner = getattr(gui, "throttle_remote_owner", None)
        if isinstance(owner, bool):
            return owner
        return getattr(getattr(gui, "throttle_state", None), "is_remote_ramping", False) is True

    def _record_deflection(self, target: Target, value: float) -> None:
        """Note where a pane's throttle stick is, without sending anything.

        Center is a word in its own right rather than the absence of one: the record is
        flagged for settle and kept, so tick has a last visit in which to commit the lever
        the gesture has arrived at. A stick already at center that has no lever says nothing.
        """
        gui = self._target_gui(target)
        if self._remote_throttle_owner(gui):
            self._clear_lever(target)
            if value:
                self._blocked_throttles.add(target)
            else:
                self._blocked_throttles.discard(target)
            return
        if target in self._blocked_throttles:
            if not value:
                self._blocked_throttles.discard(target)
            return
        deflection = max(-1.0, min(1.0, value))
        lever = self._levers.get(target)
        if deflection == 0.0:
            if lever is not None:
                lever.value = 0.0
                lever.settling = True
                lever.steady_since = None
                lever.steady_value = None
            return
        if lever is None:
            lever = ThrottleLever(generation=getattr(gui, "throttle_generation", 0))
            self._levers[target] = lever
        if lever.steady_value is None or abs(deflection - lever.steady_value) > self.profile.hysteresis:
            # Held steady is measured from the last time the thumb moved, so a stick being
            # pushed further is not mistaken for one resting where it is.
            #
            # Against the deflection the clock started at, and only outside the hysteresis
            # band, because a thumb resting on a stick is never perfectly still: _normalize_axis
            # returns a continuously rescaled float and SDL reports every wobble, so comparing
            # exactly against the last reading restarts the clock on nearly every poll and a
            # real hold is never seen as one -- which would leave dwell behaving as release.
            lever.steady_since = None
            lever.steady_value = deflection
        if lever.value * deflection < 0.0:
            # The thumb has crossed center to the other side. What was asked for is now
            # behind the lever rather than ahead of it, so the new direction leads afresh
            # instead of waiting out the rate limit on a target it is traveling away from.
            lever.lead_target = None
            lever.last_commit = None
        lever.value = deflection
        lever.settling = False

    @staticmethod
    def _nudge_lever(gui, delta: float) -> int | None:
        """Move a pane's lever by delta speed steps, sending nothing.

        Duck-typed like every other call the router makes at a GUI: a panel with no lever to
        move simply has nothing here to be asked.
        """
        if not hasattr(gui, "nudge_throttle"):
            return None
        return gui.nudge_throttle(delta)

    def _lead(self, gui, lever: ThrottleLever, state, now: float) -> None:
        """Give the engine somewhere to be going while the stick is still held.

        One command at the first deflection of a gesture, aimed ahead of the lever, so the
        locomotive is visibly accelerating rather than waiting for the thumb to come off. It
        is re-aimed only when the lever has run past what was asked for -- a hold long enough
        to outlast its own lead -- and then no more often than throttle_commit_min_interval,
        so a held stick still does not command per tick. Nothing here is authoritative: the
        settle commit at the end of the gesture is, and a lead the gesture never reaches is
        retargeted back down by it on the same ramp.
        """
        if not hasattr(gui, "commit_throttle"):
            return
        speed_max = int(getattr(state, "speed_max", 0) or 0)
        if speed_max <= 0:
            return
        if lever.lead_target is not None:
            # Still short of what was last asked for: the ramp has work left to do and needs
            # nothing further said to it.
            overrun = lever.lever >= lever.lead_target if lever.value > 0 else lever.lever <= lever.lead_target
            if not overrun:
                return
            if (
                lever.last_commit is not None
                and now - lever.last_commit + 1e-9 < self.profile.throttle_commit_min_interval
            ):
                return
        target = lead_target(lever.lever, lever.value, self.profile, speed_max)
        if target == lever.lead_target:
            # The lead is pinned at an end of the range: repeating it would say nothing.
            lever.last_commit = now
            return
        lever.lead_target = target
        lever.last_commit = now
        gui.commit_throttle(target)

    def _dwell(self, gui, lever: ThrottleLever, now: float) -> None:
        """Send what the lever has reached when the stick is held still long enough.

        A pause under the dwell policy is read as "this is the speed I mean", so a long hold
        can be steered in stages without the thumb coming off. The clock is rearmed rather
        than left run down, so a stick held still indefinitely commits once per
        throttle_dwell instead of once per tick -- the per-poll stream the lever exists to
        stop. The lever itself is kept: it is still the stick's, and the settle at the end of
        the gesture remains what is authoritative.
        """
        if not hasattr(gui, "commit_throttle"):
            return
        if lever.steady_since is None or now - lever.steady_since + 1e-9 < self.profile.throttle_dwell:
            return
        lever.steady_since = now
        # And the band is re-anchored where the thumb now is, so a drift too slow to leave the
        # band in one dwell period is eventually noticed rather than accumulating unbounded.
        lever.steady_value = lever.value
        lever.last_commit = now
        gui.commit_throttle()

    @staticmethod
    def _commit_lever(gui) -> None:
        """Send one speed request for where a pane's lever came to rest."""
        if hasattr(gui, "commit_throttle"):
            gui.commit_throttle()
        if hasattr(gui, "clear_throttle"):
            gui.clear_throttle()

    def _clear_lever(self, target: Target) -> None:
        """Drop a pane's lever with nothing sent, and let its Speed slider go."""
        self._levers.pop(target, None)
        gui = self._target_gui(target)
        if gui is not None and hasattr(gui, "clear_throttle"):
            gui.clear_throttle()

    def _release_engine_analog(self, target: Target) -> None:
        """Let go of whatever this pane's stick and pad were holding the engine to.

        Called where a panel takes those controls over. Everything they hold is re-sent by
        tick() until something says to stop, and the word that would have said so is the one
        the panel has just claimed.
        """
        self._clear_lever(target)
        self._acc_throttles.pop(target, None)
        self._quills.pop(target, None)

    def _handle_admin_command(self, action: DeckAction) -> None:
        # An admin chord stands in for pressing and holding the matching admin panel
        # button: the press starts that button's hold (progress bar and all) and the
        # command fires only once it completes, so a chord cannot reboot or shut down
        # on a momentary fumble. The GUI re-checks that the panel is visible.
        gui = self._target_gui(action.target)
        if gui is None:
            return
        # hasattr rather than `handler = getattr(gui, ..., None)`: the router is
        # deliberately duck-typed, and PyCharm's getattr inference falls back to the
        # default's type when it cannot resolve the name, so the getattr form reports
        # "'None' object is not callable" on a call that is fine.
        if not hasattr(gui, "on_admin_command"):
            return
        gui.on_admin_command(ADMIN_COMMANDS[action.name], action.phase == "pressed")

    def _handle_scroll_boost(self, action: DeckAction) -> None:
        if action.phase != "pressed":
            # D-pad released: stop repeating both the catalog scroll and the
            # boost/brake command. A context repeat is dropped here too: the press may have
            # been taken by an accessory panel that the pane has since scoped away from, and
            # this release is the only word that the key is no longer held.
            self._scrolls.pop(action.target, None)
            self._boosts.pop(action.target, None)
            self._context_repeats.pop((action.target, action.name), None)
            return
        gui = self._target_gui(action.target)
        if gui is None:
            return
        # Otherwise the direction sends whatever the profile binds it to -- boost and brake by
        # default, each flagged to repeat. A repeating binding fires once immediately for
        # responsiveness and tick() re-sends it every repeat_interval while it is held.
        self._scrolls.pop(action.target, None)
        self._boosts.pop(action.target, None)
        self._send_dpad_command(gui, action)

    def _send_dpad_command(self, gui, action: DeckAction) -> None:
        """Send what the profile binds this D-pad direction to, if anything.

        Nothing bound means nothing sent: a profile may switch a direction off outright, which
        is the point of making the D-pad bindable rather than merely re-labeled.
        """
        binding = self.profile.dpad.get(action.name)
        if binding is None:
            return
        command = DPAD_ACTIONS.get(binding.action)
        if command is None:
            log.warning(f"Unknown dpad action: {binding.action}")
            return
        if (
            command in {"BOOST_SPEED", "BRAKE_SPEED"}
            and getattr(getattr(gui, "throttle_state", None), "is_remote_ramping", False) is True
        ):
            self._boosts.pop(action.target, None)
            self._boost_generations.pop(action.target, None)
            return
        if binding.repeat:
            self._boosts[action.target] = command
            self._boost_generations[action.target] = getattr(gui, "throttle_generation", 0)
        gui.on_engine_command(command)

    def _handle_select_smoke(self, action: DeckAction) -> None:
        if action.phase != "pressed":
            # Left/right do not repeat by default, so ordinarily only the press matters. A
            # profile may flag them repeat all the same, and then the release is what stops
            # tick() re-sending. Guarded on that flag so releasing a one-shot direction does
            # not cancel a repeat the other axis of the D-pad has running.
            binding = self.profile.dpad.get(action.name)
            if binding is not None and binding.repeat:
                self._boosts.pop(action.target, None)
            return
        gui = self._target_gui(action.target)
        if gui is None:
            return
        # Otherwise the direction sends whatever the profile binds it to, which by default is
        # the smoke output as a one-shot: right raises it (SMOKE_ON) and left lowers it
        # (SMOKE_OFF). Both resolve automatically per control type -- for a Legacy target
        # they step the smoke level up/down (Off/Low/Medium/High), and for a non-Legacy
        # (TMCC/Cab-1/R100) target they simply turn smoke on/off.
        self._send_dpad_command(gui, action)

    def _handle_direction(self, action: DeckAction) -> None:
        release_threshold = self.profile.direction_threshold - self.profile.hysteresis
        if abs(action.value) <= release_threshold:
            self._direction_latches.discard(action.target)
            return
        if abs(action.value) < self.profile.direction_threshold or action.target in self._direction_latches:
            return
        gui = self._target_gui(action.target)
        state = getattr(gui, "throttle_state", None) if gui is not None else None
        if state is None:
            return
        speed = int(getattr(state, "speed", 0) or 0)
        target_speed = int(getattr(state, "target_speed", 0) or 0)
        command = "FORWARD_DIRECTION" if action.value > 0 else "REVERSE_DIRECTION"
        is_current_direction = (
            bool(getattr(state, "is_forward", False))
            if command == "FORWARD_DIRECTION"
            else bool(getattr(state, "is_reverse", False))
        )
        self._direction_latches.add(action.target)
        if (speed != 0 or target_speed != 0) and is_current_direction:
            return
        gui.on_engine_command(command)

    @staticmethod
    def _context_chain(gui) -> tuple[str, ...]:
        """The contexts this pane is in, most specific first.

        A pane says so itself where it can: input_contexts is the property the GUI grew for
        this, and an empty tuple from it means an engine panel with nothing to remap. The
        fallback below reads the two predicates that came first, so a pane which only knows
        how to answer switch_active / route_active still gets its controls claimed.
        """
        chain = getattr(gui, "input_contexts", None)
        if chain is not None:
            return tuple(chain)
        if getattr(gui, "switch_active", False):
            return (SWITCH_CONTEXT,)
        if getattr(gui, "route_active", False):
            return (ROUTE_CONTEXT,)
        return ()

    def _handle_contexts(self, action: DeckAction) -> bool:
        """True when one of the pane's contexts claimed the action.

        The same idea as the open catalog's hold on the D-pad, generalised: while a pane is
        showing something other than an engine there is nothing in it to drive, so the
        controls that would drive one do that pane's job instead -- throw its switch, fire its
        route, work its accessory. Only the controls a context names are claimed, so HALT,
        focus, the catalog and everything else keep the meaning they have everywhere else.

        What each control does is a table entry rather than a branch here; this method holds
        only the parts a table cannot state -- the axis latch, the catalog's claw-back of the
        face buttons, and the clean-up of anything the pane had left running.
        """
        gui = self._target_gui(action.target)
        if gui is None:
            return False
        momentary_key = (action.target, action.name)
        if action.phase == "released" and momentary_key in self._momentary_holds:
            # A momentary output this control turned on is turned off by its release, whatever
            # the pane is showing by then. Resolving the chain again would miss it the moment
            # the pane's scope changed under the thumb, and the output would stay on.
            self._release_momentary(momentary_key)
            return True
        if action.phase == "changed" and momentary_key in self._momentary_holds:
            # The same for a stick, whose letting go is a value rather than an event: back
            # inside the hysteresis band is a release. Checked here, ahead of the chain, for
            # the reason above -- a pane re-scoped under the thumb must still be able to drop
            # the output. The action then carries on to whatever its context says now, so a
            # stick that has become an engine's throttle again is not left half-handled.
            if abs(action.value) <= self.profile.direction_threshold - self.profile.hysteresis:
                self._release_momentary(momentary_key)
        chain = self._context_chain(gui)
        if not chain:
            return False
        # Resolved fresh every time rather than cached: a pane's scope can change between two
        # presses of the same button, which is the clean-up case below.
        if action.name in AXIS_DIRECTION_NAMES:
            resolution = resolve_axis(chain, action.name, action.value, self.contexts)
        else:
            # The popup state travels with the question, one of the table's two carve-outs
            # being conditional on it: X is let go of while a popup is up so that it can close
            # it, and claimed like any other engine control when there is none. Only a button
            # action is carved out that way, so the axis path above has no use for it.
            resolution = resolve(
                chain,
                action.name,
                self.contexts,
                popup_visible=bool(getattr(gui, "popup_visible", False)),
            )
        if resolution is None:
            if action.name in AXIS_DIRECTION_NAMES:
                self._clear_context_latches(action.target, action.name)
            return False
        spec = resolution.context
        dispatch = resolution.dispatch
        if self.profile.ui_action("admin", action) == "modifier" and getattr(gui, "admin_visible", False):
            # L1 is the admin chord modifier while that panel is up, whatever the pane is
            # showing: a context that binds it has to let go, or the first half of a chord
            # would work the accessory as well as arming the chord.
            return False
        if self._catalog_has_taken(gui, action.name, spec):
            # The catalog is where the thing this pane shows gets picked, and A is how an
            # entry in it is confirmed: a reader looking at that list is re-scoping the pane
            # rather than working what it already holds, so neither face button is claimed
            # while it is up. Analog list scrolling is handled before this context routing;
            # the remaining controls still work the layout.
            #
            # Anything the control had left repeating goes with it, the way the release above
            # drops a held momentary output: a D-pad direction the catalog has taken must not
            # go on boosting the accessory underneath the list.
            self._context_repeats.pop((action.target, action.name), None)
            return False
        if dispatch is None and action.name in AXIS_DIRECTION_NAMES:
            self._clear_context_latches(action.target, action.name)
        if dispatch is not None and (dispatch.is_axis or dispatch.is_analog):
            # Drop any throttle this pane had pending: the stick does the pane's job now, and
            # a value left from before the pane changed scope would otherwise start ramping
            # whatever engine is put in the pane next.
            self._clear_lever(action.target)
            # Ordered rather than assumed exclusive: the loader drops a binding claiming two
            # axis modes, but the outcome is defined here even if one slips past it.
            if dispatch.is_analog:
                self._dispatch_analog(gui, action, dispatch)
            elif dispatch.axis_held:
                self._dispatch_axis_held(gui, action, dispatch)
            else:
                self._dispatch_axis(gui, action, spec, dispatch)
            return True
        if action.name in spec.clears_held:
            # The same clean-up the stick path does above, for what a face button can leave
            # running: Y sounds the horn every repeat_interval while it is held and A starts a
            # sequence-control burst, either of which may have been under way when the pane
            # changed scope. The release below is swallowed, so nothing else would stop tick()
            # re-sending a command at a pane with no engine in it.
            self._held_commands.pop(action.button, None)
            self._sequences.pop(action.target, None)
        if dispatch is not None:
            if dispatch.repeat:
                # Held-down repeat, the counterpart of the D-pad's boost/brake loop: the press
                # registers the binding and tick re-sends it until the release drops it.
                repeat_key = (action.target, action.name)
                if action.phase == "pressed":
                    self._context_repeats[repeat_key] = (action, dispatch)
                else:
                    self._context_repeats.pop(repeat_key, None)
            if dispatch.verb == VERB_ASC2_MOMENTARY:
                if action.phase == "pressed":
                    if not self._begin_momentary(gui, momentary_key):
                        return True
                else:
                    # A release with no hold recorded -- the press went to a pane with no gui,
                    # or clear() has been through since. The off goes through the hold
                    # book-keeping either way, so it cannot switch off an output another
                    # control is still holding.
                    self._release_momentary(momentary_key)
                    return True
            if action.phase == "pressed":
                self._dispatch(gui, action, dispatch, pressed=True)
            elif dispatch.both_phases:
                self._dispatch(gui, action, dispatch, pressed=False)
        # A release is swallowed rather than ignored: passed on it would clear a throttle or a
        # latch that the press it belongs to never set.
        return True

    def _catalog_has_taken(self, gui, action_name: str, spec: ContextSpec | None = None) -> bool:
        """Whether an open catalog has this pane's context let go of action_name.

        spec is the context the action has already resolved to, where the caller has one. tick
        has none -- it is re-sending a binding resolved on a press several ticks old -- so the
        chain is walked again for it. The catalog is asked about first, so that walk happens
        only while the list is actually up.
        """
        if not getattr(gui, "catalog_visible", False):
            return False
        if getattr(gui, "catalog_operates_selection", False) and action_name in {"sequence_control", "horn"}:
            return False
        if spec is None:
            chain = self._context_chain(gui)
            if not chain:
                return False
            resolution = resolve(chain, action_name, self.contexts)
            if resolution is None:
                return False
            spec = resolution.context
        return action_name in spec.yields_to_catalog

    def _begin_momentary(self, gui, hold: tuple[Target, str]) -> bool:
        """Capture the receiving pane and activate only its first held control."""
        if hold in self._momentary_holds:
            return False
        already_held = any(owner is gui for owner in self._momentary_holds.values())
        self._momentary_holds[hold] = gui
        return not already_held

    def _release_momentary(self, hold: tuple[Target, str]) -> None:
        """Let go of one momentary hold, switching the output off if it was the last.

        More than one control can hold the same output: the face button and the D-pad both
        reach an ASC2's momentary key, and so does the vertical stick. The off therefore
        belongs to whichever of them lets go last -- releasing the stick must not kill an
        output a thumb is still holding the button down for.

        "The same output" is the pane rather than the target name, because the two are not the
        same thing: the bundled profile aims the sticks at left and right and the buttons at
        focused, so two holds on one accessory routinely wear different target names.
        The receiving pane is captured on press, so moving focus cannot redirect a release.
        """
        if hold not in self._momentary_holds:
            # Nothing held here: a stick resting inside the dead band reports its position
            # every poll, and none of those is a release of something never pressed.
            return
        gui = self._momentary_holds.pop(hold)
        if gui is None:
            return
        if any(owner is gui for owner in self._momentary_holds.values()):
            return
        if hasattr(gui, "on_asc2_momentary"):
            gui.on_asc2_momentary(False)

    def _release_all_momentary(self) -> None:
        """Switch off every held output, rather than merely forgetting that it is held.

        What clear needs on a disconnect: a pad unplugged with the stick pushed over would
        otherwise leave a real relay closed with nothing left to open it. Each hold goes
        through _release_momentary, so an output held by two controls is still switched off
        once.
        """
        for hold in tuple(self._momentary_holds):
            self._release_momentary(hold)
        self._momentary_holds.clear()

    def _clear_context_latches(self, target: Target, action_name: str) -> None:
        """Clear every context's latch for a physical axis action."""
        latch = (target, action_name)
        for latches in self._context_latches.values():
            latches.discard(latch)

    def _dispatch_axis(self, gui, action: DeckAction, spec: ContextSpec, dispatch: Dispatch) -> None:
        # One fire per deflection, using the same threshold and latch as the direction
        # handling: a stick held over acts once, and has to come back near center before it
        # can act again.
        #
        # Each context keeps its own latch set, so a pane that changes from one to another
        # cannot arrive holding the other's latch.
        latches = self._context_latches.setdefault(spec.name, set())
        latch = (action.target, action.name)
        release_threshold = self.profile.direction_threshold - self.profile.hysteresis
        if abs(action.value) <= release_threshold:
            latches.discard(latch)
            return
        if abs(action.value) < self.profile.direction_threshold or latch in latches:
            return
        latches.add(latch)
        if dispatch.axis_signed and action.value <= 0:
            # Only up and right act. The latch is taken either way, so the stick still has to
            # re-center: coming back from a pull is a movement through the firing range rather
            # than a fire.
            return
        self._dispatch(gui, action, dispatch, pressed=True)

    def _dispatch_axis_held(self, gui, action: DeckAction, dispatch: Dispatch) -> None:
        """A stick that holds something on for as long as it is pushed over.

        The third axis mode, and the only one with two phases: the press when the deflection
        first crosses the profile's direction_threshold, the release when it falls back
        inside direction_threshold - hysteresis. The same band the latch uses, so a stick too
        light to throw a switch is too light to energize an output, and a value wandering
        either side of the threshold cannot chatter it.

        The hold is recorded rather than the press being counted, which is what makes the
        release survive a pane re-scoped under the thumb: _handle_contexts reads that record
        before it resolves the chain, so the off is sent from what is held rather than from
        what the pane is showing by the time the stick comes back.

        The sign is not consulted. A binding that wants up and down to differ says so by
        binding the two directional variants instead of the plain action, and never reaches
        here with the plain one.
        """
        hold = (action.target, action.name)
        if abs(action.value) <= self.profile.direction_threshold - self.profile.hysteresis:
            self._release_momentary(hold)
            return
        if abs(action.value) < self.profile.direction_threshold or hold in self._momentary_holds:
            # Inside the hysteresis band, or already holding: a stick held over reports its
            # position every poll and none of those is a fresh press.
            return
        if self._begin_momentary(gui, hold):
            self._dispatch(gui, action, dispatch, pressed=True)

    def _dispatch_analog(self, gui, action: DeckAction, dispatch: Dispatch) -> None:
        """Track a stick that drives a value rather than firing a command.

        The position is remembered and sent again on every tick for as long as the stick is
        held over, which is what makes a held stick keep an accessory moving: the command is a
        relative step, so one send would nudge it once and stop. Back at center the entry is
        dropped and the sending stops with it.
        """
        if dispatch.verb != VERB_ACC_THROTTLE:
            log.warning(f"Unknown analog dispatch verb: {dispatch.verb}")
            return
        if action.value == 0.0:
            self._acc_throttles.pop(action.target, None)
            return
        self._acc_throttles[action.target] = max(-1.0, min(1.0, action.value))
        gui.on_acc_speed_command(self._acc_relative_speed(action.value))

    @staticmethod
    def _acc_relative_speed(value: float) -> int:
        """A stick fraction as one of the speed slider's steps, never rounding down to zero.

        The same shaping the Cab-1 throttle uses: a light push is still a step, because a stick
        past its dead zone is a request for movement rather than for none.
        """
        magnitude = max(1, round(abs(value) * ACC_RELATIVE_SPEED_MAX))
        return int(math.copysign(min(ACC_RELATIVE_SPEED_MAX, magnitude), value))

    # noinspection PyUnusedLocal,unused-parameter
    @staticmethod
    def _dispatch(gui, action: DeckAction, dispatch: Dispatch, *, pressed: bool) -> None:
        """Send what one resolved binding asks for.

        The whole of the verb registry: the table says which verb applies and this says what
        each one costs in calls to the GUI. claim is the verb for a control a context takes and
        does nothing with, and so is the one that does not appear below.

        action is not read here and is taken all the same, so that this has the signature every
        _dispatch_* method above has: which of them handles a control is the profile's business,
        and a caller should not have to know that this one asks for less than its siblings.
        """
        verb = dispatch.verb
        if verb == VERB_SWITCH_THRU:
            gui.on_switch_command(True)
        elif verb == VERB_SWITCH_OUT:
            gui.on_switch_command(False)
        elif verb == VERB_ROUTE_FIRE:
            gui.on_route_command()
        elif verb == VERB_ACC_COMMAND:
            gui.on_acc_command(dispatch.command, dispatch.data)
        elif verb == VERB_ENGINE_COMMAND:
            gui.on_engine_command(dispatch.command, data=dispatch.data or 0)
        elif verb == VERB_LCS_ON:
            gui.on_lcs_command(True)
        elif verb == VERB_LCS_OFF:
            gui.on_lcs_command(False)
        elif verb == VERB_ASC2_MOMENTARY:
            gui.on_asc2_momentary(pressed)
        elif verb == VERB_SENSOR_TRACK_STEP:
            # The one verb that sends nothing: the highlight moves and stops there, so crossing
            # the ten options puts nothing on the wire. The write is asked for outright by the
            # two verbs below, which is what leaves room to change one's mind on the way.
            gui.on_sensor_track_step(dispatch.data or 0)
        elif verb == VERB_SENSOR_TRACK_SELECT:
            gui.on_sensor_track_select()
        elif verb == VERB_SENSOR_TRACK_REVERT:
            gui.on_sensor_track_revert()
        elif verb != VERB_CLAIM:
            # An unknown verb is logged and dropped rather than raised, matching the profile
            # loader's fallback discipline: a bad table entry must not take the gamepad out.
            log.warning(f"Unknown dispatch verb: {verb}")

    def ui_claims(self, action: DeckAction) -> bool:
        gui = self._target_gui(action.target)
        if gui is None:
            return False
        if getattr(gui, "controls_visible", False) or getattr(gui, "chooser_visible", False):
            return True
        contexts = (
            ("lcs", getattr(gui, "lcs_config_visible", False)),
            ("route_picker", getattr(gui, "route_picker", None) is not None),
            ("popup", getattr(gui, "popup_visible", False)),
            (self._catalog_context(gui), getattr(gui, "catalog_visible", False)),
            ("catalog", getattr(gui, "catalog_visible", False)),
            ("admin", getattr(gui, "admin_visible", False)),
            ("list", getattr(gui, "list_scroll_panel", None) is not None),
        )
        return any(active and self.profile.ui_action(name, action) is not None for name, active in contexts)

    def fires_on_press(self, target: Target) -> bool:
        """Whether a trigger aimed at this target acts the moment it is squeezed.

        Public because the input provider needs it: it has no view of the panels, and a
        trigger bound to startup/shutdown has to decide on the squeeze whether it is working
        the panel's switch or route (act now) or starting an engine (wait for the release,
        which is what tells a short press from a held one).

        True for both panel types the triggers are repurposed on, because the question is
        about the timing rather than about which of them is on display: neither a throw nor
        a fire has a held variant to wait for.
        """
        gui = self._target_gui(target)
        if gui is None:
            return False
        immediate = getattr(gui, "trigger_commands_immediate", None)
        if immediate is not None:
            return bool(immediate)
        return bool(getattr(gui, "switch_active", False) or getattr(gui, "route_active", False))

    def _target_gui(self, target: Target):
        if target == "left":
            return self._left()
        if target == "right":
            return self._right()
        if target == "focused":
            return self._focused()
        return None
