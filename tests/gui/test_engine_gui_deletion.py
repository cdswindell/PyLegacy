"""GUI engine and train deletion hands cleanup to an executor without waiting."""

from functools import partial
from queue import Queue
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

import pytest

from pytrain.db.engine_state import EngineState
from pytrain.gui.controller.engine_gui import EngineGui
from pytrain.protocol.constants import CommandScope


def deletion_host(stopped=False):
    jobs = []
    messages = Queue()
    host = SimpleNamespace(
        _executor=SimpleNamespace(submit=lambda work, state: jobs.append((work, state))),
        _message_queue=messages,
        _shutdown_flag=SimpleNamespace(is_set=lambda: stopped),
        _rebuild_state_caches=Mock(),
    )
    # This widget-free host intentionally supplies only the worker's dependencies.
    # noinspection PyProtectedMember,PyInvalidCast
    host._clear_record_worker = partial(EngineGui._clear_record_worker, cast(EngineGui, host))
    # The partial host exercises EngineGui methods without constructing Tk widgets.
    # noinspection PyInvalidCast
    return cast(EngineGui, host), jobs, messages


def component(scope):
    state = Mock(spec=EngineState)
    state.scope = scope
    state.is_deletable = True
    state.clear.return_value = True
    return state


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
def test_gui_defers_deletion_until_worker_runs_then_queues_cache_rebuild(scope):
    host, jobs, messages = deletion_host()
    state = component(scope)

    EngineGui.clear_record(host, state)

    state.clear.assert_not_called()
    assert messages.empty()
    assert len(jobs) == 1
    work, target = jobs.pop()
    assert target is state
    work(target)

    state.clear.assert_called_once_with(notify=False, clear_db=True)
    # Check the queued UI callback without calling widgets from the worker.
    # noinspection PyProtectedMember
    assert messages.get_nowait() == (host._rebuild_state_caches, [state])
    assert messages.empty()


@pytest.mark.parametrize("outcome", [False, ValueError("Invalid train record"), OSError("Base 3 offline")])
def test_failed_worker_deletion_does_not_queue_cache_rebuild(outcome, caplog):
    host, jobs, messages = deletion_host()
    state = component(CommandScope.TRAIN)
    if isinstance(outcome, Exception):
        state.clear.side_effect = outcome
    else:
        state.clear.return_value = outcome

    EngineGui.clear_record(host, state)
    work, target = jobs.pop()
    work(target)

    state.clear.assert_called_once_with(notify=False, clear_db=True)
    assert messages.empty()
    if isinstance(outcome, Exception):
        assert "Unable to delete component" in caplog.text
        assert str(outcome) in caplog.text


def test_shutdown_prevents_submitting_deletion():
    host, jobs, messages = deletion_host(stopped=True)
    state = component(CommandScope.ENGINE)

    EngineGui.clear_record(host, state)

    state.clear.assert_not_called()
    assert jobs == []
    assert messages.empty()


def test_unexpected_worker_error_propagates_without_queueing_cache_rebuild():
    host, jobs, messages = deletion_host()
    state = component(CommandScope.TRAIN)
    state.clear.side_effect = TypeError("Unexpected deletion bug")
    EngineGui.clear_record(host, state)
    work, target = jobs.pop()

    with pytest.raises(TypeError, match="Unexpected deletion bug"):
        work(target)

    assert messages.empty()
