"""Manual integration check: creates a clearly named synthetic demo folder."""

import math
from copy import deepcopy
import sys
from pathlib import Path

import originpro as op
from originpro import config

from auto_origin.core import calculate_sample, read_dat
from auto_origin.magnetism import calculate_columns, select_magnetic
from auto_origin.origin import import_measurements

sample = calculate_sample("Fe2Co3(O0.8S0.2)4", "10", "mg")
magnetic = select_magnetic(sample, "Fe")
data = []
for temperature in [2, 5, 10, 20, 100]:
    item = deepcopy(read_dat(Path(sys.argv[1])))
    item.temperature = temperature
    if temperature == 5:
        item.rows = item.rows[:2]
    if temperature == 10:
        item.rows[1][4] = ""
    data.append(item)
result = import_measurements(data, sample, magnetic)

assert not bool(config.po), "Origin connection was not released"
assert config._OBJS_COUNT[0] == 0, "Origin object references remain"
op.attach()  # Reconnect only for this verification script, then detach below.
summary = op.find_book("w", result.summary_book)
sheet = summary[0]
assert summary.lname == "MH"
assert sheet.cols == 34
for index, (item, name) in enumerate(zip(data, result.raw_books)):
    book = op.find_book("w", name)
    assert book.lname == f"M-H-{item.temperature:g}K"
    assert book.get_int("title") == 1
    assert op.pe.search(name) == result.folder
    assert len(book) == 1
    assert all(book[0].get_label(col, "C") == "" for col in range(book[0].cols))
    expected = calculate_columns(item, sample, magnetic)
    for offset in range(6):
        actual = sheet.to_list(index * 7 + offset)
        for value, target in zip(actual, expected[offset]):
            assert (
                math.isnan(value)
                if math.isnan(target)
                else math.isclose(value, target, rel_tol=1e-12, abs_tol=1e-15)
            )
        assert len(actual) >= len(expected[offset])
        assert all(math.isnan(value) for value in actual[len(expected[offset]) :])
    if index < 4:
        assert all(math.isnan(v) for v in sheet.to_list(index * 7 + 6))
assert all(sheet.get_label(col, "C") == "" for col in range(sheet.cols))
assert op.pe.search(summary.name) == result.folder
print("ORIGIN_PASS", result)
print("Synthetic demonstration only; not experimental data.")
op.detach()
