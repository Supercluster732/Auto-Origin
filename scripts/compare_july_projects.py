"""Audit saved intermediates and reproduce July 2 K smoothing in private Origin."""

import csv
import gc
import json
from pathlib import Path

import numpy as np

from auto_origin.hall import HallInput
from auto_origin.hall_origin import close_preview_origin
from auto_origin.mr import MRSettings
from auto_origin.mr_origin import calculate_sheet
from auto_origin.preview_process import PreviewProcess

BASE = Path("artifacts/july-comparison")


def values(columns, index):
    return np.array(
        [
            v if isinstance(v, (int, float)) else np.nan
            for v in columns[index]["values"]
        ],
        dtype=float,
    )


def run(op):
    m = json.loads((BASE / "wechat.json").read_text(encoding="utf-8"))
    p = json.loads((BASE / "desktop.json").read_text(encoding="utf-8"))
    report = {"summary": [], "reverse_errors": {}, "controls": {}}
    for kind in ("HALL", "MR"):
        a, b = m[kind + "/Sheet1"]["columns"], p[kind + "/Sheet1"]["columns"]
        for i in range(1, 25):
            x, y = values(a, 0), values(a, i)
            z = np.interp(x, values(b, 0), values(b, i))
            report["summary"].append(
                dict(
                    kind=kind,
                    branch=a[i]["label"],
                    rmse=float(np.sqrt(np.mean((z - y) ** 2))),
                    max_error=float(np.max(abs(z - y))),
                    manual_zero=float(y[np.argmin(abs(x))]),
                    program_zero=float(z[np.argmin(abs(x))]),
                )
            )
    for tag, data in (("manual", m), ("program", p)):
        for name, sheet in data.items():
            if name.split("/")[-1].upper() not in ("HALL", "MR"):
                continue
            c = sheet["columns"]
            indices = (
                (17, 19, 21, 23)
                if tag == "manual" and name == "A2K/MR"
                else (9, 11, 13, 15)
            )
            if len(c) <= max(indices) or not all(
                len(c[i]["values"]) == 3601 for i in indices
            ):
                continue
            a, b, ra, rb = [values(c, i) for i in indices]
            report["reverse_errors"][tag + ":" + name] = float(
                max(np.max(abs(a[::-1] - ra)), np.max(abs(b[::-1] - rb)))
            )
    pmr = p["Book2/MR"]["columns"]
    item = HallInput(
        "2K",
        2,
        "project audit",
        (values(pmr, 0).tolist(), values(pmr, 1).tolist()),
        (values(pmr, 2).tolist(), values(pmr, 3).tolist()),
        "2 K",
    )
    for span in (0.05, 0.01):
        sheet = op.new_sheet("w", lname=f"MR_span_{span}")
        result = calculate_sheet(
            sheet,
            item,
            MRSettings(
                span=span,
                thickness_mm=0.69,
                width_mm=1.912,
                length_mm=1.017,
                geometry_mode="in_plane",
            ),
        )
        report["controls"][str(span)] = result
        print(
            "MR_SPAN",
            span,
            "R0",
            result["zero_resistance"],
            "MR9T",
            result["columns"][20][-1],
            flush=True,
        )
    replay = report["controls"]["0.05"]["columns"]
    report["replay_max_error"] = float(
        np.max(abs(np.array(replay[20]) - values(pmr, 20)))
    )
    mh = m["A2K/HALL"]["columns"]
    ph = p["Book2/Hall"]["columns"]
    corrected = (values(mh, 11) - values(mh, 9)[::-1]) / 2 * 191200
    report["corrected_hall_zero"] = float(corrected[1800])
    (BASE / "analysis.json").write_text(json.dumps(report), encoding="utf-8")
    with (BASE / "summary_comparison.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(report["summary"][0]))
        writer.writeheader()
        writer.writerows(report["summary"])

    def plot(name, curves, ylabel, xlim=None):
        sheet = op.new_sheet("w", lname=name)
        graph = op.new_graph(template="line", lname=name)
        layer = graph[0]
        labels = []
        for i, (label, x, y) in enumerate(curves):
            sheet.from_list(2 * i, list(x), axis="X")
            sheet.from_list(2 * i + 1, list(y), lname=label, axis="Y")
            curve = layer.add_plot(sheet, colx=2 * i, coly=2 * i + 1, type="l")
            curve.color = [(210, 55, 40), (30, 90, 180), (30, 145, 85)][i]
            curve.set_cmd("-wp 2")
            labels.append(rf"\l({i + 1}) {label}")
        layer.axis("x").title = "B (T)"
        layer.axis("y").title = ylabel
        layer.label("Legend").text = "\n".join(labels)
        layer.rescale()
        if xlim:
            layer.set_xlim(*xlim)
        if not graph.save_fig(str((BASE / (name + ".png")).resolve()), width=1300):
            raise RuntimeError("Graph export failed")

    grid = values(ph, 17)
    plot(
        "hall_2K",
        [
            ("Manual saved", grid, values(mh, 19)),
            ("Program saved", grid, values(ph, 19)),
            ("Manual with current reversed columns", grid, corrected),
        ],
        "2 K total Hall (micro-ohm cm)",
    )
    rawx, rawy = values(pmr, 0) / 10000, values(pmr, 1) * 1e6
    good = np.isfinite(rawy) & (abs(rawx) < 0.3)
    region = abs(grid) < 0.3
    plot(
        "mr_2K_lowfield",
        [
            ("Raw descending sweep", rawx[good], rawy[good]),
            ("Program Loess span .05", grid[region], values(pmr, 9)[region] * 1e6),
            (
                "Control Loess span .01",
                grid[region],
                np.array(report["controls"]["0.01"]["columns"][9])[region] * 1e6,
            ),
        ],
        "2 K Ch1 resistance (micro-ohm)",
        (-0.3, 0.3),
    )
    plot(
        "mr_2K_percent",
        [
            (
                "Manual saved (piecewise smoothing)",
                grid,
                values(m["A2K/MR"]["columns"], 28),
            ),
            ("Program saved (span .05)", grid, values(pmr, 20)),
            ("Control span .01", grid, report["controls"]["0.01"]["columns"][20]),
        ],
        "2 K MR (%)",
    )
    print("JULY_COMPARISON_COMPLETE", flush=True)


def main():
    import originpro as op

    owned = None
    try:
        op.set_show(False)
        owned = PreviewProcess(op)
        run(op)
    finally:
        gc.collect()
        try:
            close_preview_origin(op)
        finally:
            if owned:
                owned.finish()


if __name__ == "__main__":
    main()
