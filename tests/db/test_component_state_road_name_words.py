from collections.abc import Iterator

import pytest

from src.pytrain.db.component_state import ComponentState
from src.pytrain.db.component_state_store import ComponentStateStore
from src.pytrain.protocol.constants import CommandScope


@pytest.fixture
def road_name_store(monkeypatch: pytest.MonkeyPatch) -> Iterator[ComponentStateStore]:
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    store = ComponentStateStore.build()
    yield store
    ComponentStateStore.reset()


def set_road_name(scope: CommandScope, address: int, name: str | None) -> ComponentState:
    state = ComponentStateStore.get_state(scope, address)
    assert isinstance(state, ComponentState)
    # Road names normally arrive in protocol replies; set the backing field to isolate word collection.
    # noinspection PyProtectedMember
    state._road_name = name
    return state


def test_road_name_words_without_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    assert ComponentState.road_name_words() == set()
    assert not ComponentStateStore.is_built()


def test_road_name_words_empty_store(road_name_store: ComponentStateStore) -> None:
    assert ComponentState.road_name_words() == set()
    assert road_name_store.scopes() == set()


def test_road_name_words_example(road_name_store: ComponentStateStore) -> None:
    set_road_name(CommandScope.ENGINE, 1, "Union Pacific GP35")
    set_road_name(CommandScope.ENGINE, 2, "Southern Pacific 2-6-6-2")

    assert ComponentState.road_name_words() == {"union", "pacific", "southern", "gp35"}
    assert road_name_store.keys(CommandScope.ENGINE) == [1, 2]


@pytest.mark.parametrize(
    "scope",
    [CommandScope.ENGINE, CommandScope.TRAIN, CommandScope.ROUTE, CommandScope.SWITCH, CommandScope.ACC],
)
def test_road_name_words_includes_each_scope(road_name_store: ComponentStateStore, scope: CommandScope) -> None:
    set_road_name(scope, 1, "  Union\tPACIFIC\nGP35  union  123  2-6-6-2  ---  ")
    set_road_name(CommandScope.BLOCK, 2, "Excluded Block")

    assert ComponentState.road_name_words() == {"union", "pacific", "gp35"}
    assert road_name_store.keys(scope) == [1]


@pytest.mark.parametrize("name", [None, "", " \t\n", "123 2-6-6-2 ---"])
def test_road_name_words_ignores_missing_or_numeric_names(
    road_name_store: ComponentStateStore, name: str | None
) -> None:
    set_road_name(CommandScope.ENGINE, 1, name)

    assert ComponentState.road_name_words() == set()
    assert road_name_store.keys(CommandScope.ENGINE) == [1]


def test_road_name_words_recalculates_after_roster_changes(road_name_store: ComponentStateStore) -> None:
    set_road_name(CommandScope.ENGINE, 1, "Union Pacific")
    original = ComponentState.road_name_words()
    original.add("caller-added")
    assert ComponentState.road_name_words() == {"union", "pacific"}

    set_road_name(CommandScope.ENGINE, 1, "Southern Pacific")
    accessory = set_road_name(CommandScope.ACC, 2, "Water Tower")
    assert ComponentState.road_name_words() == {"southern", "pacific", "water", "tower"}

    ComponentStateStore.delete_state(accessory)
    assert ComponentState.road_name_words() == {"southern", "pacific"}
    assert original == {"union", "pacific", "caller-added"}
    assert road_name_store.get_all(CommandScope.ACC) == []


@pytest.mark.parametrize(
    "scope",
    [
        CommandScope.ENGINE,
        CommandScope.TRAIN,
        CommandScope.ROUTE,
        CommandScope.SWITCH,
        CommandScope.ACC,
        CommandScope.BLOCK,
    ],
)
def test_road_name_words_filters_by_scope(road_name_store: ComponentStateStore, scope: CommandScope) -> None:
    for loaded_scope in (
        CommandScope.ENGINE,
        CommandScope.TRAIN,
        CommandScope.ROUTE,
        CommandScope.SWITCH,
        CommandScope.ACC,
        CommandScope.BLOCK,
    ):
        set_road_name(loaded_scope, 1, f"{loaded_scope.name} Pacific")

    assert ComponentState.road_name_words(scope=scope) == {scope.name.lower(), "pacific"}
    assert road_name_store.keys(scope) == [1]


def test_road_name_words_empty_scope(road_name_store: ComponentStateStore) -> None:
    set_road_name(CommandScope.ENGINE, 1, "Union Pacific")

    assert ComponentState.road_name_words(CommandScope.TRAIN) == set()
    assert road_name_store.scopes() == {CommandScope.ENGINE}


def test_road_name_words_count_defaults_to_engine_occurrences(road_name_store: ComponentStateStore) -> None:
    set_road_name(CommandScope.ENGINE, 1, "Union PACIFIC Pacific GP35 123")
    set_road_name(CommandScope.ENGINE, 2, "Southern Pacific")
    set_road_name(CommandScope.TRAIN, 1, "Union Passenger")
    assert ComponentState.road_name_words_count() == {"union": 1, "pacific": 3, "gp35": 1, "southern": 1}
    assert ComponentState.road_name_words_count(CommandScope.TRAIN) == {"union": 1, "passenger": 1}
    set_road_name(CommandScope.ENGINE, 2, "Southern")
    assert ComponentState.road_name_words_count()["pacific"] == 2


def test_road_name_words_count_does_not_build_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    assert ComponentState.road_name_words_count() == {}
    assert not ComponentStateStore.is_built()
