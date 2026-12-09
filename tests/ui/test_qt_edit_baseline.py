"""Record conflict comparisons exclude operating feedback and protect captured drafts."""

import pytest

from pytrain_ui.qt.edit_baseline import CONFLICT_MESSAGE, REPLACED_MESSAGE, EditBaseline, EditConflict


def test_metadata_changes_are_field_specific_and_operating_feedback_is_ignored():
    record = object()
    baseline = EditBaseline(record, {"name": "Original", "number": "0012"})
    assert baseline.conflicts(record, {"name": "Original", "number": "0012", "speed": 42, "smoke": 3}) == {}
    assert baseline.conflicts(record, {"name": "Changed", "number": "0012"}) == {"name": True}
    assert baseline.values == {"name": "Original", "number": "0012"}
    assert baseline.conflicts(record, {"name": "Original", "number": "0012"}) == {}


@pytest.mark.parametrize("replacement", [None, object()])
def test_replacement_or_deletion_rejects_an_identical_record(replacement):
    baseline = EditBaseline(object(), {"name": "Original", "number": "0012"})
    assert baseline.conflicts(replacement, dict(baseline.values)) == {"name": True, "number": True, "record": True}
    with pytest.raises(EditConflict, match=REPLACED_MESSAGE):
        baseline.require_current(replacement, dict(baseline.values))


def test_worker_snapshot_does_not_follow_later_editor_changes():
    record = object()
    baseline = EditBaseline(record, {"name": "Original"})
    worker = baseline.snapshot()
    baseline.accept({"name": "My change"})
    assert worker.record is record and not worker.pending
    with pytest.raises(EditConflict, match=CONFLICT_MESSAGE):
        worker.require_current(record, {"name": "Another operator"})


def test_own_delayed_and_intermediate_echoes_do_not_conflict():
    record = object()
    baseline = EditBaseline(record, {"name": "Original"})
    baseline.accept({"name": "First"})
    baseline.accept({"name": "Second"})
    for value in ("Original", "First", "Original"):
        assert baseline.conflicts(record, {"name": value}) == {}
    assert baseline.conflicts(record, {"name": "Other operator"}) == {"name": True}
    assert baseline.conflicts(record, {"name": "Second"}) == {}
    assert baseline.values == {"name": "Second"} and baseline.pending == {}


@pytest.mark.parametrize("changed", [((2, 0), (1, 1)), ((1, 1), (2, 0)), ((1, 0),), ((1, 0), (2, 2))])
def test_route_definition_compares_order_target_action_and_orientation(changed):
    record = object()
    baseline = EditBaseline(record, {"components": ((1, 0), (2, 1))})
    assert baseline.conflicts(record, {"components": changed}) == {"components": True}
    assert baseline.conflicts(record, {"components": ((1, 0), (2, 1)), "aligned": True}) == {}


def test_intentional_creation_can_adopt_only_its_own_created_record():
    record = object()
    baseline = EditBaseline(None, {"name": ""})
    baseline.require_current(None, {"name": ""})
    baseline.accept({"name": "Created"}, created_record=record)
    assert baseline.conflicts(record, {"name": "Created"}) == {}
    assert baseline.conflicts(object(), {"name": "Created"}) == {"name": True, "record": True}


@pytest.mark.parametrize("saved", ["", "0", "0000"])
def test_zero_number_and_empty_wire_readback_are_the_same_edit(saved):
    record = object()
    baseline = EditBaseline(record, {"number": "0008"})
    baseline.accept({"number": saved})
    assert baseline.conflicts(record, {"number": "0008"}) == {}
    assert baseline.conflicts(record, {"number": ""}) == {}
    assert baseline.values == {"number": ""} and not baseline.pending
    assert baseline.conflicts(record, {"number": "0000"}) == {}
