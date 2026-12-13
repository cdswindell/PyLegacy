"""Thread-safe polling and subscriptions for the active PyCab operating target."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging
from threading import Condition

from .db.component_state import ComponentState
from .db.component_state_store import ComponentStateStore
from .protocol.constants import CommandScope

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CabSelection:
    """Immutable scope/address pair; revision advances only when the target changes."""

    scope: CommandScope | None = None
    tmcc_id: int | None = None
    revision: int = 0

    @property
    def state(self) -> ComponentState | None:
        """Return this target's live state without creating a provisional record.

        The scope/address snapshot is immutable; the referenced state remains
        live. Missing and deleted records return None, including records loaded
        or removed after this snapshot was published.
        """
        if self.scope is None or self.tmcc_id is None:
            return None
        state = ComponentStateStore.get_state(self.scope, self.tmcc_id, create=False)
        return state if state is not None and not state.is_deleted else None


class CabSelectionMonitor:
    """Observe committed selections without constructing a GUI or a PyTrain runtime.

    Callbacks run on the publishing GUI thread, outside the monitor lock. They
    must return promptly. Subscribe more than once to register independent
    callbacks, including independent registrations of the same callable.
    """

    def __init__(self) -> None:
        self._condition = Condition()
        self._selection = CabSelection()
        self._subscribers: dict[object, Callable[[CabSelection], None]] = {}
        self._closed = False

    @property
    def current(self) -> CabSelection:
        """Return the atomic polling snapshot; no GUI interaction or waiting."""
        return self.selection

    @property
    def selection(self) -> CabSelection:
        with self._condition:
            return self._selection

    @property
    def scope(self) -> CommandScope | None:
        return self.selection.scope

    @property
    def tmcc_id(self) -> int | None:
        return self.selection.tmcc_id

    @property
    def active_state(self) -> ComponentState | None:
        """Return the selected record without creating a provisional state."""
        return self._state_for(self.selection)

    @staticmethod
    def _state_for(target: CabSelection) -> ComponentState | None:
        return target.state

    @property
    def active_engine_state(self) -> ComponentState | None:
        """Return the selected engine, car, or train, matching EngineGui semantics."""
        target = self.selection
        if target.scope in {CommandScope.ENGINE, CommandScope.TRAIN}:
            return self._state_for(target)
        return None

    def subscribe(self, callback: Callable[[CabSelection], None]) -> Callable[[], None]:
        """Observe future target changes; return an idempotent unsubscribe function."""
        if not callable(callback):
            raise TypeError("A selection subscriber must be callable")
        token = object()
        with self._condition:
            if self._closed:
                raise RuntimeError("The cab has closed")
            self._subscribers[token] = callback

        def unsubscribe() -> None:
            with self._condition:
                self._subscribers.pop(token, None)

        return unsubscribe

    def wait_for_selection_change(self, revision: int, timeout: float | None = None) -> CabSelection | None:
        """Wait for a newer snapshot; return None on timeout or after shutdown.

        A revision avoids lost wakeups if selection changes before the wait starts.
        Multiple waiters are notified together; rapid changes may be coalesced.
        """
        with self._condition:
            self._condition.wait_for(lambda: self._selection.revision > revision or self._closed, timeout)
            return self._selection if not self._closed and self._selection.revision > revision else None

    def report_selection(self, scope: CommandScope | str | None, tmcc_id: int | None) -> None:
        """Publish a committed target on its GUI owner thread, without reading widgets."""
        if isinstance(scope, str):
            scope = CommandScope[scope] if scope else None
        if scope is not None and not isinstance(scope, CommandScope):
            raise ValueError(f"Invalid command scope: {scope!r}")
        if tmcc_id is not None and (type(tmcc_id) is not int or tmcc_id < 0 or tmcc_id > 9999):
            raise ValueError(f"Invalid TMCC ID: {tmcc_id!r}")
        selected_scope = scope
        selected_id = tmcc_id or None
        if selected_scope is None:
            selected_id = None
        with self._condition:
            if self._closed or (selected_scope, selected_id) == (self._selection.scope, self._selection.tmcc_id):
                return
            target = self._selection = CabSelection(selected_scope, selected_id, self._selection.revision + 1)
            callbacks = tuple(self._subscribers.values())
            self._condition.notify_all()
        for callback in callbacks:
            try:
                callback(target)
            except Exception:
                log.exception("Cab selection subscriber failed")

    def begin_session(self) -> None:
        """Allow subscriptions for a new GUI session after the previous one closed."""
        with self._condition:
            self._closed = False

    def close(self) -> None:
        """Release callbacks and wake waiters; polling then reports no active target."""
        with self._condition:
            self._closed = True
            self._selection = CabSelection(revision=self._selection.revision)
            self._subscribers.clear()
            self._condition.notify_all()


cab_selection = CabSelectionMonitor()
