# Qt GUI thread audit

Audited November 30, 2026, on `qt-ui-rearchitecture`.

## Scope and rule

This audit follows Qt controller actions through command adapters and into the core dispatch code. Constructing commands and placing them on an outbound queue is acceptable on the GUI thread. Synchronous network I/O, response waits, lengthy cleanup, and deliberate blocking waits need separate treatment. Local validation and short lock-protected bookkeeping are distinguished from confirmed blocking operations below.

## Findings

| Path | Caller-thread behavior | Status |
| --- | --- | --- |
| Info Clear hold → `StateInfoController.clear` | Previously called `ComponentState.clear` directly, including engine/train ramp cancellation, state deletion, and database cleanup dispatch. | Fixed: capture the original state and run cleanup in a daemon worker; deliver results through a queued Qt signal. |
| Ordinary command sends → `CommBufferProxy.enqueue_command` | In client mode, immediate sends connect a socket, send bytes, and wait for a response on the caller thread. Connect timeout is five seconds; the response read has no timeout. Retry handling can also sleep and repeat up to 90 times. | Confirmed blocking path, unchanged by this audit. The method name does not describe a queue-only implementation. |
| Ordinary command sends → `CommBufferSingleton.enqueue_command` | Server mode places commands on the communication queue; PDI forwarding goes through `Base3Buffer.send`, which places bytes on its send queue. | Consistent with the queueing rule, subject to normal lock acquisition and queue backpressure. |
| Emergency speed preset → `set_speed_preset` → `cancel_ramps(hard_stop=True)` | For an active local ramp, cancellation can wait up to 500 ms for the ramp send gate, then send stop/effort commands synchronously. | Confirmed explicit wait outside ordinary enqueueing, unchanged. Preserve emergency-stop ordering in any follow-up. |
| Switch/Route Clear → `OpsController.clearRecord` | Previously called `state.clear` directly, taking state/store locks and running deletion hooks before database cleanup dispatch. | Fixed: cleanup runs in a worker; roster refreshes pause until completion, and editors close only after successful completion. |
| Info identity/type edits, accessory save/create, and address programming | Build requests and dispatch them from the GUI thread. `process_sync_reqs` and `do_async=False` do not themselves wait for a Base acknowledgment; readback is handled separately. | Acceptable preparation/dispatch when the transport queues. Client transport caveat above applies. |
| Switch identity save and Route Builder save | Validate drafts and construct requests locally; dispatch writes with `do_async=True`. Route validation traverses local component relationships. | Local validation/state-lock work remains on the GUI thread. No explicit response wait was found here. |
| Normal throttle ramp startup/retarget | Maintains the ramp registry and starts or retargets a worker. Ramp ownership acquisition runs in the worker. Ordinary peer release schedules work. | No network acknowledgment wait in startup; short local locks remain. |
| LCS configuration and accessory operation | Construct/send requests and schedule delayed sends/readback timers. | No controller-side sleep or response wait found; client transport caveat applies. |

Positive-duration `PdiReq.send` also contains a scheduling loop with a short sleep. The audited Qt accessory pulse paths encode duration in the request payload rather than using that loop; this is a core API caveat, not a confirmed current Qt call path.

## Existing background work

Admin runtime actions, Wi-Fi queries, artwork loading, scope state-change reception, switch provisioning, and speed-limit database writes already use workers. The legacy Engine GUI also offloads engine/train record clearing.

## Clear fix behavior and regression coverage

- A repeated hold cannot launch another cleanup while one is pending.
- Cleanup retains the original scope, address, and state object across navigation.
- Periodic refresh preserves the busy view rather than rereading a state lock held by cleanup.
- Completion and errors return to the GUI thread. Failed cleanup permits another attempt.
- Deletion broadcasts and worker completion produce one clear notification; address reuse does not clear a replacement record.
- App shutdown suppresses late results and does not wait for the worker.
- Real Qt tests hold the actual Clear button for three seconds for Engine, Train, Switch, and Route. They block cleanup while holding the state lock and verify that GUI timers continue to fire and completion is delivered on the GUI thread. Switch/Route tests also verify that successful cleanup closes the editor and failed cleanup keeps it open for another attempt.

## Recommended follow-up

1. Give the client transport an ordered outbound worker queue. Preserve command order, delayed scheduling, press/release ordering, error reporting, and best-effort shutdown. A separate thread for every button press would not provide those guarantees.
2. Revisit emergency-stop ramp cancellation so the GUI does not wait on the send gate, while preserving stop priority and preventing a late ramp command from winning.
3. Keep draft validation synchronous unless profiling shows that local route validation needs a worker.

The transport and ramp implementations were audited but not changed as part of these Clear fixes.
