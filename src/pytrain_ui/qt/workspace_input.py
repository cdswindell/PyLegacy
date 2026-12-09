"""Public workspace input boundary shared by handheld routing adapters."""

from __future__ import annotations

from contextlib import contextmanager
import logging

from PySide6.QtCore import QObject
from PySide6.QtQml import QJSValue

log = logging.getLogger(__name__)


class WorkspaceInput:
    """Call the QML input API without inspecting its visual or component context.

    One operation owns a detached presentation snapshot. Nested routing helpers
    reuse it; a workspace action invalidates it before subsequent decisions.
    Each adapter owns its cache, so panes never share navigation state.
    """

    def __init__(self) -> None:
        self.workspace: QObject | None = None
        self._bridge = None
        self._depth = 0
        self._state = None

    def attach(self, workspace: QObject | None) -> None:
        bridge = workspace.property("inputBridge") if workspace is not None else None
        if workspace is not None and (bridge is None or bridge.property("apiVersion") != 1):
            raise ValueError("The workspace does not expose input API version 1.")
        self.workspace = workspace
        self._bridge = bridge
        self._state = None

    @contextmanager
    def operation(self):
        if self._depth == 0:
            self._state = None
        self._depth += 1
        try:
            yield
        finally:
            self._depth -= 1
            if self._depth == 0:
                self._state = None

    @staticmethod
    def _value(value):
        return value.toVariant() if isinstance(value, QJSValue) else value

    @property
    def state(self) -> dict:
        if self._state is None:
            value = self._invoke("snapshot")
            state = value if isinstance(value, dict) else {"blocked": True}
            if self._depth == 0:
                return state
            self._state = state
        return self._state

    def _invoke(self, method, *arguments):
        if self._bridge is None:
            return None
        try:
            return self._value(getattr(self._bridge, method)(*arguments))
        except (AttributeError, RuntimeError, TypeError) as exc:
            log.warning("Workspace input action %s failed: %s", method, exc)
            return None

    def call(self, method, *arguments):
        try:
            return self._invoke(method, *arguments)
        finally:
            self._state = None

    def inspect(self, source):
        """Retain the native test/debug hook; routing uses named API calls only."""
        if self.workspace is None:
            return None
        try:
            return self._value(self.workspace.inspectInput(source))
        finally:
            self._state = None
