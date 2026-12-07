from pathlib import Path

import pytest

from auto_origin.cleaning import data_signatures
from auto_origin.core import Measurement
from auto_origin.electrical import ElectricalSettings, preprocess
from auto_origin.selection import (
    SegmentSelection,
    require_review,
    review_groups,
    segment_key,
)


def sample(name, fields, temperature=2):
    return Measurement(
        Path(name),
        [
            "Temperature (K)",
            "Field (Oe)",
            "Resistance Ch1 (Ohms)",
            "Resistance Ch2 (Ohms)",
        ],
        [[str(temperature), str(b), "1", "2"] for b in fields],
        "utf-8",
        None,
    )


def test_interrupted_overlap_requires_explicit_decisions():
    data = [
        sample("first.dat", [90000, 70000, 50000, 30000, 10000]),
        sample("restart.dat", [50000, 30000, 0, -30000, -90000]),
    ]
    plan = preprocess(data)
    assert len(review_groups(plan)) == 1
    with pytest.raises(ValueError, match="审核"):
        require_review(data, plan, None)
    decisions = {segment_key(s): i == 1 for i, s in enumerate(plan.segments)}
    selection = SegmentSelection(data_signatures(data), plan.settings, decisions)
    selected = require_review(data, plan, selection)
    assert [s.source for s in selected.segments] == [1]
    assert len(selected.data[0].rows) == 5  # Raw acquisition is retained.
    assert selected.segments[0].start == 0
    selection.decisions[segment_key(plan.segments[0])] = True
    assert len(require_review(data, plan, selection).segments) == 2  # No merge.


def test_stale_and_incomplete_decisions_rejected():
    data = [sample("a.dat", [-100, -50, 0, 50, 100])]
    plan = preprocess(data)
    selection = SegmentSelection(data_signatures(data), plan.settings, {})
    with pytest.raises(ValueError):
        require_review(data, plan, selection)
    selection.decisions = {segment_key(plan.segments[0]): True}
    with pytest.raises(ValueError):
        require_review(
            data,
            preprocess(data, ElectricalSettings(temperature_tolerance_k=0.2)),
            selection,
        )
    data[0].rows[0][2] = "3"
    with pytest.raises(ValueError):
        require_review(data, plan, selection)


def test_multiple_rt_runs_review_together():
    data = [sample("a.dat", [0] * 5), sample("b.dat", [0] * 5)]
    for item in data:
        for i, row in enumerate(item.rows):
            row[0] = str(300 - i * 50)
    plan = preprocess(data)
    assert len(next(iter(review_groups(plan).values()))) == 2
    with pytest.raises(ValueError):
        require_review(data, plan, None)


def test_selective_kinds_ignore_unselected_duplicates_and_filter_segments():
    rt_a = sample("rt_a.dat", [0] * 5)
    rt_b = sample("rt_b.dat", [0] * 5)
    for item in (rt_a, rt_b):
        for i, row in enumerate(item.rows):
            row[0] = str(300 - i * 50)
    field_one = sample("field.dat", [90000, 45000, 0, -45000, -90000])
    mixed_dup_rt = [rt_a, rt_b, field_one]
    plan_rt_dup = preprocess(mixed_dup_rt)
    assert list(review_groups(plan_rt_dup, kinds={"Field"})) == ["2 K 扫场"]
    field_plan = require_review(mixed_dup_rt, plan_rt_dup, None, kinds={"Field"})
    assert [(s.kind, s.source) for s in field_plan.segments] == [("Field", 2)]

    field_two = sample("field2.dat", [-90000, -45000, 0, 45000, 90000])
    mixed_dup_field = [rt_a, field_one, field_two]
    plan_field_dup = preprocess(mixed_dup_field)
    assert list(review_groups(plan_field_dup, kinds={"RT"})) == ["RT（检查温区是否重复）"]
    rt_plan = require_review(mixed_dup_field, plan_field_dup, None, kinds={"RT"})
    assert [(s.kind, s.source) for s in rt_plan.segments] == [("RT", 0)]

    # Partial review for Field validates for Field, rejects unreviewed RT if RT is added.
    field_decisions = {
        segment_key(s): s.source == 1
        for s in plan_field_dup.segments
        if s.kind == "Field"
    }
    partial = SegmentSelection(
        data_signatures(mixed_dup_field), plan_field_dup.settings, field_decisions
    )
    kept_field = require_review(
        mixed_dup_field, plan_field_dup, partial, kinds={"Field"}
    )
    assert [(s.kind, s.source) for s in kept_field.segments] == [("Field", 1)]
    with pytest.raises(ValueError, match="尚未审核"):
        require_review(mixed_dup_field, plan_field_dup, partial, kinds={"RT", "Field"})

    # Full review remains valid when narrowing to a single kind.
    full = SegmentSelection(
        data_signatures(mixed_dup_field),
        plan_field_dup.settings,
        {segment_key(s): True for s in plan_field_dup.segments},
    )
    assert [
        s.kind
        for s in require_review(mixed_dup_field, plan_field_dup, full, kinds={"RT"}).segments
    ] == ["RT"]


def _run_selection_dialog_check():
    import tkinter as tk

    from auto_origin.selection_gui import SelectionDialog

    ch2_a = Measurement(
        Path("hall_a.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch2 (Ohms)"],
        [
            *[
                [str(300 - i * 50), "0", str(0.1 * i)]
                for i in range(5)
            ],
            *[
                ["2", str(b), str(0.01 * i)]
                for i, b in enumerate([90000, 45000, 0, -45000, -90000], 1)
            ],
        ],
        "utf-8",
        None,
    )
    ch2_b = Measurement(
        Path("hall_b.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch2 (Ohms)"],
        [
            ["2", str(b), str(0.02 * i)]
            for i, b in enumerate([-90000, -45000, 0, 45000, 90000], 1)
        ],
        "utf-8",
        None,
    )
    data = [ch2_a, ch2_b]
    plan = preprocess(data)
    root = tk.Tk()
    root.withdraw()
    try:
        dialog = SelectionDialog(
            root,
            plan,
            kinds={"Field"},
            channels=("Resistance Ch2 (Ohms)",),
        )
        dialog.window.withdraw()
        assert list(dialog.groups) == ["2 K 扫场"]
        assert dialog.channel.get() == "Resistance Ch2 (Ohms)"
        dialog.table.selection_set("0")
        dialog.decide(True)
        dialog.table.selection_set("1")
        dialog.decide(False)
        dialog.apply()
        assert dialog.result is not None
        selected = require_review(data, plan, dialog.result, kinds={"Field"})
        assert [(s.kind, s.source) for s in selected.segments] == [("Field", 0)]

        reopened = SelectionDialog(
            root,
            plan,
            dialog.result,
            kinds={"RT", "Field"},
            channels=("Resistance Ch2 (Ohms)",),
        )
        reopened.window.withdraw()
        assert set(reopened.groups) == {"RT（检查温区是否重复）", "2 K 扫场"}
        reopened.apply()
        assert reopened.result is not None
        both = require_review(data, plan, reopened.result, kinds={"RT", "Field"})
        assert [(s.kind, s.source) for s in both.segments] == [
            ("RT", 0),
            ("Field", 0),
        ]
    finally:
        root.destroy()


def test_selection_dialog_ch2_only_and_preserved_decisions():
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            "from tests.test_selection import _run_selection_dialog_check; _run_selection_dialog_check()",
        ],
        check=True,
    )
