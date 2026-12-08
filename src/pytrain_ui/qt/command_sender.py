"""Background Deck command delivery, with an independent emergency-stop lane."""

from __future__ import annotations

import logging
from queue import Queue
from threading import Condition, Thread

from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReqBase
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum

log = logging.getLogger(__name__)


class QueuedCommandSender:
    """Keep transport waits off Qt, preserving order within ordinary requests."""

    def __init__(self) -> None:
        self._normal = Queue()
        self._urgent = Queue()
        self._lock = Condition()
        self._throttles = {}
        self._inflight_throttles = {}
        self._throttle_generations = {}
        self._throttle_workers = set()
        self._generation = 0
        self._closed = False
        for queue, name in ((self._normal, "commands"), (self._urgent, "emergency stop")):
            Thread(target=self._run, args=(queue,), name=f"PyCab Deck {name}", daemon=True).start()

    def submit(self, request, **kwargs) -> None:
        with self._lock:
            if self._closed:
                return
        if isinstance(request, RampSpeedReqBase) and request.is_ramp and not request.requests:
            self._submit_throttle(request, kwargs)
            return
        with self._lock:
            if self._closed:
                return
            urgent = request.command == TMCC1HaltCommandEnum.HALT
            if urgent:
                self._generation += 1
                self._throttles.clear()
                self._lock.notify_all()
            queue = self._urgent if urgent else self._normal
            queue.put((self._generation, request, kwargs, urgent))

    def _submit_throttle(self, request, kwargs):
        key = (request.scope, request.address)
        with self._lock:
            if self._closed:
                return
            token = (self._generation, self._throttle_generations.get(key, 0))
            self._throttles[key] = (token, request, kwargs)
            if key not in self._throttle_workers:
                self._throttle_workers.add(key)
                Thread(target=self._run_throttle, args=(key,), name=f"PyCab Deck throttle {key}", daemon=True).start()
            self._lock.notify_all()

    def cancel_throttle(self, scope, address):
        """Invalidate queued and in-flight intent without waiting for delivery."""
        key = (scope, address)
        with self._lock:
            self._throttle_generations[key] = self._throttle_generations.get(key, 0) + 1
            self._throttles.pop(key, None)
            self._lock.notify_all()

    def throttle_pending(self, scope, address):
        """Report delivery state without consulting protocol or ramp locks."""
        key = (scope, address)
        with self._lock:
            token = self._inflight_throttles.get(key)
            return key in self._throttles or (token is not None and self._throttle_valid(key, token))

    def _throttle_valid(self, key, token):
        return not self._closed and token == (self._generation, self._throttle_generations.get(key, 0))

    @staticmethod
    def _local_claim_finishing(state):
        claim, ramp = state.ramp_claim, state.ramp
        return (
            claim is not None
            and ramp is not None
            and ramp.claim == claim
            and not ramp.is_active
            and ramp.abort_reason is None
        )

    def _run_throttle(self, key):
        # Each target has its own worker: a blocked startup on one pane must not
        # stop the other pane. Pending intent is one replaceable value, not a FIFO.
        while True:
            with self._lock:
                ready = self._lock.wait_for(lambda: self._closed or key in self._throttles, timeout=2)
                if self._closed or not ready:
                    self._throttle_workers.discard(key)
                    return
                item = self._throttles[key]
                token, request, kwargs = item
            # Read protocol state outside the delivery lock; input submission must
            # never inherit a state-store or ramp lock held by another thread.
            state = request.state
            ramp = state.ramp
            unchanged = (
                getattr(ramp, "requested_speed", None) == request.target_speed
                if ramp is not None and ramp.is_active
                else getattr(state, "speed", None) == request.target_speed
            )
            finishing = self._local_claim_finishing(state)
            with self._lock:
                if not self._throttle_valid(key, token) or self._throttles.get(key) is not item:
                    continue
                if finishing and not unchanged:
                    self._lock.wait(timeout=0.02)
                    continue
                self._throttles.pop(key)
                if unchanged:
                    continue
                self._inflight_throttles[key] = token
            try:
                request.send(**kwargs)
            except ValueError:
                # A local ramp can finish between the readiness check and send.
                # Retry only that transition; foreign owners retain the core guard.
                finishing = self._local_claim_finishing(request.state)
                with self._lock:
                    if self._throttle_valid(key, token) and key not in self._throttles and finishing:
                        self._throttles[key] = (token, request, kwargs)
            except Exception:
                log.exception("Error delivering Deck throttle intent")
            finally:
                with self._lock:
                    self._inflight_throttles.pop(key, None)
                    canceled = not self._throttle_valid(key, token)
                    halted = token[0] != self._generation
                if canceled:
                    # Startup may have been blocked when Reset/HALT/exit canceled it.
                    # Retire its late local ramp from this worker, never from Qt.
                    ramp = request.state.ramp
                    if ramp is not None and ramp.claim == request.state.ramp_claim:
                        try:
                            ramp.abort(reason="Deck throttle intent canceled", hard_stop=halted)
                        except Exception:
                            log.exception("Error retiring canceled Deck throttle")

    def _run(self, queue) -> None:
        while True:
            item = queue.get()
            try:
                if item is None:
                    return
                generation, request, kwargs, urgent = item
                with self._lock:
                    if self._closed or (not urgent and generation != self._generation):
                        continue
                try:
                    request.send(**kwargs)
                except Exception:
                    log.exception("Error sending queued Deck command")
            finally:
                queue.task_done()

    def close(self) -> None:
        # A socket acknowledgment may be outstanding. Daemon workers must never
        # hold application shutdown; discard pending work rather than joining.
        with self._lock:
            if not self._closed:
                self._closed = True
                self._throttles.clear()
                self._lock.notify_all()
                self._normal.put(None)
                self._urgent.put(None)
