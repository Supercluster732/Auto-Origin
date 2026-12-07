"""Private Origin verification using a supplied DAT. Example thickness, not a measurement."""

import json
import math
import sys
from pathlib import Path

from auto_origin.electrical import load_electrical, preprocess
from auto_origin.hall import HallInput, HallSettings, prepare_hall
from auto_origin.hall_origin import calculate_sheet, write_hall


def main():
    import originpro as op
    from originpro import config

    data = load_electrical([Path(sys.argv[1])])
    inputs = prepare_hall(preprocess(data))
    settings = HallSettings(thickness_mm=0.2, slope_mode="fit")
    report = []
    try:
        for item in inputs:
            book = op.new_book("w", lname=f"{item.temperature:g}K")
            book.set_int("title", 1)
            sheet_name = write_hall(book, item, settings)
            sheet = book[sheet_name]
            assert sheet.cols == 26
            assert sheet.to_list(0)[: len(item.down[0])] == item.down[0]
            assert sheet.to_list(2)[: len(item.up[0])] == item.up[0]
            for left, right in [(8, 12), (10, 14)]:
                if (left == 8 and item.down[0]) or (left == 10 and item.up[0]):
                    assert sheet.to_list(left)[: settings.points] == list(
                        reversed(sheet.to_list(right)[: settings.points])
                    )
                    assert all(
                        math.isfinite(v)
                        for v in sheet.to_list(left + 1)[: settings.points]
                    )
            for i in (17, 18, 19, 20):
                assert len(sheet.to_list(i)) >= settings.points
                assert all(
                    math.isfinite(v) for v in sheet.to_list(i)[: settings.points]
                )
            record = {
                "temperature": item.temperature,
                "single": item.single,
                "down": len(item.down[0]),
                "up": len(item.up[0]),
                "sheet": sheet.name,
            }
            print(record, flush=True)
            report.append(record)
        reference = Path("artifacts/hall_reference.json")
        if reference.exists():
            ref = json.loads(reference.read_text(encoding="utf-8"))["A2K"]
            item = HallInput(
                "reference",
                2,
                "reference AB/CD",
                (ref[0]["values"], ref[1]["values"]),
                (ref[2]["values"], ref[3]["values"]),
                "reference",
            )
            sheet = op.new_sheet("w", lname="ReferenceComparison")
            result = calculate_sheet(
                sheet, item, HallSettings(thickness_mm=0.2, slope=0.032815)
            )
            errors = {
                str(i + 1): max(
                    abs(a - b)
                    for a, b in zip(result["columns"][i], ref[i]["values"])
                    if math.isfinite(a) and math.isfinite(b)
                )
                for i in (5, 7, 9, 11, 18, 19, 20, 23, 24, 25)
            }
            print("REFERENCE_MAX_ABS_ERRORS", errors, flush=True)
        Path("artifacts/hall_verification.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        print("HALL_ORIGIN_PASS", len(report), flush=True)
    finally:
        book = sheet = None
        config.po.Exit()


if __name__ == "__main__":
    main()
