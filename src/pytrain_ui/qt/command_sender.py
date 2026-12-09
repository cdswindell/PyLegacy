"""Background Qt command delivery and optional coalescing of Deck throttle intent."""

from __future__ import annotations

import logging
from queue import Queue
from threading import Condition, Lock, Thread

from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReqBase
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum, TMCC2HaltCommandEnum

from .cab_commands import CabThrottleIntent, CommandCanceled, send_if_current

log = logging.getLogger(__name__)


class CommandDeliveryGroup:
    """One cancellation generation for all delivery workers in an application."""

    def __init__(self, on_halt=None):
        self._lock = Lock()
        self._generation = 0
        self.on_halt = on_halt

    @property
    def generation(self):
        with self._lock:
            return self._generation

    def invalidate(self):
        with self._lock:
            self._generation += 1
            return self._generation

    def notify_halt(self):
        if self.on_halt is not None:
            try:
                self.on_halt()
            except Exception:
                log.exception("Unable to cancel held inputs after halt")


class QueuedCommandSender:
    """Keep transport waits off Qt, preserving order within ordinary requests."""

    def __init__(self, *, coalesce_throttles: bool = True, delivery_group=None) -> None:
        self.delivery_group = delivery_group if delivery_group is not None else CommandDeliveryGroup()
        self._coalesce_throttles = coalesce_throttles
        self._normal = Queue()
        self._emergency = Queue()
        self._emergency_started = False
        self._cleanup_pending = {}
        self._cleanup_running = False
        self._lock = Condition()
        self._throttles = {}
        self._inflight_throttles = {}
        self._throttle_generations = {}
        self._throttle_workers = set()
        self._closed = False
        Thread(target=self._run, name="PyCab commands", daemon=True).start()

    def submit(self, request, *, on_complete=None, **kwargs) -> None:
        with self._lock:
            if self._closed:
                return
        if (
            self._coalesce_throttles
            and on_complete is None
            and (
                isinstance(request, CabThrottleIntent)
                or (isinstance(request, RampSpeedReqBase) and request.is_ramp and not request.requests)
            )
        ):
            self._submit_throttle(request, kwargs)
            return
        with self._lock:
            if self._closed:
                return
            if getattr(request, "command", None) in (
                TMCC1HaltCommandEnum.HALT,
                TMCC2HaltCommandEnum.HALT,
                TMCC2EngineCommandEnum.SYSTEM_HALT,
            ):
                generation = self.delivery_group.invalidate()
                self._emergency.put((generation, request, kwargs, on_complete))
                if not self._emergency_started:
                    self._emergency_started = True
                    Thread(
                        target=self._run,
                        args=(self._emergency, True),
                        name="PyCab emergency halt",
                        daemon=True,
                    ).start()
            else:
                self._normal.put((self.delivery_group.generation, request, kwargs, on_complete))
                return
        # No sender lock is held while Qt cancels active controls and submits releases.
        self.delivery_group.notify_halt()

    def _submit_throttle(self, request, kwargs):
        key = (request.scope, request.address)
        with self._lock:
            if self._closed:
                return
            token = (self._throttle_generations.get(key, 0), self.delivery_group.generation)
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
            pending = self._throttles.get(key)
            return bool(pending and self._throttle_valid(key, pending[0])) or (
                token is not None and self._throttle_valid(key, token)
            )

    def _throttle_valid(self, key, token):
        return not self._closed and token == (self._throttle_generations.get(key, 0), self.delivery_group.generation)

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
                if not self._throttle_valid(key, token):
                    self._throttles.pop(key, None)
                    continue
            # Read protocol state outside the delivery lock; input submission must
            # never inherit a state-store or ramp lock held by another thread.
            try:
                state = request.state
                ramp = state.ramp
                unchanged = (
                    getattr(ramp, "requested_speed", None) == request.target_speed
                    if ramp is not None and ramp.is_active
                    else getattr(state, "speed", None) == request.target_speed
                )
                finishing = self._local_claim_finishing(state)
            except Exception:
                log.exception("Unable to prepare Deck throttle intent")
                with self._lock:
                    if self._throttles.get(key) is item:
                        self._throttles.pop(key, None)
                continue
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
                send_if_current(request, lambda: self._throttle_valid(key, token), **kwargs)
            except CommandCanceled:
                pass
            except ValueError:
                # A local ramp can finish between the readiness check and send.
                # Retry only that transition; foreign owners retain the core guard.
                try:
                    finishing = self._local_claim_finishing(request.state)
                except Exception:
                    finishing = False
                with self._lock:
                    if self._throttle_valid(key, token) and key not in self._throttles and finishing:
                        self._throttles[key] = (token, request, kwargs)
            except Exception:
                log.exception("Error delivering Deck throttle intent")
            finally:
                with self._lock:
                    self._inflight_throttles.pop(key, None)

    def _run(self, requests=None, emergency=False) -> None:
        requests = self._normal if requests is None else requests
        while True:
            item = requests.get()
            try:
                if item is None:
                    return
                generation, request, kwargs, on_complete = item
                with self._lock:
                    # Accepted halt requests remain best effort during shutdown.
                    if self._closed and not emergency:
                        continue
                error = None
                try:
                    if emergency:
                        request.send(**kwargs)
                    else:
                        send_if_current(
                            request, lambda: not self._closed and generation == self.delivery_group.generation, **kwargs
                        )
                except CommandCanceled as exc:
                    error = exc
                except Exception as exc:
                    error = exc
                    log.exception("Error sending queued cab command")
                if on_complete is not None:
                    try:
                        on_complete(error)
                    except Exception:
                        log.exception("Unable to report command delivery completion")
            finally:
                requests.task_done()

    def _run_cleanup(self) -> None:
        attempted = set()
        while True:
            with self._lock:
                batch = [(key, request) for key, request in self._cleanup_pending.items() if key not in attempted]
                if not batch:
                    self._cleanup_running = False
                    return
            for key, request in batch:
                attempted.add(key)
                try:
                    request.send()
                except Exception:
                    # Keep failed ownership for a later explicit close/retry.
                    log.exception("Unable to deliver cleanup request")
                else:
                    with self._lock:
                        self._cleanup_pending.pop(key, None)

    def close(self, *, cleanup=()) -> None:
        # A socket acknowledgment may be outstanding. Daemon workers must never
        # hold application shutdown; discard pending work rather than joining.
        with self._lock:
            if not self._closed:
                self._closed = True
                self._throttles.clear()
                self._lock.notify_all()
                self._normal.put(None)
                if self._emergency_started:
                    self._emergency.put(None)
            for request in cleanup:
                self._cleanup_pending[id(request)] = request
            if self._cleanup_pending and not self._cleanup_running:
                self._cleanup_running = True
                Thread(target=self._run_cleanup, name="PyCab output cleanup", daemon=True).start()
