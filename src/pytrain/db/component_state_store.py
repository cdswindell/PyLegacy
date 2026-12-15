#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Generic, List, Set, Tuple, TypeVar

from sortedcontainers import SortedDict

from ..comm.comm_buffer import CommBuffer
from ..comm.command_listener import CommandListener, Message, Subscriber, Topic
from ..db.client_state_listener import ClientStateListener
from ..pdi.asc2_req import Asc2Req
from ..pdi.bpc2_req import Bpc2Req
from ..pdi.constants import PdiCommand
from ..pdi.lcs_req import LcsReq
from ..protocol.command_def import CommandDefEnum
from ..protocol.command_req import CommandReq
from ..protocol.constants import BROADCAST_ADDRESS, CommandScope
from ..protocol.multibyte.multibyte_constants import TMCC2EffectsControl as Effects
from ..protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum as Aux
from ..protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum as Engine1
from ..protocol.tmcc1.tmcc1_constants import TMCC1SwitchCommandEnum as Switch
from ..protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum as Engine2
from .comp_data import CompDataMixin
from .state_changes import state_changes
from .component_state import (
    SCOPE_TO_STATE_MAP,
    ComponentState,
    ComponentStateDict,
    LcsProxyState,
    RequestConfigurationException,
    SystemStateDict,
)

if TYPE_CHECKING:
    from .engine_state import TrainState

log = logging.getLogger(__name__)

T = TypeVar("T", bound=ComponentState)
C = TypeVar("C", bound=CommandDefEnum)
E = TypeVar("E", bound=CommandDefEnum)


class ComponentStateStore:
    _instance: ComponentStateStore | None = None
    _lock = threading.RLock()

    @classmethod
    def build(
        cls,
        topics: List[str | CommandScope] = None,
        listeners: Tuple = None,
        is_base: bool = False,
        is_ser2: bool = False,
    ) -> ComponentStateStore:
        """
        Factory method to create a ComponentStateStore instance
        """
        return ComponentStateStore(topics, listeners, is_base=is_base, is_ser2=is_ser2)

    @classmethod
    def get(cls) -> ComponentStateStore:
        if cls._instance is None:
            raise AttributeError("ComponentStateStore not built")
        return cls._instance

    @classmethod
    def is_built(cls) -> bool:
        return cls._instance is not None

    @classmethod
    def get_state(cls, scope: CommandScope, address: int, create: bool = True) -> T | None:
        if cls._instance is None:
            raise AttributeError("ComponentStateStore not built")
        if create:
            # Known pseudo aliases have no independent database record.
            # Do not reserve their numeric range against genuine 4D trains.
            if scope == CommandScope.TRAIN and cls.is_pseudo_train_id(address):
                return cls._instance.query(scope, address)
            return cls._instance._state[scope][address]
        else:
            return cls._instance.query(scope, address)

    @classmethod
    def set_state(cls, scope: CommandScope, address: int, state: T) -> None:
        if cls._instance is None:
            raise AttributeError("ComponentStateStore not built")
        with cls._lock:
            old_state = cls._instance.query(scope, address)
            if old_state is not None:
                cls._instance._remove_pseudo_train(old_state)
            cls._instance._state[scope][address] = state
            cls._instance._deleted_addresses.discard((scope, address))
            if scope == CommandScope.TRAIN:
                retired = getattr(cls._instance, "_retired_train_records", {}).get(address)
                if retired is not None:
                    retired.discard(state.record_no if getattr(state, "is_d4", False) else None)
            cls._instance._index_pseudo_train(state)
        state_changes.publish(scope, state.address)

    @classmethod
    def delete_state(cls, state: T) -> None:
        if cls._instance is None:
            raise AttributeError("ComponentStateStore not built")
        if state:
            with cls._lock:
                # An old snapshot must never delete a replacement at the same address.
                if cls._instance.query(state.scope, state.address) is state:
                    cls._instance._delete_state(state.scope, state.address)

    @classmethod
    def retire_train_record(cls, state: TrainState) -> None:
        """Fence stale roster replies for an explicitly deleted Base train record.

        Local index removal alone does not retire a record; discovery can restore
        it. Base-confirmed deletion or explicit set_state can reclaim a retired
        identity. Discovery of a different D4 record at the same address remains
        allowed while old replies are still fenced.
        """
        if cls._instance is not None:
            with cls._lock:
                record = state.record_no if state.is_d4 else None
                cls._instance._retired_train_records.setdefault(state.address, set()).add(record)

    @classmethod
    def confirm_train_record_deleted(cls, *, record_no: int | None = None, address: int | None = None) -> None:
        """Release the stale-roster fence once Base 3 confirms record deletion.

        Keep command tombstones until fresh configuration arrives. Pseudo slots
        remain fenced until another owner claims them. A response addressed to a
        pseudo ID cannot confirm deletion of its owning D4 train.
        """
        if cls._instance is None:
            return
        with cls._lock:
            retired = getattr(cls._instance, "_retired_train_records", {})
            if record_no is not None:
                for key, records in list(retired.items()):
                    records.discard(record_no)
                    if not records:
                        del retired[key]
            elif address is not None and 1 <= address <= 99:
                records = retired.get(address)
                if records is not None:
                    records.discard(None)
                    if not records:
                        del retired[address]

    @classmethod
    def retire_pseudo_train_id(cls, pseudo_id: int, owner: TrainState) -> bool:
        """Fence an unoccupied pseudo placeholder without touching a new owner."""
        if cls._instance is None:
            return False
        with cls._lock:
            current_owner = cls._instance._pseudo_train_index.get(pseudo_id)
            if current_owner is not None and current_owner is not owner:
                return False
            if cls._instance.query(CommandScope.TRAIN, pseudo_id) is not None:
                return False
            cls._instance._deleted_addresses.add((CommandScope.TRAIN, pseudo_id))
            cls._instance._retired_train_records.setdefault(pseudo_id, set()).add(None)
            return True

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            if cls._instance:
                cls._instance._state.clear()
                cls._instance._bt_index.clear()
                cls._instance._pseudo_train_index.clear()
                cls._instance._pseudo_train_ids_by_address.clear()
                cls._instance._deleted_addresses.clear()
                cls._instance._retired_train_records.clear()

    @classmethod
    def is_state_synchronized(cls) -> bool:
        from .sync_state import SyncState

        if cls._instance is None:
            return False
        sync_state = cls._instance.get_state(CommandScope.SYNC, 99, False)
        if isinstance(sync_state, SyncState):
            return sync_state.is_synchronized()
        return False

    @classmethod
    def is_state_synchronizing(cls) -> bool:
        from .sync_state import SyncState

        if cls._instance is None:
            return False
        sync_state = cls._instance.get_state(CommandScope.SYNC, 99, False)
        if isinstance(sync_state, SyncState):
            return sync_state.is_synchronizing()
        return False

    @classmethod
    def by_bluetooth_id(cls, bt_id: int) -> T | None:
        sd = cls._instance._bt_index.get(bt_id, None) if cls._instance else None
        return sd[max(sd.keys())] if sd else None

    @classmethod
    def by_pseudo_train_id(cls, pseudo_id: int) -> T | None:
        """Return the D4 train that owns a known seven-bit pseudo ID."""
        with cls._lock:
            return cls._instance._pseudo_train_index.get(pseudo_id) if cls._instance else None

    @classmethod
    def is_pseudo_train_id(cls, address: int) -> bool:
        return 100 <= address <= 127 and cls.by_pseudo_train_id(address) is not None

    @classmethod
    def pseudo_train_id_for_train(cls, address: int) -> int | None:
        """Return the pseudo ID associated with a D4 train without creating state."""
        with cls._lock:
            return cls._instance._pseudo_train_ids_by_address.get(address) if cls._instance else None

    @classmethod
    @contextmanager
    def pseudo_train_snapshot(cls, address: int) -> Iterator[int | None]:
        """Keep an association stable while a companion command is retargeted and serialized.

        Callers must leave this context before queueing or performing network I/O.
        """
        with cls._lock:
            yield cls._instance._pseudo_train_ids_by_address.get(address) if cls._instance else None

    @classmethod
    def pseudo_train_ids(cls) -> set[int]:
        with cls._lock:
            return set(cls._instance._pseudo_train_index) if cls._instance else set()

    @classmethod
    def by_record_no(cls, record_no: int, scope: CommandScope = CommandScope.ENGINE) -> T | None:
        with cls._lock:
            if cls._instance is not None and scope in {CommandScope.ENGINE, CommandScope.TRAIN}:
                for state in cls._instance._state.get(scope, {}).values():
                    if state.record_no == record_no:
                        return state
        return None

    def __new__(cls, *args, **kwargs):
        """
        Provides singleton functionality. We only want one instance
        of this class in a process
        """
        with cls._lock:
            if ComponentStateStore._instance is None:
                ComponentStateStore._instance = super().__new__(cls)
                ComponentStateStore._instance._initialized = False
            return ComponentStateStore._instance

    def __init__(
        self,
        topics: List[str | CommandScope] = None,
        listeners: Tuple = None,
        is_base: bool = False,
        is_ser2: bool = False,
    ) -> None:
        if self._initialized:
            # The singleton may have been created by an early state lookup before
            # PyTrain has constructed its command listeners. Bind them when the
            # owning PyTrain instance supplies them during startup.
            if listeners is not None:
                self._listeners = listeners
            return
        else:
            self._initialized = True

        from .engine_state import EngineState

        self._dependencies = DependencyCache.build()
        self._listeners = listeners if listeners is not None else ()
        self._state: dict[CommandScope, ComponentStateDict] = SystemStateDict()

        self._bt_index: dict[int, SortedDict[int, EngineState]] = {}
        self._pseudo_train_index: dict[int, TrainState] = {}
        self._pseudo_train_ids_by_address: dict[int, int] = {}
        # Prevent queued updates from recreating recently deleted states.
        self._deleted_addresses: set[tuple[CommandScope, int]] = set()
        # Reject old train roster responses even after a different record reuses an address.
        self._retired_train_records: dict[int, set[int | None]] = {}
        self._is_base = is_base
        self._is_ser2 = is_ser2
        self._filter_updates = is_base is True and is_ser2 is True
        self._lcs_config_lock = threading.RLock()
        self._lcs_config_reqs: dict[tuple[PdiCommand, int], LcsReq] = {}
        # ASC2/BPC2 metadata has no scope on the wire; CONFIG resolves its owning state.
        self._lcs_metadata_reqs: dict[tuple[PdiCommand, int, int], Asc2Req | Bpc2Req] = {}
        self._lcs_config_epoch = 0
        if topics:
            for topic in topics:
                if self.is_valid_topic(topic):
                    for listener in self._listeners:
                        listener.listen_for(self, topic)
                else:
                    raise TypeError(f"Topic {topic} is not valid")
        log.debug(self)

    def __repr__(self) -> str:
        return f"<ComponentStateStore Base: {self._is_base} Ser2: {self._is_ser2} Filtering: {self._filter_updates}>"

    def __contains__(self, scope: CommandScope) -> bool:
        return scope in self._state

    # noinspection PyProtectedMember
    def __call__(self, command: Message) -> None:
        from ..pdi.ble_req import BleReq

        """
        Callback, per the Subscriber protocol in CommandListener
        """
        if command:
            if isinstance(command, BleReq):
                log.debug(f"ComponentStateStore.__call__ ignoring: {command}")
                return
            try:
                if (
                    isinstance(command, (Asc2Req, Bpc2Req))
                    and command.pdi_command in {PdiCommand.ASC2_RX, PdiCommand.BPC2_RX}
                    and (command.is_firmware_req or command.is_info_req or command.is_status_req)
                ):
                    command = self._cache_lcs_metadata(command)
                    if command is None:
                        return
                if command.scope == CommandScope.TRAIN and 100 <= command.address <= 127:
                    from ..pdi.base_req import BaseReq

                    # Pseudo RF echoes duplicate the owner's four-digit traffic;
                    # they must not create a state or update a real D4 namesake.
                    if isinstance(command, CommandReq) and command.is_pseudo_train:
                        return
                    if isinstance(command, BaseReq):
                        existing = self.query(CommandScope.TRAIN, command.address)
                        if command.pdi_command in {PdiCommand.BASE_MEMORY, PdiCommand.BASE_TRAIN} or not (
                            existing is not None and existing.is_d4
                        ):
                            return
                if command.scope == CommandScope.TRAIN and isinstance(command, CompDataMixin):
                    from ..pdi.d4_req import D4Req

                    record = command.record_no if isinstance(command, D4Req) else None
                    if record in getattr(self, "_retired_train_records", {}).get(command.address, set()):
                        return
                if self._update_pseudo_train_field(command):
                    return
                if isinstance(command, CommandReq):
                    # A four-digit address programming echo carries no engine state.
                    if (
                        command.scope == CommandScope.ENGINE
                        and command.address > 99
                        and command.command == Engine2.SET_ADDRESS
                    ):
                        return
                    if command.is_halt:  # send to all known devices
                        if self._filter_updates and command.is_filtered:
                            if log.isEnabledFor(logging.DEBUG):
                                log.debug(f"Command {command} is suppressed")
                        else:
                            for scope in self._state:
                                for address in self._state[scope]:
                                    self._state[scope][address].update(command)
                            return
                    elif command.is_system_halt:  # send to all known engines and trains
                        for scope in self._state:
                            if scope in {CommandScope.ENGINE, CommandScope.TRAIN}:
                                for address in self._state[scope]:
                                    self._state[scope][address].update(command)
                        return
                if command.scope in SCOPE_TO_STATE_MAP:
                    if self._filter_updates and command.is_filtered:
                        if log.isEnabledFor(logging.DEBUG):
                            log.debug(f"Command {command} is suppressed")
                    else:
                        if (
                            command.address == BROADCAST_ADDRESS and command.scope != CommandScope.SYNC
                        ):  # broadcast address
                            for address in self._state[command.scope]:
                                self._state[command.scope][address].update(command)
                        else:  # update the device state (identified by scope/address)
                            # make sure we haven't filled a slot based on a previous engine's road number
                            address = command.address
                            scope = command.scope
                            if (scope, address) in self._deleted_addresses:
                                if isinstance(command, CompDataMixin) and command.is_comp_data_record:
                                    self._deleted_addresses.discard((scope, address))
                                else:
                                    return
                            if address > 99:
                                state = self.query(scope, address)
                                if state and state.address != address:
                                    del self._state[scope][address]

                            state = self._state[scope][address]
                            state.update(command)
                            # A concurrent clear can remove this object while update waits
                            # for its lock. Never index a deleted snapshot or create a new
                            # default state by looking it up through __getitem__ again.
                            if state.is_deleted is True or self.query(scope, address) is not state:
                                return
                            if isinstance(command, CompDataMixin) and command.is_comp_data_record:
                                self._index_pseudo_train(state)
                            if isinstance(command, LcsReq) and command.is_config_req:
                                self._cache_lcs_config(command)
                            if (
                                isinstance(command, CompDataMixin)
                                and command.comp_data
                                and command.comp_data.scope == CommandScope.ENGINE
                                and command.comp_data._bt_id
                                and CommandScope.ENGINE in self._state
                                and address in self._state[CommandScope.ENGINE]
                            ):
                                if command.comp_data._bt_id not in self._bt_index:
                                    sd = self._bt_index[command.comp_data._bt_id] = SortedDict()
                                else:
                                    sd = self._bt_index[command.comp_data._bt_id]
                                sd[address] = self._state[CommandScope.ENGINE][address]
                else:
                    log.warning(f"Received Unknown State Update: {command.scope} {command}")
            except RequestConfigurationException:
                pass

    def _cache_lcs_metadata(self, metadata: Asc2Req | Bpc2Req) -> Asc2Req | Bpc2Req | None:
        if metadata.is_error or not 1 <= metadata.address <= 99:
            return None
        # Own a private packet: other dispatcher subscribers retain the original scope.
        resolved = type(metadata)(metadata.as_bytes)
        with self._lcs_config_lock:
            self._lcs_metadata_reqs[(metadata.command, metadata.address, metadata.action.bits)] = resolved
            config = self._lcs_config_reqs.get((metadata.command, metadata.address))
            scope = config.scope if isinstance(config, type(metadata)) and config.mode in {0, 1, 2, 3} else None
        if scope is None:
            return None
        resolved.scope = scope
        return resolved

    def _replay_lcs_metadata(self, metadata: Asc2Req | Bpc2Req, config: Asc2Req | Bpc2Req, epoch: int) -> None:
        resolved = type(metadata)(metadata.as_bytes)
        resolved.scope = config.scope
        with self._lcs_config_lock:
            if (
                self._lcs_config_epoch != epoch
                or self._lcs_config_reqs.get((config.command, config.address)) is not config
            ):
                return
            state = self.query(config.scope, config.address)
        # Do not re-cache a staged reply: a sync reset retires its generation.
        if state is not None:
            state.update(resolved)

    def _cache_lcs_config(self, config: LcsReq) -> None:
        if config.is_error:
            return
        with self._lcs_config_lock:
            self._lcs_config_reqs[(config.command, config.address)] = config
            if isinstance(config, (Asc2Req, Bpc2Req)):
                log.debug("LCS CONFIG cached: %s %s mode=%s", config.command.name, config.address, config.mode)
                repaired = self._link_lcs_ports(config, tuple(self._lcs_config_reqs.values()))
                if repaired and self.is_state_synchronized():
                    log.info(
                        "LCS port links repaired on CONFIG: %s %s %s, ports at %s",
                        config.command.name,
                        config.scope.name,
                        config.address,
                        repaired,
                    )
            epoch = self._lcs_config_epoch
            metadata = (
                tuple(
                    request
                    for (command, address, _action), request in self._lcs_metadata_reqs.items()
                    if command == config.command and address == config.address
                )
                if isinstance(config, (Asc2Req, Bpc2Req)) and config.mode in {0, 1, 2, 3}
                else ()
            )
        # State changes can notify observers; never replay while holding the cache lock.
        for request in metadata:
            self._replay_lcs_metadata(request, config, epoch)

    def _remove_pseudo_train(self, state: ComponentState) -> None:
        from .engine_state import TrainState

        if not isinstance(state, TrainState):
            return
        pseudo_id = self._pseudo_train_ids_by_address.get(state.address)
        if pseudo_id is not None and self._pseudo_train_index.get(pseudo_id) is state:
            del self._pseudo_train_index[pseudo_id]
            del self._pseudo_train_ids_by_address[state.address]

    def _index_pseudo_train(self, state: ComponentState) -> None:
        from .engine_state import TrainState

        if not isinstance(state, TrainState):
            return
        with self._lock:
            if state.is_deleted is True or self.query(CommandScope.TRAIN, state.address) is not state:
                return
            self._remove_pseudo_train(state)
            if state.is_d4:
                pseudo_id = state.pseudo_train_id
                if isinstance(pseudo_id, int) and 100 <= pseudo_id <= 127:
                    old_owner = self._pseudo_train_index.get(pseudo_id)
                    if old_owner is not None:
                        self._pseudo_train_ids_by_address.pop(old_owner.address, None)
                    self._pseudo_train_index[pseudo_id] = state
                    self._pseudo_train_ids_by_address[state.address] = pseudo_id
                    # A newly discovered owner can reuse a retired pseudo placeholder.
                    if state.address != pseudo_id:
                        self._deleted_addresses.discard((CommandScope.TRAIN, pseudo_id))
                        retired = getattr(self, "_retired_train_records", {}).get(pseudo_id)
                        if retired is not None:
                            retired.discard(None)

    def _update_pseudo_train_field(self, command: Message) -> bool:
        from ..pdi.constants import D4Action
        from ..pdi.d4_req import D4Req

        if (
            isinstance(command, D4Req)
            and command.scope == CommandScope.TRAIN
            and command.action in {D4Action.QUERY, D4Action.UPDATE}
            and not command.is_comp_data_record
            and command.start is not None
            and command.data_length is not None
            and command.start <= 0xB6 < command.start + command.data_length
        ):
            state = self.by_record_no(command.record_no, CommandScope.TRAIN)
            data = command.data_bytes
            if state is not None and state.comp_data is not None and data:
                for field, value in state.comp_data.parse_partial(data[: command.data_length], command.start, d4=True):
                    setattr(state.comp_data, field, value)
                self._index_pseudo_train(state)
            # An acknowledgment has no data; it must not clear the index or create train 0.
            return True
        return False

    def _clear_config_cache(self) -> None:
        with self._lcs_config_lock:
            log.debug("LCS CONFIG cache reset at sync start: %d entries", len(self._lcs_config_reqs))
            self._lcs_config_reqs.clear()
            self._lcs_metadata_reqs.clear()
            self._lcs_config_epoch += 1

    @staticmethod
    def _lcs_port_count(config: LcsReq) -> int:
        if config.scope not in {CommandScope.ACC, CommandScope.SWITCH, CommandScope.TRAIN}:
            return 0
        if isinstance(config, Asc2Req) and config.mode not in {0, 1, 2, 3}:
            return 0
        if isinstance(config, Bpc2Req) and config.mode not in {0, 1, 2, 3}:
            return 0
        return config.num_addressable_ports

    # noinspection PyProtectedMember
    def _link_lcs_ports(self, config: LcsReq, configs: tuple[LcsReq, ...]) -> list[int]:
        count = self._lcs_port_count(config)
        if count <= 1:
            return []
        scope, address = config.scope, config.address
        parent = self.get_state(scope, address, False)
        if not isinstance(parent, LcsProxyState):
            log.warning(
                "LCS port links unavailable: %s %s %s has no base state", config.command.name, scope.name, address
            )
            return []

        other_configs = [
            other
            for other in configs
            if other.scope == scope and other.address != address and self._lcs_port_count(other) > 0
        ]
        repaired = []
        for port_address in range(address + 1, min(99, address + count - 1) + 1):
            child = self.get_state(scope, port_address, False)
            if isinstance(child, LcsProxyState) and child.parent is parent:
                continue
            if any(
                other.address <= port_address < other.address + self._lcs_port_count(other) for other in other_configs
            ):
                log.warning(
                    "LCS port link conflict: %s %s claims %s %s", config.command.name, address, scope.name, port_address
                )
                continue
            child = child if child is not None else self.get_state(scope, port_address)
            if isinstance(child, LcsProxyState):
                child._parent = parent
                # The module's configuration confirms this port exists.
                self.set_state(scope, port_address, child)
                repaired.append(port_address)
        return repaired

    # noinspection PyProtectedMember
    def _process_config_cache(self) -> None:
        with self._lcs_config_lock:
            configs = tuple(self._lcs_config_reqs.values())
            if log.isEnabledFor(logging.DEBUG):
                log.debug(
                    "LCS CONFIG cache at Sync Complete (command, scope, address, mode): %s",
                    [
                        (config.command.name, config.scope.name, config.address, getattr(config, "mode", None))
                        for config in configs
                    ],
                )
            for config in configs:
                if config.scope == CommandScope.IRDA:
                    parent = self.get_state(CommandScope.IRDA, config.address, False)
                    child = self.get_state(CommandScope.ACC, config.address)
                    if parent and child:
                        child._parent = parent
                    continue
                repaired = self._link_lcs_ports(config, configs)
                if repaired and isinstance(config, (Asc2Req, Bpc2Req)):
                    log.info(
                        "LCS post-sync validation repaired port links: %s %s %s, ports at %s",
                        config.command.name,
                        config.scope.name,
                        config.address,
                        repaired,
                    )

    @property
    def is_empty(self) -> bool:
        return len(self._state) == 0

    @property
    def is_base(self) -> bool:
        return self._is_base

    @property
    def is_ser2(self) -> bool:
        return self._is_ser2

    @property
    def is_filter_updates(self) -> bool:
        return self._filter_updates

    @staticmethod
    def is_valid_topic(topic: Topic) -> bool:
        return isinstance(topic, CommandScope) or (
            isinstance(topic, tuple) and len(topic) > 1 and isinstance(topic[0], CommandScope)
        )

    def listen_for(self, topics: Topic | List[Topic]) -> None:
        if isinstance(topics, list):
            for topic in topics:
                if self.is_valid_topic(topic):
                    for listener in self._listeners:
                        listener.listen_for(self, topic)
        else:
            if self.is_valid_topic(topics):
                for listener in self._listeners:
                    listener.listen_for(self, topics)

    def query(self, scope: CommandScope, address: int = None) -> T | List[T] | None:
        if scope in self._state:
            if address is None:
                return self.get_all(scope)
            elif address in self._state[scope]:
                return self._state[scope][address]
        return None

    def get_all(self, scope: CommandScope) -> List[T]:
        if scope in self._state:
            # ignore dups where we store an entry for the item's road number
            valids = {v.address for k, v in self._state[scope].items()}
            states = [v for k, v in self._state[scope].items() if k in valids]
            states.sort(key=lambda x: x.address)
            return states
        else:
            return []

    def keys(self, scope: CommandScope = None) -> List[CommandScope] | List[int]:
        if scope is None:
            li = list(self._state.keys())
            li.sort(key=lambda x: x.label)
        elif scope in self._state:
            states = self.get_all(scope)
            li = list(s.address for s in states)
            li.sort()
        else:
            li = []
        return li

    def component(self, scope: CommandScope, address: int) -> T:
        if (
            (
                scope
                in {CommandScope.ACC, CommandScope.TRAIN, CommandScope.SWITCH, CommandScope.IRDA, CommandScope.ROUTE}
                and 1 <= address <= 99
            )
            or (scope == CommandScope.ENGINE and 1 <= address <= 9999)
            or (scope == CommandScope.BASE and address == 0)
        ):
            return self._state[scope][address]
        raise ValueError(f"Invalid scope/address: {scope} {address}")

    def scopes(self) -> Set[CommandScope]:
        return set(self._state.keys())

    def addresses(self, scope: CommandScope) -> set[int]:
        return set(self._state[scope].keys())

    def _delete_state(self, scope: CommandScope, address: int) -> None:
        with self._lock:
            if scope not in self._state or address not in self._state[scope]:
                return
            state = self._state[scope][address]
            self._remove_pseudo_train(state)
            # A road number can be another key for the same state object.
            for key, value in list(self._state[scope].items()):
                if value is state:
                    self._deleted_addresses.add((scope, key))
                    del self._state[scope][key]
            for bt_id, entries in list(self._bt_index.items()):
                for key, value in list(entries.items()):
                    if value is state:
                        del entries[key]
                if not entries:
                    del self._bt_index[bt_id]
            state_changes.publish(scope, state.address)


# noinspection DuplicatedCode
class DependencyCache(Generic[T, C, E]):
    """
    Manages relationships between TMCC Commands. For example, sending the Reset command
    (number 0) to an engine causes the following results:
        - speed is set to zero
        - direction is set to Fwd
        - bell is disabled
        - engine rpm set to 0
        - engine labor set to 12
        - engine starts up immediately
    The reverse mapping, results to causes, is used to maintain a consistent state on a
    control panel. For example, if an indicator light specifies an engine is set to Rev,
    sending the reset command would turn that light off.
    """

    _instance: DependencyCache | None = None
    _lock = threading.RLock()

    @classmethod
    def build(cls) -> DependencyCache:
        """
        Factory method to create a ComponentStateStore instance
        """
        return DependencyCache()

    # noinspection PyUnreachableCode
    @classmethod
    def listen_for_enablers(cls, request: CommandReq, callback: Subscriber) -> List[E | Tuple[E, int]] | None:
        enablers = None
        if cls._instance is not None:
            if CommBuffer.is_server():
                listener = CommandListener.build()
            elif CommBuffer.is_client():
                listener = ClientStateListener.build()
            else:
                raise AttributeError("CommBuffer must be server or client")
            enablers = cls._instance.enabled_by(request.command, dereference_aliases=True, include_aliases=False)
            for enabler in enablers:
                if isinstance(enabler, tuple):
                    listener.listen_for(callback, request.scope, request.address, enabler[0], enabler[1])
                    listener.listen_for(callback, request.scope, BROADCAST_ADDRESS, enabler[0], enabler[1])
                else:
                    listener.listen_for(callback, request.scope, request.address, enabler)
                    listener.listen_for(callback, request.scope, BROADCAST_ADDRESS, enabler)
        return enablers

    # noinspection PyUnreachableCode
    @classmethod
    def listen_for_disablers(cls, request: CommandReq, callback: Subscriber) -> List[E | Tuple[E, int]] | None:
        disablers = None
        if cls._instance is not None:
            if CommBuffer.is_server():
                listener = CommandListener.build()
            elif CommBuffer.is_client():
                listener = ClientStateListener.build()
            else:
                raise AttributeError("CommBuffer must be server or client")
            disablers = cls._instance.disabled_by(request.command, dereference_aliases=True, include_aliases=False)
            for disabler in disablers:
                if isinstance(disabler, tuple):
                    listener.listen_for(callback, request.scope, request.address, disabler[0], disabler[1])
                    listener.listen_for(callback, request.scope, BROADCAST_ADDRESS, disabler[0], disabler[1])
                else:
                    listener.listen_for(callback, request.scope, request.address, disabler)
                    listener.listen_for(callback, request.scope, BROADCAST_ADDRESS, disabler)
        return disablers

    def __init__(self) -> None:
        if self._initialized:
            return
        else:
            self._initialized = True
        self._causes: dict[C, set[E]] = defaultdict(set)
        self._caused_bys: dict[E, Set[C]] = defaultdict(set)
        self._toggles: dict[C, set[E]] = defaultdict(set)
        self._toggled_by: dict[E, set[C]] = defaultdict(set)
        self.initialize()

    def __new__(cls, *args, **kwargs):
        """
        Provides singleton functionality. We only want one instance
        of this class in a process
        """
        with cls._lock:
            if DependencyCache._instance is None:
                DependencyCache._instance = super().__new__(cls)
                DependencyCache._instance._initialized = False
            return DependencyCache._instance

    @staticmethod
    def _harvest_commands(commands: Set[E], dereference_aliases: bool, include_aliases: bool) -> Set[E]:
        cmd_set = set()
        for cmd in commands:
            if isinstance(cmd, CommandDefEnum) and cmd.is_alias:
                if include_aliases:
                    cmd_set.add(cmd)
                if dereference_aliases:
                    cmd_set.add(cmd.alias)
            else:
                cmd_set.add(cmd)
        return cmd_set

    def causes(self, cause: C, *results: E) -> None:
        """
        Define the results that are triggered when a cause command occurs
        """
        for result in results:
            self._causes[cause].add(result)
            self._caused_bys[result].add(cause)
        # if the cause is an aliased command, register the base command
        if isinstance(cause, CommandDefEnum) and cause.is_alias and hasattr(cause, "alias") and cause.alias is not None:
            self.causes(cause.alias, *results)

    def caused_by(self, command: E, dereference_aliases: bool = False, include_aliases: bool = True) -> Set[C]:
        """
        Returns a list of CommandDefEnums that can cause the given command to be issued.
        These commands should be "listened for" to as indicators for this state change
        """
        if command in self._caused_bys:
            causes = self._harvest_commands(self._caused_bys[command], dereference_aliases, include_aliases)
            if command not in causes:
                # noinspection PyTypeChecker
                causes.update(self._harvest_commands({command}, dereference_aliases, include_aliases))
            return causes
        else:
            return {command}

    def results_in(self, command: C, dereference_aliases: bool = False, include_aliases: bool = True) -> Set[E]:
        """
        Returns a list of the CommandDefEnums that result from issuing the given command.
        """
        if command in self._causes:
            results = self._harvest_commands(self._causes[command], dereference_aliases, include_aliases)
            if command not in results:
                # noinspection PyTypeChecker
                results.update(self._harvest_commands({command}, dereference_aliases, include_aliases))
            return results
        elif isinstance(command, CommandDefEnum) and command.is_alias and command.alias in self._causes:
            results = self._harvest_commands(self._causes[command.alias], dereference_aliases, include_aliases)
            if command.is_alias not in results:
                results.update(self._harvest_commands({command.alias}, dereference_aliases, include_aliases))
            return results
        else:
            return {command}

    def enabled_by(
        self, command: C, dereference_aliases: bool = False, include_aliases: bool = True
    ) -> List[E | Tuple[E, int]]:
        return list(self._harvest_commands(self.caused_by(command), dereference_aliases, include_aliases))

    def disabled_by(
        self, command: C, dereference_aliases: bool = False, include_aliases: bool = True
    ) -> List[E | Tuple[E, int]]:
        disabled = set()
        if command in self._toggles:
            disabled.update(self._harvest_commands(self._toggles[command], dereference_aliases, include_aliases))
            for state in list(disabled):  # as we may add items, we need to loop over as copy
                disabled.update(self._harvest_commands(self.caused_by(state), dereference_aliases, include_aliases))
        return list(disabled)

    def toggles(self, actor: C, *toggles: E) -> None:
        for toggled in toggles:
            self._toggles[actor].add(toggled)
            self._toggled_by[toggled].add(actor)

    def initialize(self) -> None:
        self._causes.clear()
        self._caused_bys.clear()

        # define command relationships
        # self.causes(Halt1.HALT, Engine1.SPEED_STOP_HOLD, Engine2.SPEED_STOP_HOLD, Aux.AUX2_OFF, Aux.AUX1_OFF)
        # self.causes(Halt2.HALT, Engine2.SPEED_STOP_HOLD)
        self.causes(Engine2.SYSTEM_HALT, Engine2.SPEED_STOP_HOLD)

        # Engine commands, starting with Reset (Number 0)
        self.causes(
            Engine2.RESET,
            Engine2.STOP_IMMEDIATE,
            Engine2.ABSOLUTE_SPEED,
            Engine2.FORWARD_DIRECTION,
            Engine2.DIESEL_RPM,
            Engine2.ENGINE_LABOR_DEFAULT,
            Engine2.BELL_OFF,
            Engine2.NUMERIC,
        )
        self.causes(
            Engine2.STOP_IMMEDIATE,
            Engine2.ABSOLUTE_SPEED,
            Engine2.DIESEL_RPM,
            Engine2.ENGINE_LABOR_DEFAULT,
        )
        self.causes(
            Engine2.FORWARD_DIRECTION,
            Engine2.STOP_IMMEDIATE,
            Engine2.ABSOLUTE_SPEED,
            Engine2.DIESEL_RPM,
            Engine2.ENGINE_LABOR_DEFAULT,
        )
        self.causes(
            Engine2.REVERSE_DIRECTION,
            Engine2.STOP_IMMEDIATE,
            Engine2.ABSOLUTE_SPEED,
            Engine2.DIESEL_RPM,
            Engine2.ENGINE_LABOR_DEFAULT,
        )
        self.causes(
            Engine2.TOGGLE_DIRECTION,
            Engine2.STOP_IMMEDIATE,
            Engine2.ABSOLUTE_SPEED,
            Engine2.DIESEL_RPM,
            Engine2.ENGINE_LABOR_DEFAULT,
        )

        self.causes(
            Engine2.SHUTDOWN_IMMEDIATE,
            Engine2.SPEED_STOP_HOLD,
            Engine2.STOP_IMMEDIATE,
            Engine2.DIESEL_RPM,
            Engine2.ENGINE_LABOR_DEFAULT,
        )

        # TMCC1 Engine Reset
        self.causes(
            Engine1.RESET,
            Engine1.SPEED_STOP_HOLD,
            Engine1.FORWARD_DIRECTION,
            Engine1.START_UP_IMMEDIATE,
            Engine1.RPM_DOWN,
            Engine1.NUMERIC,
        )
        self.causes(Engine1.FORWARD_DIRECTION, Engine1.SPEED_STOP_HOLD)
        self.causes(Engine1.REVERSE_DIRECTION, Engine1.SPEED_STOP_HOLD)
        self.causes(Engine1.TOGGLE_DIRECTION, Engine1.SPEED_STOP_HOLD)

        # define command toggles; commands that are essentially mutually exclusive
        self.toggles(Switch.OUT, Switch.THRU)
        self.toggles(Switch.THRU, Switch.OUT)

        self.toggles(Aux.AUX1_OPT_ONE, Aux.AUX2_OPT_ONE)
        self.toggles(Aux.AUX2_OPT_ONE, Aux.AUX1_OPT_ONE)

        self.toggles(Engine2.FORWARD_DIRECTION, Engine2.REVERSE_DIRECTION)
        self.toggles(Engine2.REVERSE_DIRECTION, Engine2.FORWARD_DIRECTION)

        self.toggles(Effects.SMOKE_OFF, Effects.SMOKE_LOW, Effects.SMOKE_MEDIUM, Effects.SMOKE_HIGH)
        self.toggles(Effects.SMOKE_LOW, Effects.SMOKE_OFF, Effects.SMOKE_MEDIUM, Effects.SMOKE_HIGH)
        self.toggles(Effects.SMOKE_MEDIUM, Effects.SMOKE_LOW, Effects.SMOKE_OFF, Effects.SMOKE_HIGH)
        self.toggles(Effects.SMOKE_HIGH, Effects.SMOKE_LOW, Effects.SMOKE_MEDIUM, Effects.SMOKE_OFF)
