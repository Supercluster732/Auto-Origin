import math

import pytest

from auto_origin.hall import HallSettings, fit_slope, physical_columns, split_branches


def test_extrapolation_counts_follow_measured_channel_and_mirrored_partner():
    from auto_origin.field_coverage import FieldRange, field_legend
    from auto_origin.hall import HallInput

    grid = [i / 200 for i in range(-1800, 1801)]
    down = ([12000, 10000, 0, -20000], [math.nan, 1, 1, 1])
    up = ([-15000, 0, 12000], [1, 1, 1])
    single = HallInput("s", 2, "", down, ([], []), "")
    (support,) = single.field_support
    assert support == FieldRange(-1, 1)
    assert support.count_outside(grid) == 3200
    with pytest.raises(ValueError, match="80000 Oe"):
        single.validate_grid(HallSettings())
    assert support.count_outside([-1, 0, 1]) == 0
    both = HallInput("b", 2, "", down, up, "")
    assert both.field_support == (FieldRange(-1, 1.2), FieldRange(-1.2, 1))
    with pytest.raises(ValueError, match="1000 Oe"):
        both.validate_grid(HallSettings(start_oe=-11000, end_oe=11000))
    assert "[-1, 1] T" in field_legend([("2K", support)])
    assert "外推" not in field_legend([("2K", None)])


def test_split_at_turn_not_equal_row_halves_and_preserve_missing():
    x = [100, 100.1, 80, 60, 30, 0, -30, -60, -100, -99.9, -70, -20, 40, 100]
    y = [float(i) for i in range(len(x))]
    y[1] = math.nan
    down, up = split_branches(x, y)
    assert down[0] == x[:9]
    assert up[0] == x[8:]
    assert math.isnan(down[1][1])
    assert len(down[0]) + len(up[0]) == len(x) + 1


def test_one_direction_does_not_manufacture_return_sweep():
    x = [100, 70, 40, 0, -40, -70, -100]
    down, up = split_branches(x, x)
    assert down[0] == x
    assert up == ([], [])


def test_single_measurement_layout_is_always_ab_descending_cd_ascending():
    from auto_origin.hall import HallInput

    item = HallInput(
        "single", 30, "source", ([], []), ([100, 0, -100], [3, 2, 1]), "single"
    )
    ab, cd = item.layout_branches()
    assert ab[0] == [-100, 0, 100]
    assert cd[0] == [100, 0, -100]


def test_two_way_measurement_layout_is_direction_normalized():
    from auto_origin.hall import HallInput

    item = HallInput(
        "two-way",
        2,
        "source",
        ([100, 0, -100], [1, 2, 3]),
        ([-100, 0, 100], [4, 5, 6]),
        "two-way",
    )
    ab, cd = item.layout_branches()
    assert ab[0] == [100, 0, -100]
    assert cd[0] == [-100, 0, 100]


def test_cross_branch_antisymmetry_cancels_even_signal_retains_hysteresis():
    b = [-10, 0, 10]
    columns = [[] for _ in range(26)]
    columns[8] = columns[10] = [x * 10000 for x in b]
    columns[9] = [2 * x + 17 + 3 for x in b]
    columns[11] = [2 * x + 17 - 3 for x in b]
    columns[13] = list(reversed(columns[9]))
    columns[15] = list(reversed(columns[11]))
    settings = HallSettings(thickness_mm=0.2, slope=40000)
    physical_columns(columns, settings, False)
    assert columns[18] == [-23, -3, 17]
    assert columns[23] == [-17, 3, 23]
    assert columns[19] == [-460000, -60000, 340000]
    assert columns[20] == [-60000] * 3
    assert columns[25] == [60000] * 3


def test_single_branch_layout_and_unit_conversion():
    columns = [[] for _ in range(26)]
    columns[8] = [-90000, 0, 90000]
    columns[9] = [0.001, 0.002, 0.003]
    columns[13] = list(reversed(columns[9]))
    physical_columns(columns, HallSettings(thickness_mm=0.2, slope=0), True)
    assert columns[19] == pytest.approx([-20, 0, 20])
    assert columns[22:26] == [[], [], [], []]


def test_high_field_fit_independent_intercepts_and_equal_segment_weights():
    from auto_origin.hall import fit_high_field_segments

    b = [-9, -8, -7, 7, 7.5, 8, 8.5, 9]
    curves = [
        [(2 * x - 100) if x < 0 else (4 * x + 30) for x in b],
        [(6 * x - 8) if x < 0 else (8 * x + 200) for x in b],
    ]
    fits = fit_high_field_segments(b, curves, 7, 9)
    assert [f["slope"] for f in fits] == pytest.approx([2, 4, 6, 8])
    assert [f["intercept"] for f in fits] == pytest.approx([-100, 30, -8, 200])
    assert fit_slope(b, curves, 7, 9) == pytest.approx(5)
    assert fit_slope(b, [curves[0]], 7, 9) == pytest.approx(3)


def test_saturated_anomalous_offset_does_not_bias_slope():
    b = [-9, -8, -7, 7, 8, 9]
    curve = [0.02 * x + (0.1 if x > 0 else -0.1) for x in b]
    slope = fit_slope(b, [curve], 7, 9)
    assert slope == pytest.approx(0.02)
    assert [y - slope * x for x, y in zip(b, curve)] == pytest.approx(
        [-0.1] * 3 + [0.1] * 3
    )


def test_degenerate_fit_rejected():
    with pytest.raises(ValueError, match="不同"):
        fit_slope([-8] * 3 + [8] * 3, [[1] * 6], 7, 9)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"span": 0},
        {"points": 2},
        {"start_oe": -80000},
        {"thickness_mm": -1},
        {"slope": math.inf},
        {"slope_mode": "fit", "fit_min_t": 10},
    ],
)
def test_invalid_settings_rejected(kwargs):
    values = {"thickness_mm": 0.2, "slope": 0, **kwargs}
    with pytest.raises(ValueError):
        HallSettings(**values).validate()


def test_preview_can_omit_geometry_but_export_cannot():
    HallSettings().validate(preview=True)
    with pytest.raises(ValueError, match="厚度"):
        HallSettings().validate()
    with pytest.raises(ValueError, match="斜率"):
        HallSettings(thickness_mm=0.2).validate()


def test_hall_fit_uses_common_measured_support():
    from dataclasses import replace

    from auto_origin.hall import HallInput, measured_fit_settings

    fields = [-10000, -8000, -6000, -4000, 4000, 6000, 8000, 10000]
    item = HallInput("a", 2, "", ([], []), (fields, [1] * len(fields)), "")
    config = HallSettings(slope_mode="fit")
    with pytest.raises(ValueError, match="实测"):
        measured_fit_settings(item, config)
    assert measured_fit_settings(item, replace(config, fit_min_t=0.4)).fit_max_t == 1
