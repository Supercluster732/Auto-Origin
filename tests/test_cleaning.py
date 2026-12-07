import copy
import json
import math
from pathlib import Path

import pytest

from auto_origin.cleaning import (
    CHANNELS,
    CleaningEditor,
    CleaningPlan,
    apply_cleaning,
    parse_row_selection,
)
from auto_origin.core import Measurement
from auto_origin.electrical import preprocess
from auto_origin.hall import prepare_hall
from auto_origin.mr import prepare_mr


def sample():
    return Measurement(
        Path("test.dat"),
        ["Temperature (K)", "Field (Oe)", *CHANNELS],
        [
            ["2", str(x), str(10 + i), str(0.01 * i)]
            for i, x in enumerate(
                [
                    100,
                    80,
                    60,
                    40,
                    20,
                    0,
                    -20,
                    -40,
                    -60,
                    -80,
                    -100,
                    -80,
                    -60,
                    -40,
                    -20,
                    0,
                    20,
                    40,
                    60,
                    80,
                    100,
                ]
            )
        ],
        "utf-8",
        None,
    )


def test_masking_does_not_delete_other_channel_coordinates_or_source():
    item = sample()
    original = copy.deepcopy(item)
    editor = CleaningEditor([item])
    editor.mark(0, [2, 10], (CHANNELS[0],), "spike")
    cleaned = apply_cleaning([item], editor.plan())
    assert item == original
    assert len(cleaned[0].rows) == len(item.rows)
    assert cleaned[0].rows[2] == ["2", "60", "", "0.02"]
    assert cleaned[0].rows[10][:2] == ["2", "-100"]
    plan = preprocess(cleaned)
    assert plan.segments == preprocess([item]).segments
    hall, mr = prepare_hall(plan)[0], prepare_mr(plan)[0]
    assert hall.down[1][2] == 0.02
    assert math.isnan(mr.down[1][2])
    assert mr.down[0][-1] == mr.up[0][0] == -100


def test_draft_cancel_undo_redo_and_channel_specific_restore():
    data = [sample()]
    editor = CleaningEditor(data)
    editor.mark(0, [3], CHANNELS, "contact")
    applied = editor.plan()
    draft = CleaningEditor(data, applied)
    draft.mark(0, [3], (CHANNELS[0],), restore=True)
    assert set(applied.excluded) == {(0, 3, c) for c in CHANNELS}
    assert set(draft.excluded) == {(0, 3, CHANNELS[1])}
    draft.undo()
    assert draft.excluded == applied.excluded
    draft.redo()
    assert len(draft.excluded) == 1
    draft.mark(0, [4], (CHANNELS[1],), "spike")
    assert not draft.redo_stack


def test_saved_records_roundtrip_and_reject_changed_data_or_file_order():
    first = sample()
    second = copy.deepcopy(first)
    second.rows[0][2] = "55"
    data = [first, second]
    editor = CleaningEditor(data)
    editor.mark(1, [2], (CHANNELS[1],), "manual")
    document = json.loads(json.dumps(editor.plan().to_document(data)))
    assert document["excluded"][0]["source"] == 2
    assert document["excluded"][0]["data_row"] == 3
    loaded = CleaningPlan.from_document(document, data)
    assert loaded.excluded == editor.excluded
    with pytest.raises(ValueError, match="不匹配"):
        CleaningPlan.from_document(document, list(reversed(data)))
    first.rows[0][2] = "changed"
    with pytest.raises(ValueError, match="不一致"):
        apply_cleaning(data, loaded)


def test_only_explicit_finite_cells_are_marked_and_empty_reason_survives_undo():
    item = sample()
    item.rows[0][2] = ""
    item.rows[1][2] = "nan"
    editor = CleaningEditor([item])
    assert editor.excluded == {}
    assert editor.mark(0, [0, 1, 2], (CHANNELS[0],)) == 1
    assert editor.excluded == {(0, 2, CHANNELS[0]): ""}
    editor.undo()
    assert editor.excluded == {}
    editor.redo()
    assert editor.excluded == {(0, 2, CHANNELS[0]): ""}


@pytest.mark.parametrize("text", ["0", "22", "5-3", "1-999999999", "a", "1-2-3"])
def test_invalid_row_ranges_rejected_before_allocating(text):
    with pytest.raises(ValueError):
        parse_row_selection(text, 21)


def test_row_numbers_are_original_one_based_and_duplicates_collapse():
    assert parse_row_selection("1,3-5，5", 21) == {0, 2, 3, 4}


def test_excluded_channel_with_too_few_points_cannot_silently_analyze():
    item = sample()
    editor = CleaningEditor([item])
    editor.mark(0, range(9), (CHANNELS[1],), "bad")
    with pytest.raises(ValueError, match="5 个有效"):
        prepare_hall(preprocess(apply_cleaning([item], editor.plan())))
