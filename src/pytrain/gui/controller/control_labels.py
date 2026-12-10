#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Human-readable labels for the Steam Deck controller bindings.

Everything here exists to turn a loaded ControlProfile into text a person can read on the
controls help screen. It is deliberately free of Tk so the whole mapping can be tested
without a display.

Two rules shape the design:

* **The profile is the source of truth.** A user may pass -controller_profile to
  make_gui and bind whatever they like, so nothing here assumes the bundled layout.
  Unknown buttons, axes and actions all degrade to something legible rather than raising.
  That covers the profile's settings as well as its bindings: what a throttle gesture does
  is chosen by throttle_commit, so the note on that row is derived from the loaded profile
  rather than written down here -- see THROTTLE_COMMIT_NOTES.
* **Engine commands name themselves.** Mixins.clean_title already turns
  REAR_COUPLER into "Rear Coupler", so the ~8 engine commands the profile can bind
  need no hand-written English. Only the handful whose enum name reads like a protocol
  constant ("Blow Horn One") get an override.
"""

from __future__ import annotations

from dataclasses import dataclass

from ...protocol.sequence.sequence_constants import SequenceCommandEnum
from ...protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from ...protocol.tmcc2.tmcc2_constants import TMCC2EngineOpsEnum
from .steam_deck_input import (
    DPAD_DOWN,
    DPAD_LEFT,
    DPAD_RIGHT,
    DPAD_UP,
    PANEL_COMMANDS,
    SEQUENCE_CONTROL,
    SEQUENCE_CONTROL_COMMAND,
    ControlProfile,
    ThrottleCommit,
)

# Joystick button index -> the glyph printed on the Deck. These are the numbers the
# profile's buttons section uses (JOYBUTTONDOWN/event.button), not SDL's game
# controller enum -- see the numbering note in steam_deck_input.py. Promoted from a
# comment into data so the help screen can name the button a binding is on.
DECK_BUTTON_LABELS: dict[int, str] = {
    0: "A",
    1: "B",
    2: "X",
    3: "Y",
    4: "L1",
    5: "R1",
    6: "View",
    7: "Menu",
    8: "Steam",
    9: "L3",
    10: "R3",
    15: "...",
    16: "R4",
    17: "L4",
    18: "R5",
    19: "L5",
}

# Axis index -> label. Sticks name their axis of travel; the triggers are just L2/R2.
ARROW_HORIZONTAL = "\u2194\ufe0e"  # left-right arrow
ARROW_VERTICAL = "\u2195\ufe0e"  # up-down arrow
# For the rows where only one way along an axis does anything, which the two-headed arrows
# above would misreport as four live deflections. Carrying the same U+FE0E text-presentation
# selector: without it the Deck's font stack renders the arrow as a color emoji, at a size
# that does not match the row it sits in.
ARROW_UP = "\u2191\ufe0e"  # upwards arrow
ARROW_RIGHT = "\u2192\ufe0e"  # rightwards arrow

# The stick axes, by the index the profile's axes section uses. Named because the context
# sections below have to name a particular stick rather than whatever the profile happens
# to bind to it, and a bare 4 in that code says nothing.
LEFT_STICK_HORIZONTAL = 0
LEFT_STICK_VERTICAL = 1
RIGHT_STICK_HORIZONTAL = 3
RIGHT_STICK_VERTICAL = 4

DECK_AXIS_LABELS: dict[int, str] = {
    LEFT_STICK_HORIZONTAL: f"Left stick {ARROW_HORIZONTAL}",
    LEFT_STICK_VERTICAL: f"Left stick {ARROW_VERTICAL}",
    2: "L2",
    RIGHT_STICK_HORIZONTAL: f"Right stick {ARROW_HORIZONTAL}",
    RIGHT_STICK_VERTICAL: f"Right stick {ARROW_VERTICAL}",
    5: "R2",
}

DECK_TOUCHPAD_LABELS: dict[int, str] = {
    0: "Left trackpad",
    1: "Right trackpad",
}

# Order buttons appear in when rendering a chord. A chord's buttons are stored as a
# frozenset, so the modifier-first reading order ("L1 + X", never "X + L1") has to come
# from somewhere: shoulders and stick clicks lead, face buttons trail. Anything absent
# sorts last, by index.
CHORD_BUTTON_PRECEDENCE: tuple[int, ...] = (4, 5, 9, 10, 6, 7, 15, 16, 17, 18, 19, 0, 1, 2, 3)

# Actions with no command enum behind them, plus overrides for the few whose enum name
# reads badly. Anything not listed here falls through to the enum's clean_title, and
# anything with no enum either falls through to a titleized version of the action name --
# which is what keeps a custom profile's invented action names readable.
ACTION_LABELS: dict[str, str] = {
    # Analog control of the focused pane.
    "throttle": "Throttle",
    "direction": "Direction",
    # App/UI actions: no engine command, so no enum to name them.
    "halt": "HALT - emergency stop",
    "focus_left": "Focus left pane",
    "focus_right": "Focus right pane",
    "focus_toggle": "Swap focused pane",
    # Qualified on the row rather than left to a heading: the bundled profile has this on
    # Menu, which GLOBAL_SECTION_BUTTONS files under the global heading, yet the binding
    # targets the focused pane -- so it is the one row up there that the heading cannot
    # speak for. The qualifier itself is in ACTION_NOTES below, in the same words as the
    # focus-scoped section titles: it is an aside on the action, and the help screen draws
    # every aside a size down.
    "scope_catalog": "Open catalog",
    "show_controls": "Show these controls",
    "admin_quit": "Quit PyTrain **",
    "admin_update": "Update PyTrain **",
    "admin_reboot": "Reboot **",
    "admin_shutdown": "Shut down **",
    # Phrasing overrides. "horn" resolves to BLOW_HORN_ONE ("Blow Horn One") and the
    # startup/shutdown pair splits into IMMEDIATE/DELAYED variants, none of which is
    # what you want to read on a help screen.
    "horn": "Horn",
    "quilling_horn": "Quilling horn",
    "startup": "Startup",
    "shutdown": "Shutdown",
    # Deliberately no "quilling_horn" override for the trackpads: they are analog, and
    # "Quilling horn" already reads correctly.
    "sequence_control": "Sequence control",
    # The D-pad is not part of the profile (see FIXED_SECTIONS below), but its action
    # names go through the same resolver.
    DPAD_UP: "Boost speed",
    DPAD_DOWN: "Brake speed",
    DPAD_LEFT: "Smoke down",
    DPAD_RIGHT: "Smoke up",
}


# Per-action notes the profile cannot express. Kept next to ACTION_LABELS so a new action
# gets both in one place.
ACTION_NOTES: dict[str, str] = {
    # LONG_PRESS_ACTIONS splits these into IMMEDIATE and DELAYED variants. "w" rather than
    # "with": these two rows live in the middle column, which is the narrow one, and they
    # were the pair that wrapped onto a second line there once the Deck's font came out
    # wider than the one this was measured on. Nothing is lost -- the note is read as a
    # qualifier on the action beside it, not as a sentence.
    "startup": "hold: w dialog",
    "shutdown": "hold: w dialog",
    # A note rather than part of the label (see "scope_catalog" above), so the one
    # parenthesised phrase that used to be baked into an action string is drawn like the
    # other six -- a size down, in the note column. Left in the label it would have been the
    # only full-size parenthesis on the screen, beside six small ones.
    "scope_catalog": "w focus",
    # No "throttle" entry: that row's note depends on a profile setting rather than on the
    # action, so it is derived from the loaded profile. See THROTTLE_COMMIT_NOTES below.
}

# The action whose note the profile decides, rather than this module.
THROTTLE_ACTION = "throttle"

# The throttle row's note, by the policy the profile commits on.
#
# The stick works a virtual lever rather than the engine directly: it moves the pane's Speed
# slider, and what the slider reads is what is sent. Worth a note because the behavior is not
# what an axis row otherwise implies -- the reader would expect the stick to be the throttle,
# and it is the hand on the throttle instead.
#
# The slider half of that is left for the slider to say: it visibly moves under the thumb, so
# the one thing a reader cannot see is *when* the engine is told -- which is the whole of what
# these say. And that is the profile's answer, not this module's: throttle_commit selects it,
# so the note is looked up from the loaded profile instead of written down beside the label.
# Written down it was a second place for the policy to be recorded, and the wrong one: change
# steam_deck_default.json and the screen would go on describing the policy it used to ship,
# while an operator who selected another one would read someone else's.
#
# All three are kept short. Said in full ("sets target; sends on a pause") this became the
# longest string on the screen and took the Joysticks column past the width the Deck's display
# has for it, so each of these stays inside the note budget the columns are priced at -- see
# NOTE_SIZE in controls_panel.py.
THROTTLE_COMMIT_NOTES: dict[ThrottleCommit, str] = {
    # A command at the first deflection, aimed ahead of where the lever has reached, and
    # another when the thumb comes off: the engine is under way during the gesture, which is
    # what "ahead" says -- it is going somewhere the lever has not reached yet.
    ThrottleCommit.LEAD: "sends ahead",
    # Nothing at all until the thumb comes off, so what the reader has to know is that the
    # slider moving is not the engine moving.
    ThrottleCommit.RELEASE: "lift to send",
    # A pause reads as "this is the speed I mean". Under the bundled policy that pause is how
    # a command goes out, and the release is only the last of them.
    ThrottleCommit.DWELL: "pause to send",
}

# Headings for the sections that describe one kind of panel: the bindings there apply only
# while that panel is the focused one, which is what "(w focus)" says. Panel type first, the
# qualifier trailing in the same words every focus-scoped section uses, so they read as a
# family and sort together in the eye, and so the panel types still to come -- Aux -- need no
# new phrasing invented for them, as Routes did not. "w" rather than "with" throughout: these
# headings lead the narrow columns, and the spelled-out word wrapped them.
#
# The popup section is the exception: what it describes is not one kind of panel but any of
# them, which a "<type> (w focus)" heading cannot say.
ADMIN_PANEL_TITLE = "Admin Panel (w focus)"
CATALOG_PANEL_TITLE = "Catalog Panel (w focus)"
# Named for the panel rather than for what it programs: "LCS Module Configuration" is what
# the panel's own title band says, and the two words that survive an abbreviation of it are
# the two a reader scanning the headings needs. It led the narrow column, where the full
# name wrapped the heading onto a second line.
#
# Not drawn as things stand: the section is held out of controls_summary until the screen
# has a second page a reader would think to turn to. See FIXED_LCS_CONFIG_ENTRIES and the
# layout note at the end of controls_summary.
LCS_CONFIG_PANEL_TITLE = "LCS Config (w focus)"
SWITCH_PANEL_TITLE = "Switches (w focus)"
ROUTE_PANEL_TITLE = "Routes (w focus)"
POPUP_PANEL_TITLE = "While a panel is open"

# The two sections whose bindings act on whichever pane has focus rather than on a pane of
# their own. Named, like the panel titles above, so the help screen and its tests cannot
# drift apart over a string. Joysticks and Trackpads want no such qualifier: every one of
# their rows already carries LEFT or RIGHT.
BUTTONS_TITLE = "Buttons (w focus)"
DPAD_TITLE = "D-pad (w focus)"

# Chord actions the router drops unless the admin panel is displayed. Split into their
# own section so that caveat is stated once in the heading rather than repeated on every
# row -- four copies of it made the Chords column the widest thing on screen. The hold is
# the same story one level down: all four take the same three seconds, so it is said once
# under them as the section's note rather than four times as "(hold 3s)" on the rows.
#
# Worded as the admin panel words it: the chord starts that panel's own button hold (see
# ADMIN_COMMANDS in steam_deck_input.py), and the panel labels those buttons "Hold for 3
# seconds" -- so the screen describing it says the same thing rather than an abbreviation
# of it. Three seconds is AdminPanel's hold_threshold default, not a number of its own.
ADMIN_CHORD_ACTIONS = frozenset({"admin_quit", "admin_update", "admin_reboot", "admin_shutdown"})
ADMIN_PANEL_NOTE = "** Hold for 3 seconds"
# Chords that work whatever is on screen get their own heading too. Said per row as
# "(anywhere)" it wrapped both entries onto a second line, which made this column tall
# enough to push the Close button off the bottom of the display.
# Named for the scope rather than the input, because it now heads the first column: what
# these two chords do applies everywhere, which is the first thing worth reading, and
# "Chords - global" spent half its width repeating a word the rows already show. It also
# leaves the heading true of the buttons listed above them, which are no chords at all.
GLOBAL_CHORD_TITLE = "Global"

# Buttons drawn in that section rather than with the rest of the buttons. Named by index
# because no binding says it: in the bundled profile View and the stick clicks are on
# global actions and Menu on a pane-scoped one, so target sorts them apart. What they
# share is what the heading claims -- none of them does anything to the engine in front of
# you, and all of them keep working whatever is on screen. What they do instead is decide
# which pane the rest of the screen is talking about, which is worth reading before those
# commands rather than as four rows in the middle of them.
#
# Which pane they act on is not shared: Menu's bundled action targets the focused pane, so
# its label says so itself (see "scope_catalog" above) rather than leaning on the heading.
GLOBAL_SECTION_BUTTONS = frozenset({6, 7, 9, 10})

# Where the trigger rows land among the buttons. The triggers are analog and once had a
# section of their own, but with the quilling horn moved to the trackpads they do what a
# button does -- one action on a pull -- and a two-row section spent a heading saying so.
# On the Deck L2/R2 sit directly under L1/R1, so they read directly after them.
TRIGGER_AFTER_BUTTON = 5


def _sentence_case(text: str) -> str:
    """ "Rear Coupler" -> "Rear coupler".

    clean_title is title-cased, which next to the sentence-cased entries in
    ACTION_LABELS reads like two different screens. None of the command names contain a
    proper noun, so lowering everything after the first letter is safe.
    """
    return text[:1].upper() + text[1:].lower() if text else text


def command_label(command: str) -> str | None:
    """Friendly name for a PyTrain command name, or None if it resolves to no enum.

    Tried against the same enums EngineGui.do_engine_command uses, minus its
    Legacy/TMCC branching: the wording is identical either way, only the wire command
    differs.
    """
    for member in (
        TMCC2EngineOpsEnum.look_up(command),
        SequenceCommandEnum.by_name(command),
        TMCC1EngineCommandEnum.by_name(command),
    ):
        if member is not None:
            return _sentence_case(member.clean_title)
    return None


def action_label(action: str) -> str:
    """Friendly name for a profile action, always returning something printable."""
    if action in ACTION_LABELS:
        return ACTION_LABELS[action]
    command = PANEL_COMMANDS.get(action)
    if command is None and action == SEQUENCE_CONTROL:
        command = SEQUENCE_CONTROL_COMMAND
    if command is not None:
        label = command_label(command)
        if label is not None:
            return label
    # A custom profile can name an action anything; render it rather than blowing up.
    return _sentence_case(action.replace("_", " "))


def action_note(action: str, profile: ControlProfile | None = None, default: str = "") -> str:
    """The note printed beside an action, for the profile it is bound in.

    ACTION_NOTES answers for almost every one of them, because almost every note is true of
    its action wherever it is bound. The throttle is the exception: when a gesture reaches
    the engine is chosen by the profile's throttle_commit, so its note is read off the loaded
    profile rather than written down.

    A profile is optional so a caller with no profile in hand still gets the notes that do
    not need one, and an unrecognized commit policy falls back the way an unknown action does
    -- to the default, rather than raising on the help screen.
    """
    if action == THROTTLE_ACTION and profile is not None:
        return THROTTLE_COMMIT_NOTES.get(profile.throttle_commit, default)
    return ACTION_NOTES.get(action, default)


def button_label(index: int) -> str:
    return DECK_BUTTON_LABELS.get(index, f"Button {index}")


def axis_label(index: int) -> str:
    return DECK_AXIS_LABELS.get(index, f"Axis {index}")


def touchpad_label(index: int) -> str:
    return DECK_TOUCHPAD_LABELS.get(index, f"Touchpad {index}")


def stick_label(horizontal_axis: int) -> str:
    """Both of one stick's axes on a single row: "Left stick ↔ / ↕".

    Named from DECK_AXIS_LABELS rather than written out, so a row about a stick cannot end
    up calling it something the Joysticks section does not: the horizontal label already
    reads "<side> stick ↔", leaving only the other arrow to append.

    Horizontal first, and taken from that axis for the same reason: the only row using this
    pairs the arrows off against "thru / out", and it is the direction axis that throws a
    switch through. Reversing the words instead would leave the two rows of that section
    naming the two throws in opposite orders.
    """
    return f"{axis_label(horizontal_axis)} / {ARROW_VERTICAL}"


def stick_deflection_label(vertical_axis: int) -> str:
    """One stick's two live deflections on a single row: "Left stick ↑ / →".

    stick_label's twin for the rows where only one way along each axis does anything. The
    side comes from DECK_AXIS_LABELS for the same reason it does there -- one vocabulary for
    one stick -- but the arrow it carries is replaced rather than appended to, because the
    two-headed one would promise four live deflections out of two.
    """
    side = axis_label(vertical_axis).replace(ARROW_VERTICAL, "").strip()
    return f"{side} {ARROW_UP} / {ARROW_RIGHT}"


def chord_label(buttons: frozenset[int]) -> str:
    """Render a chord's buttons modifier-first, e.g. "L1 + X"."""

    def sort_key(index: int) -> tuple[int, int]:
        try:
            return CHORD_BUTTON_PRECEDENCE.index(index), index
        except ValueError:
            return len(CHORD_BUTTON_PRECEDENCE), index

    return " + ".join(button_label(index) for index in sorted(buttons, key=sort_key))


def target_suffix(target: str) -> str:
    """Pane qualifier for a binding, or "" when it follows the focused pane.

    In landscape mode every analog control is pane-scoped, and which pane a stick drives
    is the thing people get wrong.
    """
    if target == "left":
        return " LEFT"
    if target == "right":
        return " RIGHT"
    return ""


@dataclass(frozen=True)
class ControlEntry:
    input: str
    action: str
    note: str = ""


@dataclass(frozen=True)
class ControlSection:
    title: str
    entries: tuple[ControlEntry, ...]
    # True for sections a custom profile cannot change. Rendered differently so the
    # screen does not imply the D-pad is remappable when it is not.
    fixed: bool = False
    # True for a section that opens a column rather than filling out the one in progress.
    # Without it a column break is an accident of arithmetic: ControlsPanel packs greedily
    # against a row budget it derives from the display, so the panel sections led the last
    # column at a budget of 20 rows and were pulled up into the bottom of the middle one
    # at 22 -- the budget the Deck itself derives.
    starts_column: bool = False
    # A footnote for the section as a whole, drawn under its rows. For what is true of
    # every row in it: as a per-row note it is the same words two, three, four times over,
    # widening the narrowest thing on the screen to say once what it says repeatedly.
    note: str = ""


# The D-pad is handled directly by DeckInputRouter (_handle_scroll_boost /
# _handle_select_smoke) and has no profile section, so these entries are static. Same
# for the context-sensitive remaps, which live in module constants rather than the
# profile.
FIXED_DPAD_ENTRIES: tuple[ControlEntry, ...] = (
    ControlEntry("Up / Down", "Boost / brake speed", "repeats"),
    ControlEntry("Left / Right", "Smoke down / up", ""),
)

FIXED_CATALOG_ENTRIES: tuple[ControlEntry, ...] = (
    ControlEntry("Up / Down", "Scroll entries", ""),
    ControlEntry("R1 + Up / Down", "Jump to first / last", ""),
    ControlEntry("Right or A", "Select entry", ""),
    # X as well as D-pad left: the catalog is one of the pane's popups, so the router's
    # close-popup button dismisses it too. Stated here rather than left to the popup
    # section further down the column, because a reader looking at the catalog is asking
    # how to get out of the catalog -- and both ways out on one row read as "Right or A"
    # already does for choosing an entry.
    ControlEntry("Left or X", "Close catalog", ""),
)

FIXED_POPUP_ENTRIES: tuple[ControlEntry, ...] = (ControlEntry("X", "Close the panel on screen", ""),)

# Held out of controls_summary as things stand, and kept here rather than thrown away
# because what is wrong with them is not what they say: five rows filled the middle column
# to the last row of the budget the fallback ruler allows, and a display that derives a row
# less answers that with a second page rather than with a broken line. See the layout note
# at the end of controls_summary for what that costs, and put them back when there is a way
# to show a page beyond the first that a reader would find. Everything below is the record
# of why each row reads as it does, which is worth no less for the section being off screen.
#
# The LCS module configuration panel is worked *through* rather than glanced at -- four pages
# of radio rows with Back and Next under them -- so DeckInputRouter (_config_panel_only) puts
# five keys and the pane's own two analog controls on the panel while it is up, and the D-pad
# section above is untrue of them.
#
# Five keys on three rows, pairing two inputs against two actions the way the D-pad's
# "Up / Down" pairs with "Boost / brake speed": the pad's two axes do one thing each, and the
# face buttons say where the panel goes. The words are the panel's own (LcsConfigPanel.pad_mark,
# pad_revert, pad_advance, pad_back), so the screen and the panel cannot come to describe the
# same key in two vocabularies.
#
# "and Next" on the right row, because that is what right mostly does: on a page whose list
# is the whole of what it asks -- which module, which of a module's settings -- choosing is
# finishing, so right chooses and turns the page. It is not the whole truth, and the row it
# would take to tell it is not there: on the address page, where the ID is typed with a
# finger, right chooses and stays. Stated this way round because the pages right turns are
# the ones the operator walks through, and the row above A is where a reader learns that
# choosing goes somewhere; see LcsConfigPanel.pad_mark_turns_page.
#
# A keeps a row of its own even so: it turns the page right leaves alone, and it is the only
# key that presses Configure. That press is what earns the words on its row -- on the last
# page there is no page to turn to and A programs the module, which is a surprise worth
# stating after three pages where A meant "next". Named on that row rather than on one of its
# own or in a note, both of which cost a row -- a note is drawn beside the action and takes
# its width off it (146px for two words), which wraps the row. As it stands the row measures
# 320px of the 320px the fallback ruler breaks a row at, so a word more wraps it; that wrap
# used to cost a row the column could find, and with the stick and the pad on a fourth row it
# cannot -- the column now holds 20 of the 20 ROWS_PER_COLUMN falls back to. The real screen
# measures its own font and hands each column what its rows need rather than taking the
# fallback's word for any of this.
#
# The stick and the pad take a fourth row, and they are the one thing here that is not a
# press: they scroll the page rather than work anything on it (see
# DeckInputRouter._config_panel_scrolled). Worth the row because a page can be taller than
# the screen leaves room for, and every other row in this section works the controls *on* the
# page -- a reader who has run out of page has nothing here to reach for otherwise. One row
# for the two of them because they do the one thing: the stick is held over and the page
# moves while it is, the pad is dragged and the page follows the finger.
#
# It is the pane's own stick and pad rather than the focused pane's, and the row does not say
# so. The heading's "(w focus)" understates that rather than misreporting it -- the panel you
# are working is on the pane you gave focus to, and what goes unsaid is only that a second
# panel on the other pane scrolls from the other hand. Saying it costs the page: the columns
# are packed once to the even split before they are measured, which leaves this section's rows
# 165px on a font drawing 10px to the character, and this row measures 150 of it. "Scroll the
# page, own pane" wants 250, wraps there, packs the section a row taller and lands the switch
# and route sections on a second page.
#
# "Pad" rather than "trackpad" is the same economy one column over. The keycap measures 130px
# where the section already spends 140 on "Right / Left", so the section asks for no more width
# than it did and the page grows by nothing; spelled out it measures 180, which is 40px onto the
# widest thing in the section and 40-52px further past the right edge of a display the columns
# already overrun.
#
# X is not among them, and deliberately: it closes this panel through the same close-popup
# handling every popup uses, which the popup section directly above these rows already
# states. Repeating it here would be a second place for it to go stale, and the reader
# asking how to get out of the panel has it on the row above.
#
# "Choose" rather than a row apiece for what choosing means on each kind of page: on the one
# page whose only control is a tick box, right ticks it and left clears it -- the same
# sentence with a different widget under it, and the other page right chooses on without
# turning. Naming either exception would cost the row that says what B does.
FIXED_LCS_CONFIG_ENTRIES: tuple[ControlEntry, ...] = (
    ControlEntry("Up / Down", "Move the highlight", ""),
    ControlEntry("Right / Left", "Choose and Next / undo", ""),
    ControlEntry("A / B", "Choose, Next or Configure / Back", ""),
    ControlEntry("Stick / Pad", "Scroll the page", ""),
)

# A panel showing a track switch has no engine to drive, so DeckInputRouter (_handle_switch)
# claims the controls that would drive one. Stated as its own section rather than as notes on
# the joystick and trigger rows above, which describe what those controls do with an engine.
#
# Each stick is named as the Joysticks section names it, and carries the same LEFT/RIGHT pane
# suffix: the reader here is asking what that very same control does once a switch is on
# display, and "Stick" with an "own pane" note named no stick at all. One row per stick
# rather than one per axis, with the arrows pairing off against "thru / out" the way the
# D-pad's "Up / Down" pairs with "Boost / brake speed" -- four rows a column can hold,
# where five sent the whole section onto a second page nobody would think to turn to.
# The heading says "Switch", so the rows do not repeat it; that also keeps every row on
# one line, which the "(own pane)" wording did not manage.
#
# That pairing is why the horizontal arrow leads: left or right throws a switch through and
# up or down throws it out, so a row reading "↕ / ↔" would hand the reader the two throws
# the wrong way round. The words stay "thru / out" here and in the row above, rather than
# one row of the section naming the two throws in the opposite order to the other.
#
# The face buttons share the trigger row rather than taking one of their own, the way the
# catalog section's "Right or A" names both ways of choosing an entry: they say the very
# same thing -- thru is A or L2, out is Y or R2 -- and a second row saying it again would
# fill the last column to exactly the budget ROWS_PER_COLUMN falls back to. It is free on
# width as well: the combined keycap measures narrower than the "Right stick" row below it.
FIXED_SWITCH_ENTRIES: tuple[ControlEntry, ...] = (
    ControlEntry("A / Y or L2 / R2", "Throw thru / out", ""),
    ControlEntry(stick_label(LEFT_STICK_HORIZONTAL), "Throw thru / out" + target_suffix("left")),
    ControlEntry(stick_label(RIGHT_STICK_HORIZONTAL), "Throw thru / out" + target_suffix("right")),
)

# The same story one panel type along: a panel showing a route has no engine in it either,
# so DeckInputRouter (_handle_route) claims those same controls to fire the route.
#
# Laid out row for row as the switch section above is, and for its reason: the reader here is
# asking what that very same stick does once a route is on display, so it is named the way
# that section names it and carries the same LEFT/RIGHT pane suffix. One row saying "either
# stick" and "own pane" fitted the column with a row to spare, but it made the reader work
# out which pane fires from a sentence rather than read it off the row, and it named no stick
# at all -- the objection that put the sides into the switch rows in the first place.
#
# What differs from a switch is the arrows and the single action. A route has no un-fire, so
# both triggers do the one thing, and only a positive deflection fires -- hence "↑ / →" where
# the switch rows carry "↕ / ↔", which here would promise four live deflections out of two.
#
# It is also why one face button appears here where the switch row names two: A fires, and Y
# is claimed but fires nothing -- the swallow the down and left deflections get -- so naming
# it would promise a second way to fire that does not exist. So this row reads "A or L2 / R2"
# rather than repeating the switch section's "A / Y or L2 / R2" -- three ways to say the one
# thing, all on the row that has room for them.
#
# Nothing on the screen states the swallow. A control that does nothing is not worth a row,
# and this section already leaves the other two deflections unsaid for that reason -- the
# switch section has none to state, every control it claims doing one of the two things a
# switch can be asked to do.
FIXED_ROUTE_ENTRIES: tuple[ControlEntry, ...] = (
    ControlEntry("A or L2 / R2", "Fire route", ""),
    ControlEntry(stick_deflection_label(LEFT_STICK_VERTICAL), "Fire route" + target_suffix("left")),
    ControlEntry(stick_deflection_label(RIGHT_STICK_VERTICAL), "Fire route" + target_suffix("right")),
)


# Reading order within the Joysticks section: each pane's throttle before its direction,
# left pane before right. Sorting by axis index gave direction first, which is not how
# anyone thinks about a throttle.
_STICK_ACTION_ORDER = ("throttle", "direction")
_STICK_TARGET_ORDER = ("left", "right", "focused", "global")


def _stick_order(binding, index: int) -> tuple[int, int, int]:
    def rank(value: str, order: tuple[str, ...]) -> int:
        return order.index(value) if value in order else len(order)

    return rank(binding.target, _STICK_TARGET_ORDER), rank(binding.action, _STICK_ACTION_ORDER), index


def controls_summary(profile: ControlProfile) -> tuple[ControlSection, ...]:
    """Build the help screen's content from a loaded profile.

    Pure: no Tk, no globals. Sections with no entries are dropped, so a stripped-down
    custom profile does not leave empty headings on screen.
    """
    sticks: list[ControlEntry] = []
    triggers: list[ControlEntry] = []
    for index in sorted(profile.axes, key=lambda i: _stick_order(profile.axes[i], i)):
        binding = profile.axes[index]
        # No "inverted" note: whether the profile inverts the axis is an implementation
        # detail, and the resulting behavior is what the reader cares about.
        entry = ControlEntry(
            axis_label(index),
            action_label(binding.action) + target_suffix(binding.target),
            action_note(binding.action, profile),
        )
        (triggers if binding.trigger else sticks).append(entry)

    pads = [
        ControlEntry(
            touchpad_label(index),
            action_label(profile.touchpads[index].action) + target_suffix(profile.touchpads[index].target),
        )
        for index in sorted(profile.touchpads)
    ]

    buttons: list[ControlEntry] = []
    global_buttons: list[ControlEntry] = []
    for index in sorted(profile.buttons):
        binding = profile.buttons[index]
        entry = ControlEntry(
            button_label(index),
            action_label(binding.action) + target_suffix(binding.target),
            action_note(binding.action, profile, "repeats" if binding.repeat else ""),
        )
        (global_buttons if index in GLOBAL_SECTION_BUTTONS else buttons).append(entry)
        if index == TRIGGER_AFTER_BUTTON:
            buttons.extend(triggers)
            triggers = []
    # A profile that binds nothing to the bumper still has to show its triggers.
    buttons.extend(triggers)

    chords: list[ControlEntry] = []
    global_chords: list[ControlEntry] = []
    admin_chords: list[ControlEntry] = []
    for chord in profile.chords:
        entry = ControlEntry(
            chord_label(chord.buttons),
            action_label(chord.action) + target_suffix(chord.target),
            action_note(chord.action, profile),
        )
        if chord.action in ADMIN_CHORD_ACTIONS:
            # The hold these all share is the section's note, so the rows say only what
            # differs between them.
            admin_chords.append(entry)
        elif chord.target == "global":
            global_chords.append(entry)
        else:
            # A custom profile may bind a pane-scoped chord; it does not belong under a
            # heading that promises the binding works anywhere.
            chords.append(entry)

    # Reading order, which is also column order: ControlsPanel flows these into columns in
    # sequence, so this tuple is where the layout is decided. The bundled profile lands as
    # three columns -- what works anywhere and the analog controls, then everything you
    # press, then nothing but the sections about one kind of panel. Keeping those together
    # in the last column is the point: a reader asking "what does this do while a panel is
    # up" has one place to look, and the D-pad, which answers a different question, closes
    # the column before rather than sitting in the middle of that list. starts_column says
    # that in the layout instead of leaving it to how the rows happen to add up.
    #
    # The popup section is the one that closes the middle column instead, which is where the
    # row the Routes sticks needed came from: those four panel sections and the admin note
    # fill the last column to within a row of the budget ROWS_PER_COLUMN falls back to, and a
    # row more put the catalog behind a page turn nobody would think to take. It is the
    # section that could move, because it is the one that is not about a kind of panel at all
    # -- it is X, closing whatever is on screen -- so it reads as well at the foot of the
    # buttons as it did at the head of a list of panel types, and the catalog states its own
    # way out on its own rows regardless.
    #
    # The arithmetic, measured against the budget ROWS_PER_COLUMN falls back to, which is the
    # tightest the screen is ever drawn at: 15 rows, then 18, then 19, out of 20 apiece. The
    # three in hand are the LCS panel's section, which is not among these and is why the
    # D-pad reads down here rather than up with the sticks. Listed after the popup row it
    # made 57 rows split 18, 20, 19 -- inside the fallback budget, and a row over the 19 a
    # real display can derive. A middle column one row too tight is not answered here with a
    # broken line: the LCS rows take the third column, the switch section has to open one
    # (starts_column), and the four sections about a kind of panel open a fourth. A fourth
    # column is page two, which is reached with the D-pad and which nothing on the first page
    # says is there -- so the reader asking what a control does while a panel is up was left
    # with the popup row and the LCS rows, and no sign of the switches, the routes, the admin
    # chords or the catalog. The rows themselves are kept (FIXED_LCS_CONFIG_ENTRIES) against
    # a second page a reader would think to turn to.
    sections = (
        ControlSection(GLOBAL_CHORD_TITLE, tuple(global_buttons + global_chords)),
        ControlSection("Joysticks", tuple(sticks)),
        ControlSection("Trackpads", tuple(pads)),
        ControlSection(BUTTONS_TITLE, tuple(buttons)),
        ControlSection("Chords", tuple(chords)),
        ControlSection(DPAD_TITLE, FIXED_DPAD_ENTRIES, fixed=True),
        ControlSection(POPUP_PANEL_TITLE, FIXED_POPUP_ENTRIES, fixed=True),
        ControlSection(SWITCH_PANEL_TITLE, FIXED_SWITCH_ENTRIES, fixed=True, starts_column=True),
        ControlSection(ROUTE_PANEL_TITLE, FIXED_ROUTE_ENTRIES, fixed=True),
        ControlSection(ADMIN_PANEL_TITLE, tuple(admin_chords), note=ADMIN_PANEL_NOTE),
        ControlSection(CATALOG_PANEL_TITLE, FIXED_CATALOG_ENTRIES, fixed=True),
    )
    return tuple(section for section in sections if section.entries)


def binding_context_sections(profile: ControlProfile) -> tuple[ControlSection, ...]:
    """Describe the exact UI selectors and operating dispatch tables in force."""
    titles = {
        "popup": "Popups",
        "state_slider": "State sliders",
        "help": "Controls guide",
        "chooser": "Info choices",
        "catalog": "Rosters",
        "switch_catalog": "Switch roster",
        "route_catalog": "Route roster",
        "accessory_catalog": "Accessory roster",
        "relay_catalog": "BPC2/ASC2 roster",
        "lcs": "LCS configurator",
        "route_picker": "Route picker",
        "route_builder": "Route Builder",
        "accessory": "Accessory navigation",
        "admin": "Manage PyTrain",
        "list": "Scrolling lists",
        "switch": "Switch controls",
        "route": "Route controls",
        "acc": "Accessory defaults",
        "acc_generic": "TMCC accessories",
        "acc_bpc2": "BPC2/ASC2 power",
        "acc_asc2": "ASC2 momentary output",
        "acc_sensor_track": "Sensor Track",
    }
    descriptions = {
        "previous": "Move up",
        "next": "Move down",
        "select": "Select highlighted entry",
        "cancel": "Cancel; keep the previous selection",
        "back": "Back",
        "jump_modifier": "Hold with navigation to jump to first / last entry",
        "mark": "Choose / mark",
        "revert": "Undo choice",
        "advance": "Next / Configure",
        "add": "Add highlighted entry",
        "clear": "Clear",
        "close": "Close",
        "save": "Save / Apply (when available; panel assignments take priority)",
        "adjust": "Adjust the draft slider; release to retain the value",
        "modifier": "Maintenance chord modifier",
        "tabs": "Move between tabs",
        "tab_previous": "Previous tab",
        "tab_next": "Next tab",
        "element_previous": "Previous route element",
        "element_next": "Next route element",
        "elements": "Select previous / next element; hold reorder modifier to move it",
        "toggle_out": "Flip selected Out turnout left / right",
        "reorder_modifier": "Hold with the element axis to reorder the selected tile",
        "on": "On (highlighted output)",
        "off": "Off (highlighted output)",
        "hold": "Hold On; release Off (supported ASC2 ports)",
        "edit": "Edit highlighted entry",
        "out": "Out (highlighted turnout)",
        "thru": "Thru (highlighted turnout)",
        "scroll": "Scroll while held",
        "scroll_pad": "Scroll by touch movement",
        "ignore": "No action",
    }
    verbs = {
        "switch_thru": "Thru",
        "switch_out": "Out",
        "route_fire": "Align route",
        "lcs_on": "On",
        "lcs_off": "Off",
        "asc2_momentary": "Hold On; release Off",
        "acc_throttle": "Relative throttle",
        "sensor_track_step": "Move option highlight",
        "sensor_track_select": "Apply highlighted option",
        "sensor_track_revert": "Cancel; restore the previous option",
        "claim": "No action",
    }

    def controls_for(action: str) -> list[str]:
        runtime = {
            "startup_immediate": "startup",
            "startup_delayed": "startup",
            "shutdown_immediate": "shutdown",
            "shutdown_delayed": "shutdown",
        }
        base = runtime.get(action, action)
        suffix = ""
        for axis in ("direction", "throttle"):
            if base.startswith(axis + "_"):
                suffix = " (" + base.removeprefix(axis + "_") + ")"
                base = axis
                break
        if base.startswith("dpad_"):
            return ["D-pad " + base.removeprefix("dpad_").title()]
        labels = [button_label(i) for i, b in profile.buttons.items() if b.action == base]
        labels.extend(axis_label(i) + suffix for i, b in profile.axes.items() if b.action == base)
        labels.extend(touchpad_label(i) for i, b in profile.touchpads.items() if b.action == base)
        return labels

    def selector_labels(context: str, role: str, selector: str) -> list[str]:
        kind, _, value = selector.partition(":")
        if kind == "button":
            index = int(value)
            binding = profile.buttons.get(index)
            if binding is not None and binding.target == "global" and role != "jump_modifier":
                return []
            action = binding.action if binding else "ui_control"
            return [button_label(index)] if profile.ui.action(context, action, index) == role else []
        if kind == "dpad":
            return ["D-pad " + value.title()] if profile.ui.action(context, "dpad_" + value) == role else []
        labels = [
            button_label(i)
            for i, binding in profile.buttons.items()
            if binding.action == value and binding.target != "global" and profile.ui.action(context, value, i) == role
        ]
        if profile.ui.action(context, value) == role:
            labels.extend(
                axis_label(i)
                for i, binding in profile.axes.items()
                if binding.action == value and binding.target != "global"
            )
            labels.extend(touchpad_label(i) for i, binding in profile.touchpads.items() if binding.action == value)
            labels.extend(
                chord_label(chord.buttons)
                for chord in profile.chords
                if chord.action == value and chord.target != "global"
            )
        return labels

    sections = []
    for name in profile.ui.contexts:
        entries = []
        for role, selectors in profile.ui.roles(name).items():
            labels = list(
                dict.fromkeys(label for selector in selectors for label in selector_labels(name, role, selector))
            )
            if labels:
                entries.append(ControlEntry(" / ".join(labels), descriptions[role]))
        sections.append(ControlSection(titles[name], tuple(entries)))
    for name, context in profile.contexts.items():
        entries = []
        seen = set()
        for action, dispatch in context.bindings.items():
            controls = controls_for(action)
            if not controls:
                continue
            caption = " / ".join(controls)
            behavior = "No action" if dispatch is None else verbs.get(dispatch.verb, "")
            if dispatch is not None and dispatch.command is not None:
                commands = (dispatch.command,) if isinstance(dispatch.command, str) else dispatch.command
                behavior = " / ".join(action_label(command.lower()) for command in commands)
            if dispatch is not None and dispatch.data:
                behavior += " up" if dispatch.data < 0 else " down"
            if dispatch is not None and dispatch.repeat:
                behavior += f"; repeat every {profile.repeat_interval:g} seconds"
            if (caption, behavior) in seen:
                continue
            seen.add((caption, behavior))
            entries.append(ControlEntry(caption, behavior or action_label(action)))
        if entries:
            sections.append(ControlSection(titles.get(name, name.replace("_", " ").title()), tuple(entries)))
    return tuple(sections)
