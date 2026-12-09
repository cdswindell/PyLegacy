"""Shared engine capture preserves each workspace's roster state and ownership."""

import json

import pytest

from tests.ui.native_deck_support import run_native_program


# Production Qt identifiers retain their spelling inside the native program.
# noinspection SpellCheckingInspection
CATALOG_CHARACTERIZATION = r"""
import json
from threading import get_ident
from time import perf_counter
from unittest.mock import patch
from PySide6.QtTest import QTest
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.catalog_controller import EngineCatalogController
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, wait_until

store = populate_deck_store()
for address in range(1,9):
    # Match a completed Base identity readback, including its presentation field.
    vars(store.get_state(CommandScope.ENGINE,address))["_road_name"] = f"Deck engine {address}"
store.get_state(CommandScope.ENGINE,8).comp_data.engine_type = 1
captures = []
closed = []
profile = {}
original_read = EngineCatalogController._read_catalog
original_close = EngineCatalogController.close
def capture(cls):
    started = perf_counter()
    result = original_read()
    captures.append((get_ident(), perf_counter() - started))
    return result

def close_catalog(controller):
    closed.append(id(controller))
    original_close(controller)

def checks(app, window, deck):
    deck._timer.stop()
    left, right = deck.left, deck.right
    left_catalog = left.controllers["engineCatalogController"]
    right_catalog = right.controllers["engineCatalogController"]
    initial_captures = len(captures)
    assert left.cab is not right.cab
    assert left.cab.selectAddress("ENGINE", 1)
    assert right.cab.selectAddress("ENGINE", 2)
    left.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible=true; '
                  'engineCatalog.searchText="engine 1"; engineCatalog.sortMode="name"; '
                  'engineCatalog.engineTypeFilter="DIESEL"')
    right.evaluate('window.changeScope("TRAIN", false); window.engineCatalogVisible=true; '
                   'engineCatalog.searchText="train"; engineCatalog.sortMode="road"')
    assert right.cab.selectAddress("TRAIN", 41)
    QTest.qWait(40)
    left_ids = left.evaluate('engineCatalog.filteredTargets().map(row=>row.tmccId).join(",")')
    assert left_ids == "1", (left_ids,left.evaluate('engineCatalog.searchText'),
        left.evaluate('engineCatalog.scope'),left_catalog.engines)
    assert right.evaluate('engineCatalog.filteredTargets().map(row=>row.tmccId).join(",")') == "41"
    assert left.evaluate('engineCatalog.scope') == "ENGINE"
    assert right.evaluate('engineCatalog.scope') == "TRAIN"
    assert left.evaluate('engineCatalog.typeFilter') == "DIESEL"
    assert right.evaluate('engineCatalog.typeFilter') == "ALL"
    left.scroll_catalog_to_end(False)
    right.scroll_catalog_to_end(False)
    assert left.evaluate('window.controllerRow.tmccId') == 1
    assert right.evaluate('window.controllerRow.tmccId') == 41
    store.get_state(CommandScope.ENGINE, 1).comp_data.road_name = "Renamed engine 1"
    vars(store.get_state(CommandScope.ENGINE,1))["_road_name"] = "Renamed engine 1"
    changes = frozenset({StateChange(CommandScope.ENGINE, 1)})
    before = len(captures)
    left_catalog.applyStateChanges(changes)
    right_catalog.applyStateChanges(changes)
    wait_until(lambda: all(c.engines[0]["roadName"] == "Renamed engine 1"
                           for c in (left_catalog,right_catalog)))
    assert left_catalog.engines == right_catalog.engines
    refresh = captures[before:]
    assert refresh and all(thread != get_ident() for thread, _duration in refresh)
    assert left.evaluate('engineCatalog.searchText') == "engine 1"
    assert right.evaluate('engineCatalog.searchText') == "train"
    assert left.evaluate('engineCatalog.sortMode') == "name"
    assert right.evaluate('engineCatalog.sortMode') == "road"
    assert left.evaluate('engineCatalog.typeFilter') == "DIESEL"
    assert right.evaluate('engineCatalog.typeFilter') == "ALL"
    assert left.cab.tmccId == 1 and right.cab.tmccId == 41
    left.evaluate('engineCatalog.clearSearch()')
    assert right.evaluate('engineCatalog.searchText') == "train"
    left.scroll_catalog_to_end(True)
    assert left.evaluate('window.controllerRow.tmccId') == 2
    left.scroll_catalog_to_end(False)
    assert left.evaluate('window.controllerRow.tmccId') == 1
    assert right.evaluate('window.controllerRow.tmccId') == 41
    profile.update(initial_captures=initial_captures, refresh_captures=len(refresh),
        refresh_capture_seconds=sum(t for _,t in refresh),
        catalog_instances=len({id(left_catalog),id(right_catalog)}))

with patch.object(EngineCatalogController,"_read_catalog",classmethod(capture)), \
     patch.object(EngineCatalogController,"close",close_catalog):
    run_deck_checks(checks)
assert len(closed) == len(set(closed)), "Each owned catalog must be closed only once"
profile["closed_catalogs"] = len(closed)
print("CATALOG_PROFILE " + json.dumps(profile),flush=True)
"""


@pytest.mark.qt_gui
def test_catalog_refresh_preserves_each_panes_filter_sort_scope_and_selection():
    pytest.importorskip("PySide6")
    result = run_native_program(CATALOG_CHARACTERIZATION)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr
    profile = next(
        line.removeprefix("CATALOG_PROFILE ")
        for line in result.stdout.splitlines()
        if line.startswith("CATALOG_PROFILE ")
    )
    measured = json.loads(profile)
    assert measured["initial_captures"] == 1
    assert measured["refresh_captures"] == 1
    assert measured["closed_catalogs"] == measured["catalog_instances"] == 1
    print("CATALOG_PROFILE", measured)
