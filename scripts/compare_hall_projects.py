"""Controlled recalculation from audited project columns; never edit inputs."""

import gc
import json
import math
from pathlib import Path

from auto_origin.hall import HallInput, HallSettings
from auto_origin.hall_origin import calculate_sheet, close_preview_origin
from auto_origin.preview_process import PreviewProcess

BASE = Path("artifacts/hall-comparison")


def run(op):
    manual = json.loads((BASE / "manual.json").read_text(encoding="utf-8"))
    program = json.loads((BASE / "program.json").read_text(encoding="utf-8"))
    m = manual["A2K/hall"]["columns"]
    p = program["Book3/Hall"]["columns"]
    def key(x, y):
        return round(x, 5), round(y, 12)
    keep = {
        key(x, y)
        for offset in (0, 2)
        for x, y in zip(m[offset]["values"], m[offset + 1]["values"])
        if math.isfinite(y)
    }
    cases = [
        ("program_replay", p, 0.05, False),
        ("mask_eight", p, 0.05, True),
        ("mask_eight_span_01", p, 0.1, True),
        ("manual_rows_span_01", m, 0.1, False),
        ("manual_rows_span_005", m, 0.05, False),
    ]
    results = {}
    for name, cols, span, mask in cases:
        branches = []
        for offset in (0, 2):
            xs, ys = cols[offset]["values"], cols[offset + 1]["values"]
            if mask:
                ys = [
                    math.nan
                    if abs(x) < 5000 and math.isfinite(y) and key(x, y) not in keep
                    else y
                    for x, y in zip(xs, ys)
                ]
            branches.append((xs, ys))
        item = HallInput(name, 2, name, *branches, name)
        settings = HallSettings(
            span=span,
            points=1801,
            geometry_mode="in_plane",
            width_mm=1.875,
            thickness_mm=0.69,
            slope_mode="fit",
        )
        sheet = op.new_sheet("w", lname=name)
        result = calculate_sheet(sheet, item, settings)
        results[name] = result
        print(
            name,
            "zero",
            result["columns"][19][900],
            "slope",
            result["slope"],
            flush=True,
        )
    (BASE / "controlled.json").write_text(json.dumps(results), encoding="utf-8")
    # Export a comparison directly from Origin using the same saved numeric data.
    book = op.new_book("w", lname="2K comparison")
    sheet = book[0]
    sheet.from_list(0, m[17]["values"], lname="B", units="T", axis="X")
    series = [
        ("Manual total", m[19]["values"]),
        ("Program total", p[19]["values"][::2]),
        ("Mask 8 points, span .05", results["mask_eight"]["columns"][19]),
        ("Manual anomalous", m[20]["values"]),
        ("Program anomalous", p[20]["values"][::2]),
    ]
    for i, (label, values) in enumerate(series, 1):
        sheet.from_list(i, values, lname=label, units="uOhm cm", axis="Y")
    for name, indices in (
        ("total_comparison", [1, 2, 3]),
        ("background_comparison", [1, 4, 5]),
    ):
        graph = op.new_graph(template="line", lname=name)
        layer = graph[0]
        for i, col in enumerate(indices):
            plot = layer.add_plot(sheet, colx=0, coly=col, type="l")
            plot.color = [(30, 90, 180), (210, 55, 40), (30, 145, 85)][i]
            plot.set_cmd("-wp 2")
        layer.axis("x").title = "B (T)"
        layer.axis("y").title = "2 K Hall resistivity (micro-ohm cm)"
        layer.rescale()
        layer.label("Legend").text = "\n".join(
            rf"\l({i + 1}) {series[col - 1][0]}" for i, col in enumerate(indices)
        )
        graph.save_fig(str((BASE / (name + ".png")).resolve()), width=1300)


def main():
    import originpro as op

    op.set_show(False)
    owned = PreviewProcess(op)
    try:
        run(op)
    finally:
        gc.collect()
        try:
            close_preview_origin(op)
        finally:
            owned.finish()


if __name__ == "__main__":
    main()
