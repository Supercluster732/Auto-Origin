import copy
import math

import pytest

from auto_origin.cleaning import CleaningEditor, CleaningPlan, apply_cleaning
from auto_origin.core import calculate_sample, read_dat
from auto_origin.magnetic_cleaning import MagneticCleaningPlan
from auto_origin.magnetism import calculate_columns, select_magnetic
from auto_origin.mt import calculate_mt_columns


@pytest.mark.parametrize(
    "path,calculate,moment_col",
    [
        ("M-H-2K.dat", calculate_columns, 2),
        ("mt/ZFC-500Oe.dat", calculate_mt_columns, 1),
    ],
)
def test_only_explicit_moment_exclusions_propagate(path, calculate, moment_col, magnetic_dir):
    data = [read_dat(magnetic_dir / path)]
    original = copy.deepcopy(data)
    editor = CleaningEditor(data, plan_type=MagneticCleaningPlan)
    assert editor.plan().excluded == {}
    editor.mark(0, [0], ("Moment (emu)",), "人工确认")
    plan = editor.plan()
    cleaned = apply_cleaning(data, plan)
    sample = calculate_sample("Fe2O3", "10", "mg")
    selection = select_magnetic(sample, "Fe")
    columns = calculate(cleaned[0], sample, selection)
    baseline = calculate(data[0], sample, selection)
    assert data == original
    assert len(cleaned[0].rows) == len(data[0].rows)
    for col in range(moment_col):
        assert columns[col] == baseline[col]
    for col in range(moment_col, len(columns)):
        assert math.isnan(columns[col][0])
        assert columns[col][1:] == pytest.approx(baseline[col][1:], nan_ok=True)
    editor.undo()
    assert editor.plan().excluded == {}
    editor.redo()
    assert editor.plan().excluded == plan.excluded
    editor.mark(0, [0], ("Moment (emu)",), restore=True)
    assert editor.plan().excluded == {}
    assert plan.excluded  # Applied plan is unchanged by subsequent draft edits.


def test_record_roundtrip_rejects_electrical_and_changed_data(magnetic_dir):
    data = [read_dat(magnetic_dir / "M-H-2K.dat")]
    editor = CleaningEditor(data, plan_type=MagneticCleaningPlan)
    editor.mark(0, [0], ("Moment (emu)",), "尖峰")
    document = editor.plan().to_document(data)
    assert document["excluded"][0]["data_row"] == 1
    assert (
        MagneticCleaningPlan.from_document(document, data).excluded == editor.excluded
    )
    with pytest.raises(ValueError):
        CleaningPlan.from_document(document, data)
    data[0].rows[0][0] = "changed"
    with pytest.raises(ValueError):
        MagneticCleaningPlan.from_document(document, data)
