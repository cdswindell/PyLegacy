# Ramp feedback responsiveness review, December 8, 2026

The user confirmed that e6c941ab8 fixed Reset responsiveness on Pi, Mac, and
Steam Deck. Apparent simultaneous joystick control of engines 10 and 737 was
traced to two app instances: the other instance had 737 selected in both panes.
The log showed separate ramp-owner identifiers for the two instances. No
command-targeting change was required.

The user then requested a separate check of GUI work caused by intermediate
speed updates. Throttle motion currently looks good on the Deck; this review
checks whether feedback still causes substantial GUI stalls.

## Method

Five isolated native Qt runs of approximately nine seconds each used the actual Deck window, a real
CommandDispatcher with production scope subscribers, state watchers, the Qt
state-change bridge, catalog/selection controllers, a real SpeedRamp, normal
CommandReq sends, and an isolated local TCP server. Production settings saves
were enabled with a temporary INI location. No railroad hardware was contacted.
Only Base database writes/refreshes were replaced, since there is no local Base.

A 20 ms production joystick poll processed a three-second positive hold,
neutral, a three-second reversal, and neutral. Physical input was scripted at
the provider boundary to isolate GUI feedback costs. A 5 ms timer measured GUI
availability; frameSwapped measured repaint intervals while a 16 ms timer
requested frames. Python function entry/return instrumentation recorded handler
durations. The software/offscreen Qt renderer ran on the Mac, so these are
local measurements, not physical Pi/Deck timings.

Each normal pair used the same motion and normal ramp cadence. Feedback-off
controls withheld intermediate command echoes while retaining local ramp and
claim notifications. Feedback-on runs delivered actual parsed TCP commands
through the dispatcher and component store. Thus the comparison includes work
in the roster/active-target panels, not only CabController._on_state().

The heavier case ran both independent ramps with 250 engines, ten-times-faster
ramp pacing, triple dispatcher echoes, and a 25 ms delay per TCP acknowledgment.
The final timing runs used a continuously running Qt event loop, without
QTest polling. Some runs overlapped native test activity, adding CPU contention.

## Results

| Roster / feedback | Speed packets | Cab state notifications | Action configuration notifications | GUI gap, 95th / maximum | Repaint gap, 95th / maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8 / off | 37 | 6 | 0 | 5.8 / 15.3 ms | 18.1 / 26.5 ms |
| 8 / on | 46 | 55 | 0 | 6.2 / 15.6 ms | 16.6 / 32.0 ms |
| 250 / off | 37 | 6 | 0 | 5.9 / 18.6 ms | 17.4 / 32.6 ms |
| 250 / on | 45 | 55 | 0 | 9.8 / 37.5 ms | 22.4 / 45.4 ms |
| 250 / two ramps, triple echoes, delayed acknowledgments | 120 | 101 on the observed cab | 0 | 16.6 / 36.4 ms | 24.3 / 51.5 ms |

No run had a GUI heartbeat gap over 50 ms. The controller used its production
20 ms poll interval. During holds, the 95th-percentile interval between one-unit
throttle display changes was 43–48 ms in normal runs and 54 ms under the heavier
load; it did not develop a long motion pause. Displayed positions remained
monotonic in each direction throughout the holds.

With 250 engines and normal feedback, the largest measured joystick poll was
6.7 ms, cab feedback handler 6.7 ms, and catalog refresh 15.4 ms. The catalog
performed 236 refreshes, totaling about 467 ms in that run. Triple-echo stress
increased that to 1,574 refreshes and about 2,087 ms. Those refreshes still
consume GUI time, even though unchanged row models are not republished. The
largest observed cab handler in the heavier run was 9.2 ms.

## Finding

Intermediate feedback still performs GUI work, but these runs did not reproduce
the earlier long freezes or the historical pauses near speeds 19 and 50. The
Reset fix also protects ramps: updates are coalesced, unchanged presentation is
suppressed, and speed changes do not rebuild action-button configuration. The
zero configuration notifications confirm that path during these runs.

There is no measurement here establishing that the physical Pi or Deck cannot
stall. If a pause returns on one instance of the physical app, capture a trace
there and compare joystick poll gaps with command/claim timing before changing
ramp behavior. This review made no throttle, routing, or command-flow changes.
