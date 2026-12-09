# Catalog capture and native fixture consolidation

Reviewed and measured December 9, 2026, on `qt-ui-rearchitecture`.

## Shared engine catalog capture

The application now owns one `EngineCatalogController`, one engine/train state
subscription, and one catalog cleanup. It creates the catalog after the first
cab establishes its initial state. The existing snapshot worker still performs
live reads away from the GUI thread.

The shared controller contains presentation data. Each workspace keeps its own
scope, search text, sort, type filter, roster position, selection, cab, and draft.
Other domain controllers and their worker ownership remain unchanged.

`test_qt_shared_catalog.py` was added and passed before the ownership change.
The same native scenario then passed with stricter sharing assertions:

| Two-pane measurement | Before | After |
| --- | ---: | ---: |
| Initial engine catalog captures | 2 | 1 |
| Captures for the tested shared invalidation | 2 | 1 |
| Catalog instances | 2 | 1 |
| Cleanup calls, each owner closed once | 2 | 1 |

The fixture has eight engines and one train. It checks different Engine/Train
scopes, searches, sorts, type filters, selections, navigation, and retained state
during an external rename. Measured capture time was below one millisecond in
both versions. These counts demonstrate removed duplicate work; they do not
establish a physical Deck or Pi frame-rate improvement.

## Explicit native test fixtures

`tests/ui/native_deck_support.py` exposes setup, event waiting, visual lookup,
isolated subprocess execution, and teardown APIs. Qt imports are lazy so tests
can collect without the optional Qt extra.

New scenarios use `run_deck_checks(checks)`. The existing Deck, Route Builder,
custom-binding, and blocked-snapshot scenarios now use named `DECK_SETUP` and
`DECK_RUN` sections instead of finding marker strings in another test program.
During the harness migration, factory, check, and assertion bodies were compared
structurally: all 16 affected native program constants matched their previous
bodies. The coordinated R1 follow-up then updated the old post-Halt Bell/Smoke
expectation to the operator-authorized whole-queue cancellation policy, verified
a new deliberate Bell afterward, and completed the D4 refresh fixture. Existing
GUI-release and blocked-delivery assertions remain. Subprocess isolation,
timeouts, captured failure diagnostics, hardware stubs, and provider teardown
assertions are retained.

A single-run native timing comparison found no material runtime improvement:

| Scenario | Before | After |
| --- | ---: | ---: |
| Workspaces | 21.18 s | 21.07 s |
| Panel navigation | 6.29 s | 6.29 s |
| Default Route Builder | 5.49 s | 5.50 s |
| Pytest total | 33.32 s | 33.16 s |

The fixture change removes source-layout coupling. These measurements do not
support attributing native test duration to source slicing or claiming a speedup.

## QML lifetime verification

The shared catalog exposed a native exit-order hazard in the long Switch filter
scenario: all filter assertions completed before a font-database abort during
object teardown. The application now disposes QML after input shutdown and before
controller/application destruction. Catalog ownership remains shared and cleanup
remains best effort. Switch filter checks reject QML teardown errors; process-exit
checks enforce disposal order and continuation after injected disposal failures.
