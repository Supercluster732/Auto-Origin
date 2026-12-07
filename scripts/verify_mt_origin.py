"""Creates synthetic MT workbooks in the current Origin project, without saving."""

import math
import sys
from pathlib import Path

import originpro as op
from originpro import config

from auto_origin.core import calculate_sample
from auto_origin.magnetism import select_magnetic
from auto_origin.mt import calculate_mt_columns, discover_mt, load_mt, mt_info
from auto_origin.origin import import_measurements

data = load_mt(discover_mt(Path(sys.argv[1])))
sample = calculate_sample("Fe2O3", "10", "mg")
magnetic = select_magnetic(sample)
result = import_measurements(data, sample, magnetic, mode="MT")

assert not bool(config.po), "Origin connection was not released"
assert config._OBJS_COUNT[0] == 0, "Origin object references remain"
op.attach()  # Reconnect only for this verification script, then detach below.
summary = op.find_book("w", result.summary_book)
assert summary.lname == "MT"
assert op.pe.search(summary.name) == result.folder
sheet = summary[0]
assert sheet.cols == 17
for index, (item, name) in enumerate(zip(data, result.raw_books)):
    book = op.find_book("w", name)
    assert book.lname == mt_info(item.path).name
    assert book.get_int("title") == 1
    assert op.pe.search(name) == result.folder
    assert all(book[0].get_label(i, "C") == "" for i in range(book[0].cols))
    expected = calculate_mt_columns(item, sample, magnetic)
    for offset in range(8):
        actual = sheet.to_list(index * 9 + offset)
        assert len(actual) >= len(expected[offset])
        for value, target in zip(actual, expected[offset]):
            assert (
                math.isnan(value)
                if math.isnan(target)
                else math.isclose(value, target, rel_tol=1e-12, abs_tol=1e-15)
            )
        assert all(math.isnan(v) for v in actual[len(expected[offset]) :])
assert all(math.isnan(v) for v in sheet.to_list(8))
assert all(sheet.get_label(i, "C") == "" for i in range(sheet.cols))
assert sheet.obj[4].GetStrProp("formula") == "col(D)/500"
assert sheet.obj[16].GetStrProp("formula") == "col(N)*col(J)"
print("MT_ORIGIN_PASS", result)
print("Synthetic data only. Not experimental results.")
op.detach()
