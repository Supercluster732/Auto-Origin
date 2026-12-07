"""Manual synthetic integration check for simultaneous MH and MT processing."""

import math
import tkinter as tk
import sys
from pathlib import Path

import originpro as op
from originpro import config

from auto_origin.batch import group_measurements, load_all
from auto_origin.core import calculate_sample
from auto_origin.gui import App
from auto_origin.labels import summary_labels
from auto_origin.magnetism import calculate_columns, select_magnetic
from auto_origin.mt import calculate_mt_columns, mt_info
from auto_origin.origin import import_batch

paths = [Path(p) for p in sys.argv[1:]]
data = load_all(paths)
sample = calculate_sample("Fe2O3", "10", "mg")
magnetic = select_magnetic(sample)
results = import_batch(data, sample, magnetic)

assert not bool(config.po), "Origin connection was not released"
assert config._OBJS_COUNT[0] == 0, "Origin object references remain"
op.attach()  # Reconnect only for this verification script, then detach below.
assert set(results) == {"MH", "MT"}
assert len({result.folder for result in results.values()}) == 1
groups = group_measurements(data)
for kind, result in results.items():
    width = 6 if kind == "MH" else 8
    sheet = op.find_book("w", result.summary_book)[0]
    assert sheet.cols == len(groups[kind]) * (width + 1) - 1
    for name in [*result.raw_books, result.summary_book]:
        assert op.pe.search(name) == result.folder
    for i, item in enumerate(groups[kind]):
        info = mt_info(item.path) if kind == "MT" else None
        labels = summary_labels(
            kind,
            item.temperature,
            info.protocol if info else None,
            info.field_oe if info else None,
            "+".join(magnetic.elements),
            sample=sample,
        )
        for row, expected_labels in zip(("L", "U", "C"), labels):
            assert [
                sheet.get_label(i * (width + 1) + j, row) for j in range(width)
            ] == expected_labels
        expected = (calculate_columns if kind == "MH" else calculate_mt_columns)(
            item, sample, magnetic
        )
        for j, values in enumerate(expected):
            actual = sheet.to_list(i * (width + 1) + j)
            assert len(actual) >= len(values)
            for value, target in zip(actual, values):
                assert (
                    math.isnan(value)
                    if math.isnan(target)
                    else math.isclose(value, target, rel_tol=1e-12, abs_tol=1e-15)
                )
    assert all(math.isnan(v) for v in sheet.to_list(width))
    graph = op.find_graph(result.figure)
    assert graph.lname == ("MHfigure" if kind == "MH" else "χTfigure")
    assert op.pe.search(graph.name) == result.folder
    assert len(graph[0].plot_list()) == len(groups[kind])
    for plot in graph[0].plot_list():
        op.lt_exec(
            f"range checkplot={plot.lt_range()}; get checkplot -w plotcheckwidth;"
        )
        assert op.lt_float("plotcheckwidth") == 1250  # 2.5 pt, stored as 500 units/pt.
root = tk.Tk()
root.withdraw()
app = App(root)
assert not hasattr(app, "mode")
app.load(paths)
assert len(app.table.get_children()) == 4
assert "MH 2" in app.status.get() and "MT 2" in app.status.get()
app.formula.set("Fe2O3")
app.mass.set("10")
assert app.get_sample().moles > 0
assert app.magnetic.get() == "Fe"
root.destroy()
print("MIXED_ORIGIN_AND_GUI_PASS", results)
print("Synthetic data only. Not experimental results.")
op.detach()
