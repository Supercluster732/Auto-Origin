"""Verify all supplied MR sweeps and compare with a previously extracted OPJU.

Uses a private Origin instance and example geometry solely for verification.
"""

import json
import math
import sys
from pathlib import Path

from auto_origin.electrical import load_electrical, preprocess
from auto_origin.hall import HallInput
from auto_origin.mr import MRSettings, prepare_mr
from auto_origin.mr_origin import calculate_sheet, write_mr


def numeric(values):
    return [float(v) if str(v).strip() else math.nan for v in values]


def main():
    import originpro as op
    from originpro import config

    settings = MRSettings(thickness_mm=0.2, width_mm=0.874, length_mm=1.005)
    inputs = prepare_mr(preprocess(load_electrical([Path(sys.argv[1])])))
    report = {"sweeps": [], "reference": {}}
    try:
        op.set_show(False)
        for item in inputs:
            book = op.new_book("w", lname=f"{item.temperature:g}K")
            name = write_mr(book, item, settings)
            sheet = book[name]
            assert sheet.cols == 26
            for index, branch in zip((0, 2), item.layout_branches()):
                assert sheet.to_list(index)[: len(branch[0])] == branch[0]
            for index, reverse in ((8, 12), (10, 14)):
                assert sheet.to_list(index)[: settings.points] == list(
                    reversed(sheet.to_list(reverse)[: settings.points])
                )
            for index in (17, 18, 19, 20) + (() if item.single else (22, 23, 24, 25)):
                assert all(
                    math.isfinite(v) for v in sheet.to_list(index)[: settings.points]
                )
                assert sheet.obj.Columns(index).GetStrProp("formula")
            assert abs(sheet.to_list(20)[1800]) < 1e-12
            if item.single:
                for index in range(22, 26):
                    assert not sheet.to_list(index)
                    assert not sheet.obj.Columns(index).GetStrProp("formula")
            record = {
                "temperature": item.temperature,
                "single": item.single,
                "sheet": name,
            }
            report["sweeps"].append(record)
            print(record, flush=True)
        reference = Path("artifacts/mr_reference.json")
        if reference.exists():
            for key, ref in json.loads(reference.read_text(encoding="utf-8")).items():
                down = (numeric(ref[0]["values"]), numeric(ref[1]["values"]))
                single = key == "A30K"
                up = (
                    ([], [])
                    if single
                    else (numeric(ref[2]["values"]), numeric(ref[3]["values"]))
                )
                item = HallInput(
                    "reference", 30 if single else 2, key, down, up, "reference"
                )
                sheet = op.new_sheet("w", lname=f"MRReference_{key}")
                result = calculate_sheet(sheet, item, settings)
                mapping = (
                    [(5, 3), (9, 5), (13, 7), (18, 9), (19, 10), (20, 11)]
                    if single
                    else [(i, i) for i in (5, 7, 9, 11, 18, 19, 20, 23, 24, 25)]
                )
                errors = {}
                for actual_index, ref_index in mapping:
                    expected = numeric(ref[ref_index]["values"])
                    actual = result["columns"][actual_index]
                    assert len(actual) == len(expected)
                    pairs = [
                        (a, b)
                        for a, b in zip(actual, expected)
                        if math.isfinite(a) and math.isfinite(b)
                    ]
                    error = max(abs(a - b) for a, b in pairs)
                    assert error < 1e-8, (key, actual_index, error)
                    errors[str(actual_index + 1)] = error
                report["reference"][key] = errors
                print("REFERENCE_MAX_ABS_ERRORS", key, errors, flush=True)
        Path("artifacts/mr_verification.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        print("MR_ORIGIN_PASS", len(inputs), flush=True)
    finally:
        sheet = book = None
        config.po.Exit()


if __name__ == "__main__":
    main()
