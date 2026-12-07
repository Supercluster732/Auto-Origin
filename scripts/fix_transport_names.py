"""Repair graph metadata in a separate copy and verify after reopening."""

import gc
import shutil
from pathlib import Path

import originpro as op

NAMES = ("HALL", "MR", "sigmaxx", "sigmaxy", "sigmaxyanomal")


def main():
    source = Path("artifacts/UNTITLED_transport_updated.opju").resolve()
    target = Path("artifacts/UNTITLED_transport_names_fixed.opju").resolve()
    shutil.copy2(source, target)
    op.set_show(False)
    try:
        op.open(str(target))
        snapshots = {}
        for name in NAMES:
            book = next(b for b in op.pages("w") if b.lname == name)
            sheet = book[0]
            entries = []
            records = []
            for i, col in enumerate(range(1, sheet.cols, 2)):
                label = sheet.get_label(col, "L")
                records.append((col + 1, label, sheet.get_label(col, "C")))
                sheet.set_label(col, "", "C")
                sheet.set_label(col, label.replace(" branch2", "1"), "L")
                if not label.endswith(" branch2"):
                    entries.append(rf"\l({i + 1}) {label}")
            index = book.add_sheet("Source_Index")
            for col, label in enumerate(("Summary Y column", "Curve", "Source")):
                index.from_list(col, [r[col] for r in records], lname=label, axis="N")
            graph = next(g for g in op.pages("g") if g.lname == name + "Graph")
            graph.set_int("legendtranslationmode", 4)
            graph.set_int("legendupdatemode", 2)
            legend = graph[0].label("Legend")
            legend.text = "\n".join(entries)
            snapshots[name] = legend.text
            assert len(entries) == 19
            print("FIXED", name, flush=True)
        assert op.save(str(target))
        sheet = index = book = graph = legend = None
        gc.collect()
        op.new()
        op.open(str(target), readonly=True)
        for name in NAMES:
            graph = next(g for g in op.pages("g") if g.lname == name + "Graph")
            graph.activate()
            legend = graph[0].label("Legend")
            assert legend.text == snapshots[name], (name, legend.text)
            assert graph.get_int("legendupdatemode") == 2
            assert graph.get_int("legendtranslationmode") == 4
            book = next(b for b in op.pages("w") if b.lname == name)
            assert all(
                book[0].get_label(c, "C") == "" for c in range(1, book[0].cols, 2)
            )
            if name == "sigmaxyanomal":
                graph.save_fig(
                    str(Path("artifacts/transport_names_verified.png").resolve()),
                    type="png",
                    width=1400,
                )
        print("REOPEN_NAMES_PASS", target, flush=True)
        book = graph = legend = None
        gc.collect()
    finally:
        op.exit()


if __name__ == "__main__":
    main()
