"""Read a project in a private Origin instance, leaving the source unchanged."""

import gc
import json
import sys
from pathlib import Path

import originpro as op

from auto_origin.hall_origin import close_preview_origin
from auto_origin.preview_process import PreviewProcess


def main():
    op.set_show(False)
    owned = None
    try:
        owned = PreviewProcess(op)
        if not op.open(str(Path(sys.argv[1]).resolve()), readonly=True):
            raise RuntimeError("Project open failed")
        result = {}
        for book in op.pages("w"):
            print("BOOK", book.name, book.lname, flush=True)
            for sheet in book:
                columns = []
                for i in range(sheet.cols):
                    columns.append(
                        dict(
                            label=sheet.get_label(i, "L"),
                            units=sheet.get_label(i, "U"),
                            formula=sheet.obj.Columns(i).GetStrProp("formula"),
                            values=sheet.to_list(i),
                        )
                    )
                result[book.name + "/" + sheet.name] = dict(
                    label=book.lname, columns=columns
                )
                print("SHEET", sheet.name, sheet.rows, sheet.cols, flush=True)
        Path(sys.argv[2]).write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8"
        )
        sheet = book = None
        gc.collect()
    finally:
        try:
            close_preview_origin(op)
        finally:
            if owned is not None:
                owned.finish()


if __name__ == "__main__":
    main()
