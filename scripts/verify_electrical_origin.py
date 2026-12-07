"""Import supplied DAT files and read back Origin values; adds books, never saves."""

import math
import sys
from pathlib import Path

from auto_origin.electrical import field_column, load_electrical, preprocess
from auto_origin.electrical_origin import import_electrical, output_columns


def main():
    data = load_electrical([Path(p) for p in sys.argv[1:]])
    plan = preprocess(data)
    result = import_electrical(data, progress=lambda m: print(m, flush=True))[
        "电学数据处理"
    ]
    import originpro as op

    op.attach()
    try:
        for item, name in zip(data, result.raw_books):
            book = op.find_book("w", name)
            assert book[0].cols == len(item.headers)
            assert op.pe.search(name) == result.folder
            assert book[0].to_list(field_column(item))[: len(item.rows)] == item.column(
                field_column(item)
            )
        for i, seg in enumerate(plan.segments, 1):
            key = f"{seg.temperature:.8g}K" if seg.kind == "Field" else seg.kind
            book = op.find_book("w", result.split_books[key])
            assert book.lname == key
            sheet = book[f"F{seg.source + 1}_S{i}"]
            item = data[seg.source]
            columns = output_columns(item, seg.kind)
            assert sheet.cols == len(columns)
            for col, source_col in enumerate(columns):
                actual = sheet.to_list(col)[: seg.stop - seg.start]
                expected = item.column(source_col)[seg.start : seg.stop]
                assert len(actual) == len(expected)
                assert all(
                    a == e or (isinstance(e, float) and math.isnan(e) and math.isnan(a))
                    for a, e in zip(actual, expected)
                )
            print(key, seg.start + 1, seg.stop, seg.stop - seg.start, flush=True)
        print("ORIGIN_ELECTRICAL_PASS", result, flush=True)
    finally:
        book = sheet = None
        op.detach()


if __name__ == "__main__":
    main()
