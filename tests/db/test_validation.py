#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

"""Validate raw field boundaries and relationships without changing input records."""

from copy import deepcopy
from threading import RLock
from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest

from src.pytrain.db.comp_data import AccessoryData, EngineData, RouteData, SwitchData, TrainData
from src.pytrain.db.components import ConsistComponent, RouteComponent
from src.pytrain.db.component_state import ComponentState
from src.pytrain.db.validation import RANGES, field_name, Record, StateValidator
from src.pytrain.pdi.pdi_device import PdiDevice, PdiDeviceConfig, IrdaDeviceConfig
from src.pytrain.pdi.irda_req import IrdaReq
from src.pytrain.pdi.constants import IrdaAction, PdiCommand
from src.pytrain.protocol.constants import CommandScope


ENGINE = CommandScope.ENGINE
TRAIN = CommandScope.TRAIN
SWITCH = CommandScope.SWITCH
ROUTE = CommandScope.ROUTE
ACC = CommandScope.ACC
DATA_TYPES = {ENGINE: EngineData, TRAIN: TrainData, SWITCH: SwitchData, ROUTE: RouteData, ACC: AccessoryData}


def record(scope=ENGINE, address=12, **fields):
    data = DATA_TYPES[scope](None, address)
    if isinstance(fields.get("road_name"), str):
        fields.setdefault("road_name_len", len(fields["road_name"]))
    for field, value in fields.items():
        setattr(data, field, value)
    return Record(scope, address, data)


def messages(validator, scope=None, address=None):
    return [f.message for f in validator.run(scope, address)]


@pytest.mark.parametrize("field,maximum", RANGES.items())
@pytest.mark.parametrize("boundary", (0, 1, 255, -1, 256))
def test_raw_field_boundaries(field, maximum, boundary):
    r = record()
    if not hasattr(r.data, field):
        return
    value = maximum if boundary == 1 else boundary
    setattr(r.data, field, value)
    issues = messages(StateValidator([r]))
    errors = [m for m in issues if m.startswith(field_name(field) + " incorrect;")]
    assert bool(errors) == (value not in (255,) and not 0 <= value <= maximum)


@pytest.mark.parametrize("field,maximum", RANGES.items())
def test_first_semantically_invalid_value_is_reported(field, maximum):
    r = record()
    if not hasattr(r.data, field):
        return
    setattr(r.data, field, maximum + 1)
    assert any(m.startswith(field_name(field) + " incorrect;") for m in messages(StateValidator([r])))


def test_raw_tmcc_speed_is_not_validated_on_the_decoded_scale():
    r = record(control_type=1, speed=199)
    assert not any(m.startswith("Speed incorrect;") for m in messages(StateValidator([r])))
    r.data.speed = 200
    assert any(
        "Speed incorrect; expected: 0 - 199 or 255 (undefined); found: 200" in m for m in messages(StateValidator([r]))
    )


def test_unknown_enum_and_known_universal_class():
    r = record(control_type=77, engine_class=255)
    issues = messages(StateValidator([r]))
    assert any("Control type incorrect; expected: 0, 1, 2, 3, 255; found: 77" in m for m in issues)
    assert not any("Engine class incorrect;" in m for m in issues)


def test_full_fuel_water_and_packed_rpm_labor_are_valid():
    r = record(road_name="Valid engine", fuel_level=255, water_level=255, rpm_labor=255, next_link=101)
    assert messages(StateValidator([r], sentinels={ENGINE: (101, 12)})) == []


def test_hybrid_consist_has_reciprocal_assignment_and_matching_units():
    engine = record(road_name="Hybrid member", control_type=2, train_tmcc_id=100, train_unit=1, next_link=101)
    train = record(TRAIN, 550, pseudo_train_id=100, consist_comps=[ConsistComponent(12, 1)])
    train.record_no = 0
    assert messages(StateValidator([engine, train], sentinels={ENGINE: (101, 12)})) == []
    engine.data.train_tmcc_id = 7
    issues = messages(StateValidator([engine, train]))
    assert any("references missing Train 7" in m for m in issues)
    assert "Engine 12's Train TMCC ID is incorrect; expected: 100; found: 7" in issues


@pytest.mark.parametrize("engine_id,train_id", [(2000, 550), (737, 450)])
def test_four_digit_engine_uses_record_reference_including_zero(engine_id, train_id):
    engine = record(address=engine_id, train_record_no=0, train_unit_4d=5)
    engine.record_no = 5
    train = record(TRAIN, train_id, consist_comps=[ConsistComponent(engine_id, 5, 5)])
    train.record_no = 0
    assert messages(StateValidator([engine, train])) == []
    train.data.consist_comps = []
    assert f"assigned to Train {train_id}, but not listed in its consist" in messages(StateValidator([engine, train]))


def test_pseudo_train_id_must_be_unique_even_when_validating_one_engine():
    engine = record(train_tmcc_id=100)
    trains = [record(TRAIN, address, pseudo_train_id=100) for address in (550, 660)]
    issues = messages(StateValidator([engine, *trains]), ENGINE, 12)
    assert any("multiple 4D trains use that ID: 550, 660" in m for m in issues)


def test_train_detects_duplicates_missing_members_and_unit_mismatch():
    engine = record(train_tmcc_id=4, train_unit=5)
    train = record(TRAIN, 4, consist_comps=[ConsistComponent(12, 1), ConsistComponent(12, 1), ConsistComponent(9, 3)])
    issues = messages(StateValidator([engine, train]), TRAIN, 4)
    assert any("duplicate consist member" in m for m in issues)
    assert any("references missing Engine 9" in m for m in issues)
    assert any("unit/orientation" in m for m in issues)


def test_train_checks_accessory_and_train_link_references():
    train = record(TRAIN, 4, consist_comps=[ConsistComponent(10, 0x80), ConsistComponent(11, 8)])
    issues = messages(StateValidator([train]), TRAIN)
    assert any("missing Accessory 10" in m for m in issues)
    assert any("missing Engine 11" in m for m in issues)


def test_engine_in_multiple_consists_is_reported():
    engine = record(train_tmcc_id=4)
    trains = [record(TRAIN, address, consist_comps=[ConsistComponent(12, 1)]) for address in (4, 5)]
    assert any("multiple consists" in m for m in messages(StateValidator([engine, *trains]), ENGINE))


def test_deleted_reference_is_distinct_from_missing_reference():
    engine = record(train_tmcc_id=4)
    train = record(TRAIN, 4)
    train.deleted = True
    assert any("deleted Train 4" in m for m in messages(StateValidator([engine, train])))


def test_route_expansion_detects_cycles_and_conflicting_switch_positions():
    switch = record(SWITCH, 3)
    route = record(ROUTE, 1, components=[RouteComponent(3, 0), RouteComponent(2, 3)])
    child = record(ROUTE, 2, components=[RouteComponent(3, 1), RouteComponent(1, 3)])
    issues = messages(StateValidator([switch, route, child]), ROUTE, 1)
    assert any("conflicting THRU/OUT" in m for m in issues)
    assert any("subroute cycle: 1 -> 2 -> 1" in m for m in issues)


def test_route_reports_both_missing_component_scopes():
    route = record(ROUTE, 1, components=[RouteComponent(3, 0), RouteComponent(2, 3)])
    issues = messages(StateValidator([route]))
    assert any("missing Switch 3" in m for m in issues)
    assert any("missing Route 2" in m for m in issues)


def test_list_membership_accepts_non_alphabetical_order_and_different_backward_links():
    alpha = record(SWITCH, 2, road_name="Alpha", road_name_len=5, prev_link=100, next_link=101)
    beta = record(SWITCH, 7, road_name="Beta", road_name_len=4, prev_link=100, next_link=2)
    assert messages(StateValidator([alpha, beta], sentinels={SWITCH: (101, 7)})) == []


def test_only_records_absent_from_the_actual_list_are_reported():
    first = record(SWITCH, 2, road_name="First", next_link=101)
    missing = record(SWITCH, 7, road_name="Missing", prev_link=2, next_link=101)
    validator = StateValidator([first, missing], sentinels={SWITCH: (101, 2)})
    validator.run(SWITCH)
    assert [(f.subject, f.message) for f in validator.findings] == [
        ("Switch 7", "not found in the switch linked list starting at record 100")
    ]


def test_missing_header_cannot_prove_that_an_object_is_absent():
    first = record(SWITCH, 2, road_name="First", next_link=101)
    validator = StateValidator([first])
    validator.run(SWITCH)
    assert len(validator.findings) == 1
    assert validator.findings[0].inconclusive
    assert "header (100)" in validator.findings[0].message


def test_single_object_validation_checks_reachability_without_reporting_other_missing_objects():
    first = record(ENGINE, 5, road_name="Five", next_link=74)
    selected = record(ENGINE, 74, road_name="Seventy Four", next_link=101)
    missing = record(ENGINE, 12, road_name="Twelve", next_link=101)
    validator = StateValidator([first, selected, missing], sentinels={ENGINE: (101, 5)})
    assert messages(validator, ENGINE, 74) == []
    validator = StateValidator([first, selected, missing], sentinels={ENGINE: (101, 5)})
    issues = messages(validator, ENGINE, 12)
    assert issues == ["not found in the engine linked list starting at record 100"]


def test_list_cycle_cannot_hang_validation_and_only_missing_members_are_reported():
    first = record(SWITCH, 2, road_name="First", next_link=7)
    second = record(SWITCH, 7, road_name="Second", next_link=2)
    missing = record(SWITCH, 9, road_name="Missing", next_link=101)
    validator = StateValidator([first, second, missing], sentinels={SWITCH: (101, 7)})
    assert messages(validator, SWITCH) == ["not found in the switch linked list starting at record 100"]
    assert validator.findings[0].subject == "Switch 9"
    assert messages(StateValidator([first, second], sentinels={SWITCH: (101, 7)}), SWITCH) == []


def test_missing_configuration_is_inconclusive():
    validator = StateValidator([Record(ENGINE, 12, None)])
    validator.run()
    assert len(validator.findings) == 1
    assert validator.findings[0].inconclusive


def device_config(device=PdiDevice.ASC2, address=10, mode=2):
    scope = SWITCH if device == PdiDevice.ASC2 and mode in {2, 3} else ACC
    config = create_autospec(PdiDeviceConfig, instance=True)
    config.device = device
    config.tmcc_id = address
    config.mode = mode
    config.config = SimpleNamespace(tmcc_id=address, scope=scope)
    return config


def test_lcs_missing_configuration_and_deletable_state():
    r = Record(SWITCH, 10, None, device=PdiDevice.ASC2, parent_id=10, lcs=True)
    issues = messages(StateValidator([r]))
    assert any("marked deletable" in m for m in issues)
    assert any("configuration record is missing" in m for m in issues)


@pytest.mark.parametrize("mode", [2, 3])
def test_lcs_child_ports_are_covered_by_parent_configuration(mode):
    records = [
        Record(SWITCH, address, None, deletable=False, device=PdiDevice.ASC2, parent_id=10, lcs=True)
        for address in range(10, 14)
    ]
    validator = StateValidator(records, [device_config(mode=mode)])
    validator.run()
    assert validator.run_devices() == []


def test_lcs_overlapping_coverage_and_out_of_range_span():
    r = Record(SWITCH, 11, None, deletable=False, device=PdiDevice.ASC2, parent_id=10, lcs=True)
    validator = StateValidator([r], [device_config(), device_config(address=11), device_config(address=98)])
    validator.run_devices()
    assert any("multiple LCS devices" in f.message for f in validator.findings)
    assert any("expected: within 1 - 99; found: 98 - 101" in f.message for f in validator.findings)


def test_lcs_invalid_mode_is_reported_without_building_requests():
    validator = StateValidator([], [device_config(mode=99)])
    validator.run_devices()
    assert any(
        "Invalid or unavailable mode; expected: 0, 1, 2, or 3; found: 99" in f.message for f in validator.findings
    )


def test_validation_preserves_raw_records_and_relationships():
    engine = record(train_tmcc_id=99, speed=200)
    route = record(ROUTE, 1, components=[RouteComponent(1, 3)])
    before = deepcopy([vars(engine.data), vars(route.data)])
    validator = StateValidator([engine, route])
    validator.run()
    assert vars(engine.data) == before[0]
    assert route.data is not None
    assert [(c.tmcc_id, c.flags) for c in route.data.components] == [
        (c.tmcc_id, c.flags) for c in before[1]["_components"]
    ]


def test_nonverbose_logs_issues_and_verbose_describes_undefined_fields(caplog):
    caplog.set_level("INFO")
    r = record(speed=200, smoke=255)
    StateValidator([r]).run()
    assert "Speed incorrect; expected: 0 - 199 or 255 (undefined); found: 200" in caplog.text
    assert "checked;" not in caplog.text
    assert "Smoke is undefined" not in caplog.text
    caplog.clear()
    StateValidator([r], verbose=True).run()
    assert "Smoke is undefined (255)" in caplog.text
    assert "checked;" in caplog.text


def test_placeholder_configuration_is_inconclusive_even_with_default_data():
    r = record()
    r.configured = False
    validator = StateValidator([r])
    validator.run()
    assert len(validator.findings) == 1
    assert validator.findings[0].inconclusive


def test_orphaned_store_key_and_configuration_identity_are_reported():
    r = record()
    r.store_scope = ENGINE
    r.store_address = 15
    r.data.tmcc_id = 19
    issues = messages(StateValidator([r]))
    assert any("store key Engine 15" in m for m in issues)
    assert any("Base 3 configuration identity" in m for m in issues)


def test_consist_protocol_flag_matches_engine_control_type():
    engine = record(control_type=2, train_tmcc_id=4, train_unit=1)
    train = record(TRAIN, 4, consist_comps=[ConsistComponent(12, 1)])
    assert any("protocol flag" in m for m in messages(StateValidator([engine, train]), TRAIN, 4))
    train.data.consist_comps = [ConsistComponent(12, 0x41)]
    assert not any("protocol flag" in m for m in messages(StateValidator([engine, train]), TRAIN, 4))


@pytest.mark.parametrize("device", (None, PdiDevice.ASC2))
def test_device_scope_includes_orphaned_lcs_states(device):
    r = Record(SWITCH, 10, None, device=PdiDevice.ASC2, parent_id=10, lcs=True)
    validator = StateValidator([r])
    validator.run_devices(device)
    assert any("marked deletable" in f.message for f in validator.findings)
    assert any("configuration record is missing" in f.message for f in validator.findings)


def test_invalid_name_does_not_prevent_other_object_checks():
    bad = record(SWITCH, 3, road_name=123)
    engine = record(speed=200)
    issues = messages(StateValidator([bad, engine]))
    assert any("Road name incorrect; expected: text of at most 31 characters; found: 123" in m for m in issues)
    assert any("Speed incorrect; expected: 0 - 199 or 255 (undefined); found: 200" in m for m in issues)


@pytest.mark.parametrize("scope,marker", ((ENGINE, 4), (ENGINE, 12), (ENGINE, 14), (TRAIN, 3), (TRAIN, 13)))
def test_four_digit_record_markers_are_not_rejected_as_two_digit_records(scope, marker):
    r = record(scope, 3233, record_type=marker)
    issues = messages(StateValidator([r]))
    assert not any("Record type incorrect;" in message for message in issues)


@pytest.mark.parametrize("scope,marker", ((ENGINE, 13), (TRAIN, 14), (SWITCH, 14)))
def test_record_marker_from_another_scope_is_reported(scope, marker):
    address = 3233 if scope in (ENGINE, TRAIN) else 12
    r = record(scope, address, record_type=marker)
    assert any("Record type incorrect;" in message for message in messages(StateValidator([r])))


def test_missing_pseudo_train_message_explains_membership_in_plain_language(caplog):
    engine = record(address=10, train_tmcc_id=101)
    validator = StateValidator([engine])
    validator.run(ENGINE, 10)
    assert "Engine 10: assigned to pseudo-train 101, but no matching 4D train found" in caplog.text


def test_route_record_type_message_shows_expected_and_found_values(caplog):
    route = record(ROUTE, 9, record_type=255)
    StateValidator([route]).run(ROUTE, 9)
    assert "Route 9: Record type incorrect; expected: 2; found: 255" in caplog.text


def sensor_track_records():
    parent = create_autospec(ComponentState, instance=True)
    parent.scope, parent.address = CommandScope.IRDA, 50
    parent.comp_data, parent.is_deleted = None, False
    parent.is_deletable, parent.is_lcs = False, True
    parent.synchronizer = RLock()
    accessory = create_autospec(ComponentState, instance=True)
    accessory.scope, accessory.address = ACC, 50
    accessory.comp_data, accessory.is_deleted = None, False
    accessory.is_deletable, accessory.is_lcs = False, True
    accessory.parent, accessory.parent_id = parent, 50
    accessory.synchronizer = RLock()
    return Record.capture(parent), Record.capture(accessory)


def test_sensor_track_accessory_uses_the_parent_irda_configuration():
    parent, proxy = sensor_track_records()
    assert proxy.device == PdiDevice.IRDA
    config = IrdaDeviceConfig(IrdaReq(50, PdiCommand.IRDA_RX, IrdaAction.CONFIG))
    validator = StateValidator([parent, proxy], [config])
    assert validator.run(ACC, 50) == []
    assert validator.run_devices(PdiDevice.IRDA, 50) == []


def test_sensor_track_without_irda_configuration_still_reports_the_missing_record():
    parent, proxy = sensor_track_records()
    validator = StateValidator([parent, proxy])
    validator.run(ACC, 50)
    assert [(f.subject, f.message) for f in validator.findings] == [
        ("Accessory 50", "Sensor Track configuration for IRDA 50 was not found")
    ]


def test_unnamed_engine_reports_missing_metadata_instead_of_missing_index_membership():
    unnamed = record(ENGINE, 40, prev_link=1, next_link=255, speed=200)
    validator = StateValidator([unnamed])
    issues = messages(validator, ENGINE, 40)
    assert issues == [
        "Speed incorrect; expected: 0 - 199 or 255 (undefined); found: 200",
        "Road Name and/or Road Number not set",
    ]


def test_named_member_is_found_through_an_unnamed_intermediate_node():
    unnamed = record(ENGINE, 40, next_link=74)
    named = record(ENGINE, 74, road_name="Named engine", next_link=101)
    assert messages(StateValidator([unnamed, named], sentinels={ENGINE: (101, 40)}), ENGINE, 74) == []


@pytest.mark.parametrize("stored_id", [255, 7, None])
def test_engine_membership_message_shows_raw_train_id_and_expected_containing_train(stored_id, caplog):
    engine = record(address=21, train_tmcc_id=stored_id)
    train = record(TRAIN, 20, consist_comps=[ConsistComponent(21, 1)])
    StateValidator([engine, train]).run(ENGINE, 21)
    assert (
        f"Engine 21: assigned to Train 20, but engine's Train TMCC ID is incorrect; expected: 20; found: {stored_id!r}"
        in caplog.text
    )


def test_hybrid_membership_message_expects_the_pseudo_id_in_the_engine_field(caplog):
    engine = record(address=21, train_tmcc_id=255)
    train = record(TRAIN, 550, pseudo_train_id=100, consist_comps=[ConsistComponent(21, 1)])
    train.record_no = 0
    StateValidator([engine, train]).run(ENGINE, 21)
    assert (
        "Engine 21: assigned to Train 550, but engine's Train TMCC ID is incorrect; expected: 100; found: 255"
        in caplog.text
    )


def test_four_digit_membership_message_compares_record_numbers_including_zero(caplog):
    engine = record(address=3233, train_tmcc_id=20, train_record_no=65535)
    engine.record_no = 7
    train = record(TRAIN, 550, consist_comps=[ConsistComponent(3233, 1, 7)])
    train.record_no = 0
    StateValidator([engine, train]).run(ENGINE, 3233)
    assert (
        "Engine 3233: assigned to Train 550, but engine's Train record number is incorrect; expected: 0; found: 65535"
        in caplog.text
    )


def test_matching_but_ambiguous_assignment_does_not_claim_that_a_different_value_is_expected(caplog):
    engine = record(address=21, train_tmcc_id=100)
    owner = record(TRAIN, 550, pseudo_train_id=100, consist_comps=[ConsistComponent(21, 1)])
    other = record(TRAIN, 660, pseudo_train_id=100)
    StateValidator([engine, owner, other]).run(ENGINE, 21)
    assert (
        "Engine 21: assigned to Train 550, but engine's Train TMCC ID is 100 and does not resolve to that train"
        in caplog.text
    )
    assert "is 100; expected 100" not in caplog.text


@pytest.mark.parametrize("engine_id", [74, 76])
@pytest.mark.parametrize("stored_id", [0, 99, 128])
def test_invalid_train_id_message_shows_the_two_digit_range_and_stored_value(engine_id, stored_id, caplog):
    engine = record(address=engine_id, train_tmcc_id=stored_id)
    StateValidator([engine]).run(ENGINE, engine_id)
    assert f"Engine {engine_id}: Invalid Train TMCC ID; expected: 1 - 98 or 255; found: {stored_id}" in caplog.text


@pytest.mark.parametrize("train_id", [1, 98])
def test_two_digit_train_assignment_accepts_both_valid_range_boundaries(train_id):
    engine = record(address=74, train_tmcc_id=train_id)
    train = record(TRAIN, train_id)
    validator = StateValidator([engine, train])
    assert validator.assigned_train(engine) is train
    assert validator.findings == []


@pytest.mark.parametrize("pseudo_id", [100, 127])
def test_train_id_range_message_does_not_reject_valid_hybrid_pseudo_ids(pseudo_id):
    engine = record(address=74, train_tmcc_id=pseudo_id)
    train = record(TRAIN, 550, pseudo_train_id=pseudo_id)
    validator = StateValidator([engine, train])
    assert validator.assigned_train(engine) is train
    assert validator.findings == []


@pytest.mark.parametrize(
    "train_id,engine_id,stored_id", [(20, 21, 255), (41, 41, 255), (41, 42, 255), (20, 21, 7), (20, 21, None)]
)
def test_train_membership_warning_shows_stored_and_expected_train_ids_for_each_engine(
    train_id, engine_id, stored_id, caplog
):
    engine = record(address=engine_id, train_tmcc_id=stored_id)
    train = record(TRAIN, train_id, consist_comps=[ConsistComponent(engine_id, 1)])
    StateValidator([engine, train]).run(TRAIN, train_id)
    assert (
        f"Train {train_id}: Engine {engine_id}'s Train TMCC ID is incorrect; expected: {train_id}; found: {stored_id!r}"
        in caplog.text
    )


def test_train_membership_warning_uses_a_hybrid_pseudo_id(caplog):
    engine = record(address=21, train_tmcc_id=255)
    train = record(TRAIN, 550, pseudo_train_id=100, consist_comps=[ConsistComponent(21, 1)])
    train.record_no = 0
    StateValidator([engine, train]).run(TRAIN, 550)
    assert "Train 550: Engine 21's Train TMCC ID is incorrect; expected: 100; found: 255" in caplog.text


def test_train_membership_warning_uses_the_four_digit_record_reference(caplog):
    engine = record(address=3233, train_record_no=65535)
    engine.record_no = 7
    train = record(TRAIN, 550, consist_comps=[ConsistComponent(3233, 1, 7)])
    train.record_no = 0
    StateValidator([engine, train]).run(TRAIN, 550)
    assert "Train 550: Engine 3233's Train record number is incorrect; expected: 0; found: 65535" in caplog.text


def test_train_membership_warning_does_not_describe_matching_ambiguous_bytes_as_a_different_expected_value(caplog):
    engine = record(address=21, train_tmcc_id=100)
    owner = record(TRAIN, 550, pseudo_train_id=100, consist_comps=[ConsistComponent(21, 1)])
    other = record(TRAIN, 660, pseudo_train_id=100)
    StateValidator([engine, owner, other]).run(TRAIN, 550)
    assert "Train 550: Engine 21's Train TMCC ID is 100 and does not resolve to this train" in caplog.text
    assert "is 100; expected: 100" not in caplog.text


@pytest.mark.parametrize(
    "field,value,expected",
    [
        ("pseudo_train_id", 99, "Invalid Pseudo-train ID; expected: 100 - 127 or 255; found: 99"),
        ("road_name_len", 32, "Road name length incorrect; expected: 0 - 31 or 255 (undefined); found: 32"),
        ("train_brake", 16, "Train brake incorrect; expected: 0 - 15 or 255 (undefined); found: 16"),
        ("fuel_level", 256, "Fuel level incorrect; expected: 0 - 255; found: 256"),
    ],
)
def test_invalid_fields_use_readable_names_and_expected_then_found(field, value, expected):
    train = record(TRAIN, 550, consist_comps=[ConsistComponent(12, 1)], **{field: value})
    assert expected in messages(StateValidator([train]), TRAIN, 550)


@pytest.mark.parametrize(
    "component,expected",
    [
        (RouteComponent(0, 0), "Route 9 component TMCC ID incorrect; expected: 1 - 99; found: 0"),
        (RouteComponent(2, 255), "Route 9 component flags incorrect; expected: 0 - 254; found: 255"),
    ],
)
def test_invalid_route_components_include_expected_and_found_values(component, expected):
    route = record(ROUTE, 9, components=[component])
    assert expected in messages(StateValidator([route]), ROUTE, 9)


def test_repeated_errors_remain_in_current_target_findings_without_duplicate_logging(caplog):
    state = Record(SWITCH, 10, None, device=PdiDevice.ASC2, parent_id=10, lcs=True)
    validator = StateValidator([state])
    validator.run(SWITCH)
    previous = list(validator.findings)
    caplog.clear()
    validator.run_devices(PdiDevice.ASC2)
    assert validator.last_findings == previous
    assert validator.findings == previous
    assert not caplog.records
