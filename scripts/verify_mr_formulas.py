"""Evaluate stored MR formulas in Origin, including an even-sized grid."""

import math
from pathlib import Path

from auto_origin.electrical import load_electrical, preprocess
from auto_origin.mr import MRSettings, prepare_mr
from auto_origin.mr_origin import calculate_sheet


def main():
    import originpro as op

    inputs = prepare_mr(
        preprocess(load_electrical([Path("artifacts/hall_reference_raw.dat")]))
    )
    sheet = None
    try:
        op.set_show(False)
        for index, points in ((0, 3601), (10, 3600)):
            item = inputs[index]
            settings = MRSettings(
                points=points, thickness_mm=0.2, width_mm=0.874, length_mm=1.005
            )
            sheet = op.new_sheet("w", lname="MRFormulaCheck")
            result = calculate_sheet(sheet, item, settings)
            errors = {}
            for col in sorted(result["formulas"]):
                letter = chr(ord("A") + col)
                sheet.lt_exec(f"col({letter})={result['formulas'][col]};")
                actual = sheet.to_list(col)[:points]
                assert len(actual) == points
                assert all(math.isfinite(v) for v in actual)
                errors[letter] = max(
                    abs(a - b) for a, b in zip(actual, result["columns"][col])
                )
                assert errors[letter] < 1e-9, (letter, errors[letter])
            print("MR_FORMULAS_PASS", item.temperature, points, errors, flush=True)
    finally:
        sheet = None
        op.exit()


if __name__ == "__main__":
    main()
