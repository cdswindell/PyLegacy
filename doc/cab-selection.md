# Observe the legacy Tk cab selection

`EngineGui` and standalone Tk `pycab` support polling and independent subscriptions without a Qt dependency. A selection is an immutable `CabSelection` with `scope`, `tmcc_id`, and `revision`. Its `state` property looks up the actual current `ComponentState` subclass using `create=False`; missing or deleted records return `None`. A saved snapshot continues to identify its original target, while that target's state remains live.

For standalone Tk PyCab, use its process-wide observer in a buttons file:

```python
from pytrain import cab_selection, CommandScope


def selected(target):
    if target.scope is CommandScope.ENGINE:
        print("Selected engine:", target.tmcc_id, target.state)


stop_observing = cab_selection.subscribe(selected)
```

Launch with `pycab -client -buttons buttons.py`. `-buttons_file` is an equivalent alias; either flag without a filename uses `buttons.py`. The existing loader runs after PyTrain synchronization and finishes before the cab is constructed. Imports and helper functions in the file remain available to later callbacks. The file observes the existing cab and runtime; it should not create another GUI or PyTrain instance.

Register callbacks and return from the buttons file. Do not wait at its top level for the GUI's initial selection: the GUI starts after the file finishes. Callbacks run on the Tk owner thread and must return promptly. Ordinary callback failures are logged without stopping other subscribers; `KeyboardInterrupt` and `SystemExit` propagate.

Each `EngineGui` created by a normal PyTrain buttons file owns an independent observer:

```python
from pytrain import EngineGui

cab = EngineGui(tmcc_id=39)
stop_observing = cab.subscribe(lambda target: print(target.scope, target.tmcc_id))
current = cab.current  # cab.selection is the same polling snapshot
```

Subscriptions observe future committed changes. Poll `current` when attaching to a GUI that may already be running. Each registration is independent, even for the same callable; its returned unsubscribe function is idempotent. Creating another embedded `EngineGui` does not overwrite the standalone observer or another instance's selection. Only standalone `PyCabPanelGui` uses `pytrain.cab_selection`.

Initial publication occurs after GUI construction. Subsequent publication follows committed scope/address transitions; changing a scope and ID through `select_component()` produces one notification. Repainting or receiving state feedback for the same target does not advance the revision. Train-linked cars use the same active Engine or Train target as the existing cab, rather than selecting a second target for throttling.

Worker threads may read `cab.current`, `cab.current.state`, or the standalone equivalents without accessing Tk. A worker can call `wait_for_selection_change(revision, timeout)` to wait for a newer snapshot without losing an earlier notification. It returns `None` on timeout or shutdown. Multiple waiters are supported; rapid changes can coalesce to the latest snapshot.

Closing the GUI clears its polling target and subscriptions and wakes waiters. Clearing or deleting an active record follows the cab's normal clear/reselection flow. A failed standalone startup also closes the observer and requests runtime shutdown. For source launchers, ordinary `pytrain` imports inside the buttons file resolve to that launcher's existing core classes and observer, without changing process-wide package modules. The file and its callbacks therefore observe the same runtime and state store.

CLI parser and Tk host regression tests are opt-in with `pytest --tk-gui`; pure broker and buttons-loader tests run in the normal unit suite. The native Tk event-loop scenario additionally requires `PYTRAIN_TK_NATIVE=1`.
