"""Read the user's reference project in a separate, read-only Origin instance."""

import json
import sys
from pathlib import Path

import originpro as op
from originpro import config


def main():
    op.set_show(False)
    try:
        op.open(str(Path(sys.argv[1]).resolve()), readonly=True)
        result = {}
        for name in ("A2K", "A30K"):
            book = op.find_book("w", name)
            sheet = book["MR"]
            columns = []
            for i in range(sheet.cols):
                columns.append(
                    {
                        "index": i,
                        "label": sheet.get_label(i, "L"),
                        "units": sheet.get_label(i, "U"),
                        "formula": sheet.obj.Columns(i).GetStrProp("formula"),
                        "values": sheet.to_list(i),
                    }
                )
            result[name] = columns
            print(name, flush=True)
            for c in columns:
                values = c["values"]
                print(
                    {k: v for k, v in c.items() if k != "values"},
                    values[:3],
                    values[len(values) // 2 : len(values) // 2 + 1],
                    flush=True,
                )
        Path("artifacts/mr_reference.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        sheet = book = None
    finally:
        config.po.Exit()


if __name__ == "__main__":
    main()
