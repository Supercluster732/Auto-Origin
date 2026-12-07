"""Inspect ANE worksheet structure and formulas in a separate Origin instance."""

import json
import sys
from pathlib import Path

import originpro as op


def main():
    path = Path(sys.argv[1]).resolve()
    op.set_show(False)
    try:
        op.open(str(path), readonly=True)
        report = {}
        for page in op.pages():
            if getattr(page, "lname", ""):
                name = page.lname
            else:
                name = page.name
            if hasattr(page, "__iter__"):
                names = [s.name for s in page]
            else:
                names = []
            print("PAGE", page.name, name, names, flush=True)
        for book_name in (
            "A2K",
            "A4K",
            "A30K",
            "A300K",
            "ANE",
            "HALL",
            "MR",
            "sigmaxy",
            "sigmaxyanomal",
            "sigmaxx",
            "rhoxx",
        ):
            book = op.find_book("w", book_name)
            if book is None:
                continue
            print("BOOK", book_name, [s.name for s in book], flush=True)
            for sheet in book:
                if (
                    book_name.startswith("A")
                    and book_name != "ANE"
                    and not (
                        "ane" in sheet.name.lower() or sheet.name.lower() == "sigma"
                    )
                ):
                    continue
                cols = []
                for i in range(sheet.cols):
                    values = sheet.to_list(i)
                    cols.append(
                        {
                            "index": i,
                            "label": sheet.get_label(i, "L"),
                            "units": sheet.get_label(i, "U"),
                            "formula": sheet.obj.Columns(i).GetStrProp("formula"),
                            "values": values,
                        }
                    )
                report[f"{book_name}/{sheet.name}"] = cols
                print(
                    "SHEET", book_name, sheet.name, sheet.rows, sheet.cols, flush=True
                )
                for c in cols:
                    values = c["values"]
                    print(
                        c["index"],
                        c["label"],
                        c["units"],
                        c["formula"],
                        values[:3],
                        values[len(values) // 2 : len(values) // 2 + 1],
                        flush=True,
                    )
        Path("artifacts/ane_reference.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        sheet = book = None
    finally:
        op.exit()


if __name__ == "__main__":
    main()
