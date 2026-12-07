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
