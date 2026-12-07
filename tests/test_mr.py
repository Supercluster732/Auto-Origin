import math
from pathlib import Path

import pytest

from auto_origin.core import Measurement
from auto_origin.electrical import preprocess
from auto_origin.mr import MRSettings, physical_columns, prepare_mr, zero_formula


def columns(grid, down, up=None):
    result = [[] for _ in range(26)]
    result[8] = result[10] = grid
    result[9] = down
    result[11] = up if up is not None else list(reversed(down))
    result[13] = list(reversed(result[9]))
    result[15] = list(reversed(result[11]))
    return result


def test_cross_symmetry_removes_odd_pickup_and_preserves_branch_difference():
    grid = [-10000, 0, 10000]
    b = [-1, 0, 1]
    data = columns(
        grid,
        [11 + 2 * x * x + 3 * x for x in b],
        [11 + 2 * x * x + 5 * x for x in b],
    )
    settings = MRSettings(thickness_mm=0.2, width_mm=1, length_mm=2)
    details = physical_columns(data, settings, False)
    assert data[18] == [12, 11, 14]
    assert data[23] == [14, 11, 12]
    assert data[19] == [120000, 110000, 140000]
    assert data[20] == pytest.approx([100 / 11, 0, 300 / 11])
    assert data[25] == pytest.approx([300 / 11, 0, 100 / 11])
    assert details["zero_resistance"] == [11, 11]


def test_single_scan_is_even_and_has_only_one_output_group():
    data = columns([-10000, 0, 10000], [9, 10, 15])
    physical_columns(data, MRSettings(thickness_mm=0.2, width_mm=1, length_mm=2), True)
    assert data[18] == [12, 10, 12]
    assert data[20] == [20, 0, 20]
    assert data[22:26] == [[], [], [], []]


def test_even_grid_uses_interpolated_zero_instead_of_a_nearby_nonzero_field():
    data = columns([-3, -1, 1, 3], [15, 11, 13, 17])
    details = physical_columns(data, MRSettings(points=4), True)
    assert details["zero_rows"] == (1, 2, 0.5)
    assert data[20] == pytest.approx([100 / 3, 0, 0, 100 / 3])
    assert zero_formula("T", details["zero_rows"]) == "(col(T)[2]*0.5+col(T)[3]*0.5)"


def test_zero_reference_formula_follows_point_count_not_fixed_row_1801():
    data = columns([-2, -1, 0, 1, 2], [11, 10, 9, 10, 11])
    details = physical_columns(data, MRSettings(points=5), True)
    assert zero_formula("T", details["zero_rows"]) == "col(T)[3]"
    assert data[20][2] == 0


def test_mr_percent_preview_does_not_require_sample_geometry():
    settings = MRSettings()
    settings.validate(preview=True)
    data = columns([-1, 0, 1], [11, 10, 11])
    physical_columns(data, settings, True)
    assert all(math.isnan(v) for v in data[19])
    assert data[20] == [10, 0, 10]
    with pytest.raises(ValueError, match="厚度"):
        settings.validate()


@pytest.mark.parametrize("value", [0, math.nan])
def test_zero_or_missing_zero_field_resistance_is_rejected(value):
    data = columns([-1, 0, 1], [11, value, 11])
    with pytest.raises(ValueError, match="零场电阻"):
        physical_columns(data, MRSettings(), True)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"span": 0},
        {"points": 2},
        {"start_oe": -80000},
        {"width_mm": -1},
        {"length_mm": math.inf},
        {"thickness_mm": 0},
    ],
)
def test_invalid_parameters_fail_before_origin(kwargs):
    settings = MRSettings(
        **{"thickness_mm": 0.2, "width_mm": 1, "length_mm": 2, **kwargs}
    )
    with pytest.raises(ValueError):
        settings.validate()


def test_mr_uses_ch1_and_keeps_missing_values_and_true_turning_point():
    fields = [100, 70, 40, 0, -40, -70, -100, -50, 0, 50, 100]
    item = Measurement(
        Path("1.dat"),
        [
            "Temperature (K)",
            "Field (Oe)",
            "Resistance Ch1 (Ohms)",
            "Resistance Ch2 (Ohms)",
        ],
        [
            ["2", str(x), "" if i == 1 else str(i + 10), "999"]
            for i, x in enumerate(fields)
        ],
        "utf-8",
        None,
    )
    sweep = prepare_mr(preprocess([item]))[0]
    assert sweep.down[0] == fields[:7]
    assert sweep.up[0] == fields[6:]
    assert math.isnan(sweep.down[1][1])
    assert sweep.up[1] == [16, 17, 18, 19, 20]
    assert "对称化" in sweep.note
