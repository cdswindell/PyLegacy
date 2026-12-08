# Reset latency investigation, December 8, 2026

The lag came from work on the Qt GUI thread after Reset activation. Rebuilding
Reset alone did not remove the underlying feedback and transport costs.

## Measured sources

`CabController._on_state()` unconditionally emitted `stateChanged` for every
snapshot. That signal also notified action models, equipment properties, and
artwork. Multiple Reset dependency packets produced repeated QML reevaluation
and button delegate replacement, even when snapshots were unchanged. A local
trace measured four callbacks at approximately 20–36 ms apiece; three snapshots
after the initial direction change had no differences at all.

Single-pane Pi/Mac startup also called `CommandReq.send()` on the GUI thread.
`CommBufferProxy.enqueue_command()` waits in `socket.recv(32)` for each TCP
acknowledgment. Reset's dependency expansion exposed that cost more strongly
than Bell's single command. Deck already used background cab delivery but still
incurred the QML feedback costs.

## Changes

- Reset is a direct FunctionButton with the same action processing as Bell:
  `triggerAction("reset")` immediately and `triggerAction("reset_only")` on shared
  100 ms repeat ticks. The repeat indicator remains. Dedicated Qt/controller-port
  Reset methods were removed.
- Ordinary Qt cab commands use the background sender in every display mode.
  Pi/Mac preserve FIFO ramps; Deck retains its existing throttle workers and coalescing. No Reset or
  All Stop priority, event filter, or special delivery worker was introduced.
- Pending feedback presents the latest snapshot on the next event-loop turn.
  Identical presentation inputs do not emit another state notification.
- Configuration notifications own action models, equipment traits, identity,
  and artwork. Ordinary speed/direction feedback leaves those delegates intact.
  Lightweight inputs include live gauges and capabilities outside EngineViewState;
  retiring a throttle preview still emits its dedicated notification.

## Local measurements

These are medians of three Reset samples with eight roster entries, native Qt
6.12 software/offscreen rendering on the Mac, a real local TCP command server,
and feedback applied to the component store. Command sends and dependency
expansion were real; no commands reached railroad hardware. A release event was
posted from another thread 50 ms after press. Release delay measures event
processing after posting, while GUI gap measures the longest heartbeat gap.
The 25 ms case delays each TCP acknowledgment by that amount.

| Mode / acknowledgment delay | Press call before → after | Release delay before → after | GUI gap before → after |
| --- | ---: | ---: | ---: |
| Single pane / 0 ms | 110.8 → 1.3 ms | 58.8 → 0.7 ms | 110.5 → 17.5 ms |
| Single pane / 25 ms | 257.7 → 1.3 ms | 161.4 → 0.7 ms | 257.3 → 16.7 ms |
| Deck / 25 ms | 0.7 → 1.5 ms | 0.7 → 1.3 ms | 80.2 → 18.6 ms |

A 250-entry roster probe also processed Deck releases in approximately
0.3–1.6 ms, with ordinary feedback callbacks mostly around 1–2 ms or less.
These measurements establish the local blocking sources and improvement;
they do not establish physical Pi/Deck timings or resolve the separate
historical Deck throttle report.

## Durable regression coverage

`test_qt_deck.py` runs actual TCP feedback in single-pane and Deck modes. The
server holds Reset's first acknowledgment until the test has released the touch,
verified the unpressed state and changed image, and queued Bell. It then verifies
ordinary FIFO delivery, final Reset state, one speed notification, no configuration
notification, and retention of the Bell delegate. Existing tests retain 100 ms
RESET_ONLY cadence, initial dependency expansion, repeat decoration, controller
rearming, shared gestures, and All Stop access through popups.

`test_qt_cab_selection.py` covers duplicate/burst feedback, capability changes,
live gauges, stale target generations, main-thread application, and preview
retirement. `test_qt_command_sender.py` verifies single-pane FIFO ramp delivery.
Physical acceptance still requires a pull/restart and Reset/Bell/Smoke testing
on the Pi and Steam Deck, both before throttle use and during state feedback.


Final validation passed: 11,228 unit tests, 69 native Qt scenarios, whole-repository
Ruff lint/format checks, and warning/weak-warning PyCharm inspections for all six
modified test files. The suites retain two preexisting fixture-order warnings.
