import math

import pytest

from auto_origin.cleaning import CleaningEditor, apply_cleaning
from auto_origin.thermal import (
    ThermalCleaningPlan,
    ThermalSettings,
    background,
    discover_thermal,
    interpolate,
    load_thermal,
    pair_thermal,
    process_thermal,
    thermal_formulas,
    thermal_name,
)


def data_pair(tmp_path, direction, temp=10):
    main = tmp_path / f"{temp}K_{direction}"
    raw = tmp_path / f"{temp}K_{direction}{temp}K raw data"
    fields = [-100, 0, 100] if direction == "n9_9" else [100, 0, -100]
    main.write_text(
        "Field\tdT\tdV mean\tdN mean\tPower\tTemperatu\n"
        + "\n".join(f"{b}\t3\t5\t{b / 100 + 1}\t0.002\t{temp}" for b in fields)
    )
    raw.write_text(
        "Field\tdT\tdV\tdN\tCurrent\tSource V\tPPMS T\tdT mean\tdV mean\tdN mean\n-100\t1\t1\t1\t0\t0\t10\t1\t1\t1\n-100\t1\t1\t1\t0\t0\t10\t1\t1\t1\n-100\t1\t1\t1\t1\t0\t10\t99\t99\t99"
    )
    return [main, raw]


@pytest.mark.parametrize(
    "name,raw",
    [
        ("10K_n9_9", False),
        ("10K_n9_910K raw data", True),
        ("300K_0_n9T300K raw data", True),
        ("10K_n9-9rawdata", True),
    ],
)
def test_names(name, raw):
    result = thermal_name(name)
    assert result["raw"] is raw
    assert (
        result["b"] == "9" if "n9_9" in name or "n9-9" in name else result["b"] == "n9"
    )


@pytest.mark.parametrize(
    "suffix",
    [
        "Actual parameter",
        "Mean parameter",
        "No background parameter",
        "10K raw dataself define parameter",
        ".opju",
    ],
)
def test_exclude_parameters(suffix):
    assert thermal_name("10K_n9_9" + suffix) is None


def test_discovery_pairing_and_missing_file(tmp_path):
    paths = data_pair(tmp_path, "n9_9")
    (tmp_path / "10K_n9_9Mean parameter").touch()
    assert set(discover_thermal(tmp_path)) == set(paths)
    data = load_thermal(paths)
    pair = pair_thermal(data)[0]
    assert (pair.start_t, pair.end_t) == (-9, 9)
    with pytest.raises(ValueError, match="同时选择"):
        load_thermal(paths[:1])


def test_template_order_sign_units_and_parity():
    settings = ThermalSettings(length_mm=2, width_mm=4, thickness_mm=0.5, span=0)
    s, n, k = thermal_formulas(
        [2, 4, 6], [4, 8, 18], [-2, 0, 12], [0.002] * 3, settings
    )
    assert s == [-2.5, -2, -2.5]
    assert n == [-0.75, 0, 0.75]
    assert k == pytest.approx([0.5, 0.5, 0.5])


def test_double_nernst_normalizes_each_branch_before_antisymmetry(tmp_path):
    from auto_origin.thermal import temperature_scan

    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    data[0].rows[2][1] = "5"
    for row in data[2].rows:
        row[1] = "4"
        row[3] = str(10 - 3 * float(row[0]) / 100)
    settings = ThermalSettings(
        quantities=("N", "N1"), length_mm=2, transverse_spacing_mm=4, step_oe=100
    )
    curve = process_thermal(data, settings).curves[0]
    assert curve.nernst == pytest.approx([0.3, 0, -0.3])
    assert curve.nernst_up == [-0.1875, 0, 0.1875]
    assert curve.nernst_down == [0.5, 0, -0.5]
    cols = curve.stages["N1"]
    assert cols[23] == [-0.5, 0, 0.25]
    assert cols[24] == [4, 3, 2]
    assert cols[26] == cols[23][::-1] and cols[27] == cols[24][::-1]
    assert cols[29] == curve.nernst_up and cols[30] == curve.nernst_down
    assert temperature_scan([curve], [0.005], "nernst_down")[1][0.005] == [-0.25]
    single = ThermalSettings(
        quantities=("N1",), length_mm=2, transverse_spacing_mm=4, step_oe=100
    )
    assert single.background_columns == ["dT", "dN"]
    only = process_thermal(data, single).curves[0]
    assert set(only.stages) == set(only.field_support) == {"N1"}
    assert not only.nernst and only.dt
    assert only.nernst_up == curve.nernst_up
    assert only.nernst_down == curve.nernst_down
    data[0].rows[2][1] = "1"  # Zero after background subtraction
    invalid = process_thermal(data, single).curves[0]
    assert math.isnan(invalid.nernst_up[0]) and math.isnan(invalid.nernst_up[-1])
    assert invalid.nernst_down == only.nernst_down


def test_channel_specific_smoothing(tmp_path):
    from dataclasses import replace

    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    calls = []

    def smooth(pair, name, x, y, span):
        calls.append((name, span))
        return x, y

    settings = ThermalSettings(quantities=("S", "N", "N1", "K1"), span_dt=0.1)
    process_thermal(data, settings, smoother=smooth)
    assert calls == [("dT", 0.1)] * 2
    calls.clear()
    custom = replace(settings, span_dt=0, span_dv=0.2, span_dn=0.3)
    process_thermal(data, settings, smoother=smooth, per_temperature={10: custom})
    assert calls == [("dV mean", 0.2), ("dN mean", 0.3)] * 2
    with pytest.raises(ValueError, match="dN mean"):
        replace(settings, span_dn=1.1).validate()
    process_thermal(data, ThermalSettings(quantities=("K1",), span_dv=0.2, span_dn=0.3))


def test_no_extrapolation_and_duplicate_fields():
    y = interpolate([0, 0, 2], [1, 3, 4], [-1, 0, 1, 2, 3])
    assert math.isnan(y[0]) and math.isnan(y[-1])
    assert y[1:4] == [2, 3, 4]


def test_unselected_thermal_channel_can_contain_instrument_text(tmp_path):
    paths = data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9")
    for path in (paths[0], paths[2]):
        path.write_text(path.read_text().replace("0.002", "OL"))
    data = load_thermal(paths)
    assert process_thermal(data, ThermalSettings(quantities=("S",))).curves[0].seebeck
    with pytest.raises(ValueError, match="Power.*第 1 行"):
        process_thermal(data, ThermalSettings(quantities=("K1",)))


def test_process_cleaning_roundtrip_and_background(tmp_path):
    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    settings = ThermalSettings(span=0, step_oe=50)
    output = process_thermal(data, settings)
    curve = output.curves[0]
    assert curve.field_t == [-0.01, -0.005, 0, 0.005, 0.01]
    assert curve.seebeck == [-2] * 5
    assert curve.nernst[0] == pytest.approx(
        -0.5 * settings.length_mm / settings.width_mm
    )
    assert background(data[1], settings)["dT"] == 1
    editor = CleaningEditor(data, plan_type=ThermalCleaningPlan)
    editor.mark(0, [1], ["dV mean"], "spike")
    plan = ThermalCleaningPlan.from_document(editor.plan().to_document(data), data)
    assert apply_cleaning(data, plan)[0].rows[1][2] == ""
    assert data[0].rows[1][2] == "5"
    assert process_thermal(data, settings, plan).curves[0].seebeck == [-2] * 5
    assert background(data[1], settings)["rows"] == 2
    editor.mark(1, [1], ["dT mean"], "background invalid")
    with pytest.raises(ValueError, match="背景行 2"):
        process_thermal(data, settings, editor.plan())


def test_nonpositive_dt_is_missing():
    s, n, k = thermal_formulas([0], [1], [1], [1], ThermalSettings(span=0))
    assert all(math.isnan(values[0]) for values in (s, n, k))


def test_requires_real_smoother(tmp_path):
    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    assert process_thermal(data).curves
    with pytest.raises(ValueError, match="Origin 平滑器"):
        process_thermal(data, ThermalSettings(span=0.1))


def test_same_temperature_different_directories_not_merged(tmp_path):
    data = []
    for name in ("one", "two"):
        folder = tmp_path / name
        folder.mkdir()
        data.extend(load_thermal(data_pair(folder, "n9_9")))
    with pytest.raises(ValueError, match="上扫和下扫"):
        process_thermal(data, ThermalSettings(span=0))


def test_reference_layout_and_background_row(tmp_path):
    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    result = process_thermal(data, ThermalSettings(span=0, step_oe=50))
    c = result.curves[0]
    assert len(c.stages["S"]) == 30 and len(c.stages["N"]) == 31
    assert c.stages["S"][0] == [-100, 0, 100]
    assert c.stages["S"][1] == [2, 2, 2]
    assert c.stages["S"][2] == [4, 4, 4]
    assert c.stages["S"][3] == [100, 0, -100]
    assert c.stages["N"][2] == [-1, 0, 1]
    assert c.stages["K1"][8] == [0.002] * 5


def test_range_disabled_and_record_roundtrip(tmp_path):
    from auto_origin.cleaning import data_signatures
    from auto_origin.thermal import origin_source_name

    data = load_thermal(
        data_pair(tmp_path, "n9_9")
        + data_pair(tmp_path, "9_n9")
        + data_pair(tmp_path, "n9_9", 20)
        + data_pair(tmp_path, "9_n9", 20)
    )
    plan = ThermalCleaningPlan(
        data_signatures(data),
        field_ranges={10: (-0.005, 0.005)},
        disabled_temperatures={20},
    )
    plan = ThermalCleaningPlan.from_document(plan.to_document(data), data)
    assert plan.field_ranges == {
        10: (-0.005, 0.005)
    } and plan.disabled_temperatures == {20}
    assert origin_source_name(data[4], plan) == "20KFalse_n9_9"
    assert data[4].path.exists()
    # Only one source point falls in this tiny range, so processing must reject it.
    with pytest.raises(ValueError, match="点数不足"):
        process_thermal(data, ThermalSettings(span=0), plan)
    plan.field_ranges = {10: (-0.01, 0.01)}
    output = process_thermal(data, ThermalSettings(span=0), plan)
    assert [c.temperature for c in output.curves] == [10]
    assert all("False" in note for note in output.skipped)
    plan.disabled_temperatures = {10, 20}
    assert process_thermal(data, ThermalSettings(span=0), plan).curves == []


def test_explicit_grid_extrapolation_and_tscan(tmp_path):
    from auto_origin.thermal import temperature_scan

    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    config = ThermalSettings(
        span=0, start_t=-0.02, end_t=0.02, points=9, extrapolate=True
    )
    c = process_thermal(data, config).curves[0]
    assert c.field_t[0] == -0.02 and c.field_t[-1] == 0.02 and len(c.field_t) == 9
    temperatures, values = temperature_scan([c], [0, 0.01, 0.03], "seebeck")
    assert temperatures == [10] and values[0] == [-2]
    assert math.isnan(values[0.03][0])
    from dataclasses import replace

    with pytest.raises(ValueError, match="超出有效数据"):
        process_thermal(data, replace(config, extrapolate=False))


def test_mixed_samples_cannot_be_collected_into_one_tscan(tmp_path):
    from auto_origin.thermal import temperature_scan

    files, curves = [], []
    for sample, temp in (("A", 10), ("B", 20)):
        paths = data_pair(tmp_path, "n9_9", temp) + data_pair(tmp_path, "9_n9", temp)
        renamed = [p.rename(tmp_path / f"{sample}-{p.name}") for p in paths]
        files.extend(renamed)
        curves.extend(process_thermal(load_thermal(renamed)).curves)
    with pytest.raises(ValueError, match="不同样品"):
        load_thermal(files)
    with pytest.raises(ValueError, match="不同样品"):
        temperature_scan(curves, [0], "seebeck")


def test_same_sample_across_temperature_filename_separators(tmp_path):
    from auto_origin.thermal import temperature_scan

    files = []
    for prefix, temp in (("BiSb-1-", 10), ("BISB-1_", 20)):
        paths = data_pair(tmp_path, "n9_9", temp) + data_pair(tmp_path, "9_n9", temp)
        files.extend(p.rename(tmp_path / (prefix + p.name)) for p in paths)
    curves = process_thermal(load_thermal(files)).curves
    assert temperature_scan(curves, [0], "seebeck") == ([10, 20], {0: [-2, -2]})


@pytest.mark.parametrize("span", [0, 0.1])
def test_invalid_thermal_coverage_leaves_no_partial_export(tmp_path, monkeypatch, span):
    import sys
    from unittest.mock import MagicMock

    from auto_origin.thermal_origin import ThermalJob, import_thermal

    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    for row in data[0].rows:  # Only the up sweep has lost its positive field points.
        row[0] = str(-abs(float(row[0])))
    op = MagicMock()
    monkeypatch.setitem(sys.modules, "originpro", op)
    job = ThermalJob(ThermalSettings(span=span, start_t=-2, end_t=2, points=9))
    with pytest.raises(ValueError, match="负场和正场"):
        import_thermal(data, job)
    op.pe.mkdir.assert_not_called()
    if span:
        op.new_book.assert_called_once_with("w", lname="Thermal calculation temporary")
        op.new_book.return_value.destroy.assert_called_once_with()
    else:
        op.new_book.assert_not_called()


@pytest.mark.parametrize("channel", ["Field (Oe)", "dN mean"])
def test_manual_extrapolation_rejects_one_sided_measured_input(tmp_path, channel):
    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    for main in (data[0], data[2]):
        i = main.headers.index(channel)
        for row in main.rows:
            if channel == "Field (Oe)":
                row[i] = str((float(row[i]) + 100) * 75 + 5000)
            elif float(row[main.headers.index("Field (Oe)")]) < 0:
                row[i] = ""
    end = 2 if channel == "Field (Oe)" else 0.02
    config = ThermalSettings(start_t=-end, end_t=end, points=9, extrapolate=True)
    with pytest.raises(ValueError, match="有效实测场.*负场和正场"):
        process_thermal(data, config)
    if channel == "dN mean":
        from dataclasses import replace

        assert process_thermal(data, replace(config, quantities=("S",))).curves


@pytest.mark.parametrize("sign", [-1, 1])
def test_thermal_interpolator_enforces_limit_from_each_measured_edge(sign):
    xs = [-70000, 0, 70000]
    within = sign * (70000 + 999.9999)
    assert interpolate(xs, xs, iter([within]), True) == pytest.approx([within])
    for distance in (1000, 1001):
        outside = sign * (70000 + distance)
        with pytest.raises(ValueError, match="小于 1000 Oe"):
            interpolate(xs, xs, [outside], True)
        assert math.isnan(interpolate(xs, xs, [outside], False)[0])


def test_thermal_manual_grid_checks_cleaned_channels_and_exact_threshold(tmp_path):
    from dataclasses import replace

    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    for main in (data[0], data[2]):
        base = main.rows[1]
        fields = [-11000, -10000, 0, 10000, 11000]
        if main is data[2]:
            fields.reverse()
        main.rows = [[str(b), *base[1:]] for b in fields]
    # Removing one measured dN endpoint reduces the positive support to 1 T.
    editor = CleaningEditor(data, plan_type=ThermalCleaningPlan)
    editor.mark(2, [0], ["dN mean"], "bad endpoint")
    config = ThermalSettings(start_t=-1.1, end_t=1.1, points=23)
    with pytest.raises(ValueError, match="dN mean.*1000 Oe"):
        process_thermal(data, config, editor.plan())
    with pytest.raises(ValueError, match="小于 1000 Oe"):
        process_thermal(data, replace(config, extrapolate=False), editor.plan())
    assert process_thermal(
        data, replace(config, quantities=("S",)), editor.plan()
    ).curves
    ok = replace(config, start_t=-1.0999, end_t=1.0999)
    assert process_thermal(data, ok, editor.plan()).curves[0].field_t[
        -1
    ] == pytest.approx(1.0999)


@pytest.mark.parametrize("measured,expected", [(5000, 0.3), (5001, 0.6), (4999, 0.3)])
def test_thermal_auto_grid_rounds_inward_if_next_step_reaches_limit(
    tmp_path, measured, expected
):
    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    for main in (data[0], data[2]):
        for row in main.rows:
            row[0] = str(float(row[0]) / 100 * measured)
    curve = process_thermal(data, ThermalSettings(step_oe=3000)).curves[0]
    assert (curve.field_t[0], curve.field_t[-1]) == (-expected, expected)
    with pytest.raises(ValueError, match="减小间隔"):
        process_thermal(data, ThermalSettings(step_oe=8000))


def test_thermal_coverage_respects_parity_and_uses_only_up_sweep_power(tmp_path):
    from auto_origin.field_coverage import FieldRange
    from auto_origin.thermal import tscan_uses_extrapolation

    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    for main, fields in (
        (data[0], [-200, -100, 0, 100, 200]),
        (data[2], [200, 100, 0, -100, -200]),
    ):
        row = main.rows[1]
        main.rows = [[str(b), *row[1:]] for b in fields]
    data[0].rows[0][data[0].headers.index("Power")] = ""
    data[2].rows[0][data[2].headers.index("dN mean")] = ""
    config = ThermalSettings(start_t=-0.03, end_t=0.03, points=9)
    c = process_thermal(data, config).curves[0]
    assert c.field_support == {
        "S": FieldRange(-0.02, 0.02),
        "N": FieldRange(-0.01, 0.01),
        "K1": FieldRange(-0.01, 0.02),
    }
    assert c.field_support["N"].count_outside(c.field_t) == 6
    assert not tscan_uses_extrapolation(c, 0, "N")
    assert tscan_uses_extrapolation(
        c, 0.009, "N"
    )  # The upper grid neighbor is 0.015 T.
    assert not tscan_uses_extrapolation(
        c, 0.04, "N"
    )  # Outside the output grid is missing.


def test_plain_display_never_scientific():
    from auto_origin.cleaning_gui import plain_number

    assert plain_number("1.23456E-6") == "0.00000123456"
    assert plain_number("-9.000E+4") == "-90000"
    assert plain_number(1e-12, 6) == "0.000000000001"


def test_auto_grid_aligns_measured_endpoint_only_when_extrapolation_allowed(tmp_path):
    from dataclasses import replace

    paths = data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9")
    data = load_thermal(paths)
    for index in (0, 2):
        for row in data[index].rows:
            if row[0] == "100":
                row[0] = "99.99"
            if row[0] == "-100":
                row[0] = "-99.99"
    config = ThermalSettings(span=0, step_oe=50)
    assert process_thermal(data, config).curves[0].field_t == [
        -0.01,
        -0.005,
        0,
        0.005,
        0.01,
    ]
    assert process_thermal(data, replace(config, extrapolate=False)).curves[
        0
    ].field_t == [-0.005, 0, 0.005]


def test_signed_voltage_and_transverse_spacing_are_independent_of_cross_section():
    settings = ThermalSettings(
        length_mm=2,
        width_mm=4,
        transverse_spacing_mm=1,
        thickness_mm=0.5,
        seebeck_factor=0.9796,
    )
    s, n, k = thermal_formulas([2, 2], [-4, -4], [-2, 2], [0.002] * 2, settings)
    assert s == pytest.approx([-1.9592] * 2)
    assert n == [-2, 2]
    assert k == [1, 1]


def test_distinct_drive_currents_cannot_form_pair_of_branches(tmp_path):
    paths = []
    for direction, drive in [("n9_9", 8), ("9_n9", 4)]:
        for path in data_pair(tmp_path, direction):
            paths.append(
                path.rename(
                    path.with_name(
                        path.name.replace(direction, direction + f"_{drive}mA")
                    )
                )
            )
    with pytest.raises(ValueError, match="电流"):
        process_thermal(load_thermal(paths), ThermalSettings(span=0))


def test_tscan_preserves_missing_temperature_ratio():
    from types import SimpleNamespace

    from auto_origin.thermal import temperature_scan

    curve = SimpleNamespace(
        temperature=10, field_t=[-1, 0, 1], seebeck=[2, math.nan, 6]
    )
    _, values = temperature_scan([curve], [0, 0.5, 1], "seebeck")
    assert math.isnan(values[0][0]) and math.isnan(values[0.5][0])
    assert values[1] == [6]


def test_prefixed_dat_directory_and_single_selection(tmp_path):
    from auto_origin.thermal import selected_thermal_files, thermal_folder_files

    folder = tmp_path / "sample"
    folder.mkdir()
    base = "YbMnBi2-100K_n9-p9"
    main, raw = data_pair(folder, "n9_9", temp=100)
    main = main.rename(folder / (base + ".dat"))
    raw = raw.rename(folder / (base + "100K raw data.dat"))
    duplicate = raw.with_suffix("")
    duplicate.write_bytes(raw.read_bytes())
    for paths in (
        thermal_folder_files(tmp_path),
        selected_thermal_files([main]),
        selected_thermal_files([raw]),
    ):
        loaded = load_thermal(paths)
        assert {d.path for d in loaded} == {main, raw}
        pair = pair_thermal(loaded)[0]
        assert (pair.start_t, pair.end_t) == (-9, 9)
    duplicate.write_bytes(b"different")
    with pytest.raises(ValueError, match="内容不同"):
        load_thermal(thermal_folder_files(folder))


@pytest.mark.parametrize(
    "quantities",
    [("S",), ("N",), ("K1",), ("S", "N"), ("S", "K1"), ("N", "K1"), ("S", "N", "K1")],
)
def test_selected_channels_only(tmp_path, quantities):
    paths = data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9")
    all_curve = process_thermal(load_thermal(paths)).curves[0]
    for path in paths:
        lines = [line.split("\t") for line in path.read_text().splitlines()]
        unused = {
            col
            for kind, cols in (
                ("S", ("dV", "dV mean")),
                ("N", ("dN", "dN mean")),
                ("K1", ("Power",)),
            )
            if kind not in quantities
            for col in cols
        }
        keep = [i for i, col in enumerate(lines[0]) if col not in unused]
        path.write_text("\n".join("\t".join(row[i] for i in keep) for row in lines))
    data = load_thermal(paths)
    settings = ThermalSettings(quantities=quantities)
    result = process_thermal(data, settings, per_temperature={10: ThermalSettings()})
    curve = result.curves[0]
    assert tuple(curve.stages) == quantities
    for kind, attr in (("S", "seebeck"), ("N", "nernst"), ("K1", "kappa_even_dt")):
        expected = getattr(all_curve, attr) if kind in quantities else []
        assert getattr(curve, attr) == expected
    assert all(
        set(bg) == {"rows", *settings.background_columns}
        for bg in result.backgrounds.values()
    )


def test_no_selected_quantity():
    with pytest.raises(ValueError, match="至少选择"):
        ThermalSettings(quantities=()).validate()


def test_only_k1_uses_even_dt_and_unmodified_power(tmp_path):
    selected = ("K1",)
    from auto_origin.thermal import temperature_scan

    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    for i, row in enumerate(data[0].rows):
        row[1] = str(2 + 4 * i)
        row[4] = str(0.002 * (i + 1))
    for row in data[2].rows:
        row[1], row[4] = "4", "99"
    settings = ThermalSettings(
        quantities=selected, length_mm=2, width_mm=2, thickness_mm=1, step_oe=100
    )
    curve = process_thermal(data, settings).curves[0]
    assert curve.dt == [2, 4, 6]
    assert set(curve.stages) == set(curve.field_support) == set(selected)
    assert curve.stages["K1"][6] == [4, 4, 4]
    assert curve.stages["K1"][9] == pytest.approx([0.5, 1, 1.5])
    assert curve.kappa_even_dt == pytest.approx([0.5, 1, 1.5])
    assert temperature_scan([curve], [0.01], "kappa_even_dt")[1][0.01] == [1.5]


def test_kappa_uses_up_sweep_main_power(tmp_path):
    paths = data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9")
    for path in paths:
        rows = [line.split("\t") for line in path.read_text().splitlines()]
        if "raw data" in path.name:
            rows[0].append("Power")
            for row in rows[1:]:
                row.append("99")
        else:
            column = rows[0].index("Power")
            for i, row in enumerate(rows[1:], 1):
                row[column] = str(i * 0.002 if path == paths[0] else 0.5)
        path.write_text("\n".join("\t".join(row) for row in rows))
    settings = ThermalSettings(
        quantities=("K1",), length_mm=2, width_mm=2, thickness_mm=1
    )
    curve = process_thermal(load_thermal(paths), settings).curves[0]
    assert curve.power == pytest.approx([0.002, 0.003, 0.004, 0.005, 0.006])
    assert curve.kappa_even_dt == pytest.approx([1, 1.5, 2, 2.5, 3])


def heater_sweep(folder, direction, heater="0010", ppms=2, values=((5, 7), (6, 8))):
    main, raw = data_pair(folder, "n9_9" if direction.startswith("n") else "9_n9", ppms)
    name = f"{ppms}K_{heater}_{direction}"
    p = main.rename(folder / name)
    r = raw.rename(folder / (name + f"{ppms}K raw data"))
    lines = p.read_text().splitlines()
    rows = [
        f"{line}\t{cold}\t{hot}\t99\t99" for line, (cold, hot) in zip(lines[1:], values)
    ]
    p.write_text(lines[0] + "\tCold\tHot\tCold mean\tHot mean\n" + "\n".join(rows))
    return [p, r]


def test_heater_all_rows_weighted_and_rounded_after_pairing(tmp_path):
    from auto_origin.thermal import (
        read_thermal,
        selected_thermal_files,
        temperature_scan,
    )

    up = heater_sweep(tmp_path, "n9_p9", values=[(4, 6), (5, 7), (6, 8)])
    down = heater_sweep(tmp_path, "p9_n9", values=[(6, 8), (7, 9), ("NaN", 8)])
    other = heater_sweep(tmp_path, "n9_p9", "0013")
    assert thermal_name(up[0])["heater"] == "0010"
    assert read_thermal(up[0]).temperature == 6.0
    assert read_thermal(down[0]).temperature == 7.5
    assert set(selected_thermal_files([up[0]])) == set(up)
    assert set(selected_thermal_files([other[1]])) == set(other)
    assert (
        process_thermal(load_thermal(up) + load_thermal(down)).curves[0].temperature
        == 6.6
    )
    data = load_thermal(up + down)
    assert {d.temperature for d in data} == {6.6}
    assert {p.temperature for p in pair_thermal(data)} == {6.6}
    assert data[0].column(data[0].headers.index("Temperature (K)")) == [2, 2, 2]
    curves = process_thermal(data).curves
    assert temperature_scan(curves, [0], "seebeck")[0] == [6.6]


def test_heater_rounding_is_half_up_and_keeps_one_decimal(tmp_path):
    from auto_origin.thermal_origin import temperature_label

    paths = heater_sweep(tmp_path, "n9_p9", values=[(6, 6.1), (6, 6.1)])
    data = load_thermal(paths)
    assert {temperature_label(d) for d in data} == {"6.1"}
    paths = heater_sweep(tmp_path, "p9_n9", values=[(5, 7), (5, 7)])
    assert {temperature_label(d) for d in load_thermal(paths)} == {"6.0"}


@pytest.mark.parametrize(("heater", "ppms"), [("0011", 2), ("0010", 5)])
def test_heater_different_conditions_cannot_share_raw_or_sweeps(tmp_path, heater, ppms):
    up = heater_sweep(tmp_path, "n9_p9")
    other = heater_sweep(tmp_path, "n9_p9", heater, ppms)
    down = heater_sweep(tmp_path, "p9_n9", heater, ppms)
    with pytest.raises(ValueError, match="同时选择"):
        load_thermal([up[0], other[1]])
    with pytest.raises(ValueError, match="重合"):
        load_thermal(up + down)


def test_heater_no_hot_cold_never_uses_ppms(tmp_path):
    paths = heater_sweep(tmp_path, "n9_p9", values=[("NaN", 6), (6, "")])
    with pytest.raises(ValueError, match="Hot.*Cold"):
        load_thermal(paths)
    paths[0].write_text(paths[0].read_text().replace("\tHot\t", "\tOther\t"))
    with pytest.raises(ValueError, match="Hot.*Cold"):
        load_thermal(paths)


def test_cleaning_temperature_navigation_keeps_channel_and_sweep(tmp_path):
    import tkinter as tk

    from auto_origin.cleaning_gui import CleaningDialog

    paths = data_pair(tmp_path, "9_n9", 10)
    paths += data_pair(tmp_path, "n9_9", 20)[::-1] + data_pair(tmp_path, "9_n9", 20)
    root = tk.Tk()
    root.withdraw()
    try:
        dialog = CleaningDialog(root, load_thermal(paths), thermal=True)
        dialog.window.withdraw()
        dialog.channel_box.current(dialog.channels.index("dN mean"))
        dialog.change_region()
        dialog.step_region(1)
        assert dialog.source == 4
        assert dialog.channel == "dN mean"
        dialog.selected_rows = {0}
        dialog.mark()
        assert (4, 0, "dN mean") in dialog.editor.excluded
        dialog.step_region(-1)
        assert dialog.source == 0
        assert dialog.channel == "dN mean"
        dialog.cancel()
    finally:
        root.destroy()


def test_last_zero_current_means_per_sweep(tmp_path):
    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))
    data[1].rows[1][-3:] = ["0.25", "0.5", "0.75"]
    data[3].rows[1][-3:] = ["0.2", "0.4", "0.6"]
    out = process_thermal(data)
    assert out.backgrounds[1] == {"rows": 2, "dT": 0.25, "dV": 0.5, "dN": 0.75}
    assert out.backgrounds[3] == {"rows": 2, "dT": 0.2, "dV": 0.4, "dN": 0.6}
    assert out.curves[0].stages["N"][2] == [-0.75, 0.25, 1.25]


@pytest.mark.parametrize("currents", [("1", "1", "1"), ("0", "0", "0"), ("0", "", "1")])
def test_no_usable_preheat_row_rejected(tmp_path, currents):
    raw = load_thermal(data_pair(tmp_path, "n9_9"))[1]
    for row, current in zip(raw.rows, currents):
        row[4] = current
    with pytest.raises(ValueError, match="加热前|Current"):
        background(raw)


@pytest.mark.parametrize("obsolete", ["K", "κ"])
def test_removed_unsymmetrized_conductivity(obsolete):
    with pytest.raises(ValueError):
        ThermalSettings(quantities=(obsolete,)).validate()


def test_nernst_dt_independent_in_ratios_and_exported_stages(tmp_path):
    from dataclasses import replace

    data = load_thermal(data_pair(tmp_path, "n9_9") + data_pair(tmp_path, "9_n9"))

    def smoother(pair, channel, x, y, span):
        assert channel == "dT" and len(x) == 3
        return x, [v + 10 * span for v in y]

    settings = ThermalSettings(
        quantities=("S", "N", "N1", "K1"),
        span_dt=0.2,
        length_mm=1,
        width_mm=1,
        thickness_mm=1,
    )
    for span, denom in [(0, 2), (0.1, 3), (0.2, 4)]:
        config = replace(settings, span_dt_n=span)
        c = process_thermal(
            data, settings, smoother=smoother, per_temperature={10: config}
        ).curves[0]
        assert c.seebeck == [-1] * 5
        assert c.kappa_even_dt == [0.5] * 5
        assert c.stages["S"][15] == [4] * 5
        for kind in ("N", "N1"):
            for j in (7, 11, 15, 19):
                assert c.stages[kind][j] == [denom] * (3 if j < 14 else 5)
        assert c.stages["N"][22] == [denom] * 5
        assert c.stages["N1"][23][0] == -1 / denom
        assert (
            c.nernst
            == c.nernst_up
            == c.nernst_down
            == [-1 / denom, -0.5 / denom, 0, 0.5 / denom, 1 / denom]
        )
    only = replace(settings, quantities=("N", "N1"))
    assert process_thermal(data, only).curves[0].nernst_up[0] == -0.5
    assert (
        process_thermal(data, replace(only, span_dt_n=0.1), smoother=smoother)
        .curves[0]
        .nernst[0]
        == -1 / 3
    )
    with pytest.raises(ValueError, match="span"):
        replace(only, span_dt_n=1.1).validate()


def test_thermal_panel_independent_nernst_dt_per_temperature(tmp_path):
    import tkinter as tk
    from types import SimpleNamespace

    from auto_origin.appearance import configure_appearance
    from auto_origin.thermal_gui import ThermalPanel, ThermalPreviewDialog

    data = load_thermal(
        data_pair(tmp_path, "n9_9")
        + data_pair(tmp_path, "9_n9")
        + data_pair(tmp_path, "n9_9", 20)
        + data_pair(tmp_path, "9_n9", 20)
    )
    root = tk.Tk()
    root.withdraw()
    try:
        configure_appearance(root)
        panel = ThermalPanel(root, SimpleNamespace(cleaning=None))
        assert panel.job().settings.quantities == ("S", "N", "K1")
        panel.quantities["N1"].set(True)
        dialog = ThermalPreviewDialog(root, data, panel.job())
        dialog.window.withdraw()
        assert dialog.remember().span_dt_n == 0
        dialog.variables["span_dt_n"].set("0.23")
        dialog.apply_all()
        dialog.step(1)
        assert dialog.remember().span_dt_n == 0.23
        dialog.variables["span_dt_n"].set("0.04")
        dialog.save()
        panel.per_temperature = dialog.result
        job = panel.job()
        assert job.per_temperature[10].span_dt_n == 0.23
        assert job.per_temperature[20].span_dt_n == 0.04
        assert job.per_temperature[20].span_dt == 0.1
        for selected, expected in [
            (("N1",), {"span_dt_n", "span_dn"}),
            (("K1",), {"span_dt"}),
        ]:
            for kind, var in panel.quantities.items():
                var.set(kind in selected)
            panel.show_parameters()
            dialog = ThermalPreviewDialog(root, data, panel.job())
            dialog.window.withdraw()
            assert {
                key for key in dialog.variables if key.startswith("span_")
            } == expected
            dialog.close()
    finally:
        root.destroy()
