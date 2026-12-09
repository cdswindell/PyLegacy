"""Capture working-set inputs without exposing live state to Qt properties."""

from types import SimpleNamespace

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope

from .presentation import is_pseudo_train
from .state_snapshot import detached_state


class WorkingSetSnapshot:
    """Own scalar identity/activity values and immutable consist membership."""

    def __init__(self) -> None:
        self.states = {}
        self.physical_keys = {}
        self.memberships = {}
        self.train_link_keys = set()
        if not ComponentStateStore.is_built():
            return
        store = ComponentStateStore.get()
        copies = {}
        for scope in (CommandScope.ENGINE, CommandScope.TRAIN, CommandScope.IRDA):
            rows = {}
            for live in store.get_all(scope):
                state = detached_state(live, copies)
                fields = {
                    key: getattr(state, key, None)
                    for key in (
                        "scope",
                        "tmcc_id",
                        "is_deleted",
                        "record_no",
                        "road_name",
                        "name",
                        "road_number",
                        "engine_type",
                        "bt_int",
                        "train_tmcc_id",
                        "speed",
                        "target_speed",
                        "direction",
                        "train_brake",
                        "momentum",
                        "smoke",
                        "smoke_level",
                        "labor",
                        "rpm",
                        "last_engine_id",
                        "is_train",
                        "last_updated",
                    )
                }
                fields["pseudo_train"] = is_pseudo_train(state)
                fields["consist_components"] = tuple(
                    SimpleNamespace(tmcc_id=component.tmcc_id, is_train_link=component.is_train_link)
                    for component in getattr(state, "consist_components", ()) or ()
                )
                rows[state.tmcc_id] = SimpleNamespace(**fields)
            self.states[scope] = rows
        self.physical_keys = {
            state.tmcc_id: ("bt", state.bt_int) if state.bt_int else ("tmcc", state.tmcc_id)
            for state in self.get_all(CommandScope.ENGINE)
        }
        for train in self.get_all(CommandScope.TRAIN):
            if train.is_deleted:
                continue
            for component in train.consist_components:
                key = self.physical_keys.get(component.tmcc_id, ("tmcc", component.tmcc_id))
                self.memberships.setdefault(key, set()).add(train.tmcc_id)
                if component.is_train_link:
                    self.train_link_keys.add(key)
        for state in self.get_all(CommandScope.ENGINE):
            if state.train_tmcc_id:
                self.memberships.setdefault(self.physical_keys[state.tmcc_id], set()).add(state.train_tmcc_id)

    def get_state(self, scope, address):
        return self.states.get(scope, {}).get(address)

    def get_all(self, scope):
        return tuple(self.states.get(scope, {}).values())
