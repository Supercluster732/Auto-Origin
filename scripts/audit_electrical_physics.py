"""Read-only physics audit of the application, using data and known signals.

Writes only a JSON report; never connects to Origin or changes source data.
Run from the project root with .venv/Scripts/python -m scripts.audit_electrical_physics.
"""

import json
import math
from bisect import bisect_left
from collections import Counter
import sys
from pathlib import Path

from auto_origin.core import Measurement
from auto_origin.electrical import load_electrical, preprocess
from auto_origin.electrical_origin import output_columns
from auto_origin.hall import HallSettings, fit_slope, physical_columns, prepare_hall
from auto_origin.hall_origin import HallJob
from auto_origin.mr import MRSettings


def working_columns(field_t, down, up=None):
    cols = [[] for _ in range(26)]
    cols[8] = cols[10] = [b * 10000 for b in field_t]
    cols[9] = down
    cols[11] = up if up is not None else down.copy()
    cols[13] = list(reversed(cols[9]))
    cols[15] = list(reversed(cols[11]))
    return cols


def interpolate_measured(x, y, grid):
    grouped = {}
    for a, b in zip(x, y):
        if math.isfinite(a) and math.isfinite(b):
            grouped.setdefault(a, []).append(b)
    xs = sorted(grouped)
    ys = [sum(grouped[a]) / len(grouped[a]) for a in xs]
    result = []
    for value in grid:
        index = bisect_left(xs, value)
        if index < len(xs) and xs[index] == value:
            result.append(ys[index])
        elif index == 0 or index == len(xs):
            result.append(math.nan)
        else:
            weight = (value - xs[index - 1]) / (xs[index] - xs[index - 1])
            result.append(ys[index - 1] * (1 - weight) + ys[index] * weight)
    return result


def main():
    source = Path(sys.argv[1])
    if not source.is_file():
        source = Path("artifacts/hall_reference_raw.dat")
    data = load_electrical([source])
    measurement = data[0]
    plan = preprocess(data)
    temperatures = measurement.column(measurement.headers.index("Temperature (K)"))
    fields = measurement.column(measurement.headers.index("Field (Oe)"))
    report = {
        "source": str(source),
        "rows": len(measurement.rows),
        "columns": len(measurement.headers),
        "unassigned_rows": plan.unassigned_rows,
        "rt": [],
        "sweeps": [],
    }
    for segment in plan.segments:
        if segment.kind == "RT":
            ts = temperatures[segment.start : segment.stop]
            bs = fields[segment.start : segment.stop]
            report["rt"].append(
                {
                    "rows": len(ts),
                    "temperature_range_k": [min(ts), max(ts)],
                    "field_range_oe": [min(bs), max(bs)],
                    "output_headers": [
                        measurement.headers[i]
                        for i in output_columns(measurement, "RT")
                    ],
                }
            )
    for segment, item in zip(
        [s for s in plan.segments if s.kind == "Field"], prepare_hall(plan)
    ):
        ts = temperatures[segment.start : segment.stop]
        record = {
            "temperature_k": item.temperature,
            "actual_temperature_range_k": [min(ts), max(ts)],
            "single": item.single,
            "branches": [],
        }
        for name, (x, y) in (("down", item.down), ("up", item.up)):
            if not x:
                continue
            valid = [(a, b) for a, b in zip(x, y) if math.isfinite(b)]
            count = max(3, math.ceil(len(valid) * 0.1))
            near_zero = sorted(valid, key=lambda pair: abs(pair[0]))[:count]
            record["branches"].append(
                {
                    "direction": name,
                    "rows": len(x),
                    "finite_resistance_rows": len(valid),
                    "measured_field_range_t": [
                        min(a for a, _ in valid) / 10000,
                        max(a for a, _ in valid) / 10000,
                    ],
                    "default_extrapolation_oe": [
                        max(0, min(a for a, _ in valid) + 90000),
                        max(0, 90000 - max(a for a, _ in valid)),
                    ],
                    "approx_span01_neighborhood_near_zero_t": (
                        max(a for a, _ in near_zero) - min(a for a, _ in near_zero)
                    )
                    / 10000,
                }
            )
        report["sweeps"].append(record)

    report["instrument_metadata"] = {}
    for name in (
        "Sample Position (deg)",
        "ETO Status Code",
        "Temperature Status (code)",
        "Field Status (code)",
        "AC Current Ch1 (mA)",
        "AC Current Ch2 (mA)",
    ):
        if name in measurement.headers:
            col = measurement.headers.index(name)
            counts = Counter(row[col] for row in measurement.rows)
            report["instrument_metadata"][name] = counts.most_common(12)

    # A centered hysteretic loop with known ordinary slope and finite remanence.
    b = [-2 + 0.01 * i for i in range(401)]
    rho_down = [0.02 * h + math.tanh((h + 0.5) / 0.05) for h in b]
    rho_up = [0.02 * h + math.tanh((h - 0.5) / 0.05) for h in b]
    settings = HallSettings(thickness_mm=0.01, slope=0.02)
    dual = working_columns(b, [v / 1000 for v in rho_down], [v / 1000 for v in rho_up])
    single = working_columns(b, [v / 1000 for v in rho_down])
    physical_columns(dual, settings, False)
    physical_columns(single, settings, True)
    report["known_hysteresis_example"] = {
        "true_down_remanence_uohm_cm": rho_down[200],
        "dual_recovered_down_remanence_uohm_cm": dual[24][200],
        "single_recovered_remanence_uohm_cm": single[19][200],
        "dual_max_error_uohm_cm": max(abs(a - c) for a, c in zip(dual[24], rho_down)),
    }

    # Unsaturated magnetization causes the fitted high-field slope to include AHE.
    b = [-9 + 0.005 * i for i in range(3601)]
    rho = [0.02 * h + math.tanh(h / 10) for h in b]
    inferred = fit_slope(b, [rho], 7, 9)
    report["unsaturated_example"] = {
        "true_ordinary_slope": 0.02,
        "fitted_high_field_slope": inferred,
        "relative_slope_error": (inferred - 0.02) / 0.02,
    }
    ordinary_nonlinear = [0.1 * h + 0.001 * h**3 for h in b]
    slope = fit_slope(b, [ordinary_nonlinear], 7, 9)
    report["nonlinear_ordinary_only_example"] = {
        "fitted_slope": slope,
        "spurious_anomalous_peak_uohm_cm": max(
            abs(y - slope * x) for x, y in zip(b, ordinary_nonlinear)
        ),
    }

    # A valid short sweep currently passes validation with a +/-9 T output grid.
    short = Measurement(
        Path("synthetic_short.dat"),
        [
            "Temperature (K)",
            "Field (Oe)",
            "Resistance Ch1 (Ohms)",
            "Resistance Ch2 (Ohms)",
        ],
        [
            ["2", str(h * 10000), "10", str(h * 1e-3)]
            for h in (-1, -0.75, -0.5, 0, 0.5, 0.75, 1)
        ],
        "utf-8",
        None,
    )
    short_plan = preprocess([short])
    short_item = prepare_hall(short_plan)[0]
    short_job = HallJob(
        short_plan.settings,
        {short_item.key: HallSettings(thickness_mm=0.2, slope_mode="fit")},
    )
    try:
        short_job.validate(short_plan)
    except ValueError as exc:
        rejection = str(exc)
    else:
        raise AssertionError("High-field fit accepted outside measured support")
    report["short_sweep_validation"] = {
        "measured_range_t": [-1, 1],
        "requested_output_range_t": [-9, 9],
        "rejected_fit_abs_range_t": [7, 9],
        "reason": rejection,
    }

    drift_t = [2, 2.16, 2.17, 2.18, 2.19, 2.21, 2.22, 2.23, 2.24, 2.25]
    drift = Measurement(
        Path("synthetic_temperature_drift.dat"),
        short.headers,
        [
            [str(t), str(90000 - i * 20000), "10", "0.001"]
            for i, t in enumerate(drift_t)
        ],
        "utf-8",
        None,
    )
    drift_plan = preprocess([drift])
    report["temperature_merge_example"] = {
        "requested_max_range_k": 2 * drift_plan.settings.temperature_tolerance_k,
        "segments": [
            {
                "kind": s.kind,
                "rows": s.stop - s.start,
                "actual_range_k": max(drift_t[s.start : s.stop])
                - min(drift_t[s.start : s.stop]),
            }
            for s in drift_plan.segments
        ],
    }

    report["unit_checks"] = {
        "one_milliohm_hall_0p2mm_uohm_cm": 0.001 * 0.2 / 10 * 1e6,
        "ten_ohm_longitudinal_0p2mm_1mm_2mm_uohm_cm": 10
        * MRSettings(thickness_mm=0.2, width_mm=1, length_mm=2).geometry_factor,
    }

    reference = json.loads(
        Path("artifacts/hall_reference.json").read_text(encoding="utf-8")
    )
    report["reference_2k"] = {}
    cols = reference["A2K"]
    field = cols[17]["values"]
    curves = [cols[19]["values"], cols[24]["values"]]
    for lo, hi in ((3, 5), (5, 7), (7, 9)):
        report["reference_2k"][f"slope_{lo}_{hi}T"] = fit_slope(field, curves, lo, hi)
    down = interpolate_measured(cols[0]["values"], cols[1]["values"], cols[8]["values"])
    up = interpolate_measured(cols[2]["values"], cols[3]["values"], cols[8]["values"])
    unsmoothed = working_columns(field, down, up)
    physical_columns(unsmoothed, HallSettings(thickness_mm=0.2, slope=0), False)
    for lo, hi in ((3, 5), (5, 7), (7, 9)):
        report["reference_2k"][f"unsmoothed_slope_{lo}_{hi}T"] = fit_slope(
            field, [unsmoothed[19], unsmoothed[24]], lo, hi
        )
    report["reference_2k"]["manual_subtracted_slope"] = (
        cols[19]["values"][0] - cols[20]["values"][0]
    ) / field[0]
    report["reference_2k"]["max_abs_anomalous_uohm_cm"] = max(
        abs(v) for c in (20, 25) for v in cols[c]["values"]
    )
    full_reference = json.loads(
        Path("artifacts/ane_reference.json").read_text(encoding="utf-8")
    )
    totals = full_reference["HALL/Sheet1"]
    anomalies = full_reference["ANE/Sheet1"]
    report["reference_all_dual"] = []
    for i in range(1, len(anomalies), 2):
        curves = [totals[i]["values"], totals[i + 1]["values"]]
        manual = (curves[0][0] - anomalies[i]["values"][0]) / totals[0]["values"][0]
        fitted = fit_slope(totals[0]["values"], curves, 7, 9)
        peak = max(abs(v) for c in (i, i + 1) for v in anomalies[c]["values"])
        delta = 9 * abs(manual - fitted)
        report["reference_all_dual"].append(
            {
                "label": anomalies[i]["label"],
                "manual_slope": manual,
                "fit_7_9_slope": fitted,
                "delta_at_9T_uohm_cm": delta,
                "reference_anomalous_peak_uohm_cm": peak,
                "delta_over_peak": delta / peak if peak else None,
            }
        )
    destination = Path("artifacts/electrical_physics_audit.json")
    destination.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
