"""Build a separate annotated result project from the supplied OPJU."""

import gc
import hashlib
import json
import shutil
import sys
from pathlib import Path

import originpro as op

from auto_origin.hall import fit_branch_slopes
from auto_origin.transport_origin import plot_transport, write_sigma


def main():
    original = Path(sys.argv[1])
    target = Path("artifacts/UNTITLED_transport_updated.opju").resolve()
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    shutil.copy2(original, target)
    op.set_show(False)
    report = []
    try:
        op.open(str(target))
        books = [b for b in op.pages("w") if b.lname.endswith("K")]
        books.sort(key=lambda b: float(b.lname[:-1]))
        curves = {k: [] for k in ("HALL", "MR", "sigmaxx", "sigmaxy", "sigmaxyanomal")}
        for book in books:
            hall, mr = book["Hall"], book["MR"]
            single = not hall.to_list(22)
            grid = hall.to_list(17)
            slopes = fit_branch_slopes(
                grid, [hall.to_list(19)] + ([] if single else [hall.to_list(24)]), 7, 9
            )
            mean = sum(slopes) / len(slopes)
            for branch in range(1 if single else 2):
                col = 20 + 5 * branch
                expected = [v - mean * x for x, v in zip(grid, hall.to_list(col - 1))]
                hall.from_list(
                    col, expected, lname="anomalous", units="µΩ cm", axis="Y"
                )
                hall.set_formula(
                    col,
                    f"col({'T' if branch == 0 else 'Y'})-({mean:.17g})*col({'R' if branch == 0 else 'W'})",
                )
                assert (
                    max(abs(a - b) for a, b in zip(hall.to_list(col), expected)) < 1e-10
                )
            sigma = write_sigma(book, hall, mr, single=single)
            for branch in range(1 if single else 2):
                label = book.lname + ("" if branch == 0 else " branch2")
                for name, sheet, x, y, unit in [
                    ("HALL", hall, 17 + 5 * branch, 19 + 5 * branch, "µΩ cm"),
                    ("MR", mr, 17 + 5 * branch, 20 + 5 * branch, "%"),
                    ("sigmaxx", sigma, 0, 8 + 4 * branch, "S/m"),
                    ("sigmaxy", sigma, 0, 9 + 4 * branch, "S/cm"),
                    ("sigmaxyanomal", sigma, 0, 10 + 4 * branch, "S/cm"),
                ]:
                    curves[name].append((label, sheet, x, y, unit))
            report.append(dict(temperature=book.lname, slopes=slopes, mean=mean))
            print("UPDATED", book.lname, mean, flush=True)
        # Refresh existing ANE snapshot so it remains consistent with new fits.
        ane = op.find_book("w", "ANE")[0]
        index = op.find_book("w", "Book21")["ANE_Index"]
        for temp, col in zip(index.to_list(1), index.to_list(4)):
            book = next(b for b in books if b.lname == f"{temp:g}K")
            source = 20 if int(col) % 2 == 0 else 25
            ane.from_list(int(col) - 1, book["Hall"].to_list(source))
        for name, ylabel in [
            ("HALL", "Hall resistivity (µΩ cm)"),
            ("MR", "MR (%)"),
            ("sigmaxx", "sigma_xx (S/m)"),
            ("sigmaxy", "sigma_xy (S/cm)"),
            ("sigmaxyanomal", "Anomalous sigma_xy (S/cm)"),
        ]:
            graph = plot_transport(name, curves[name], ylabel)
            g = op.find_graph(graph)
            assert len(g[0].plot_list()) == 29
            if name in ("HALL", "sigmaxyanomal"):
                g.save_fig(
                    str(Path("artifacts", name + "_updated.png").resolve()),
                    type="png",
                    width=1400,
                )
        fit = op.find_book("w", "Book21").add_sheet("Hall_Fit")
        for col, label, values in [
            (0, "Temperature", [r["temperature"] for r in report]),
            (1, "Branch 1 slope", [r["slopes"][0] for r in report]),
            (
                2,
                "Branch 2 slope",
                [
                    r["slopes"][1] if len(r["slopes"]) > 1 else float("nan")
                    for r in report
                ],
            ),
            (3, "Mean slope", [r["mean"] for r in report]),
        ]:
            fit.from_list(col, values, lname=label, axis="N")
        assert op.save(str(target))
        Path("artifacts/updated_fit_audit.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        assert hashlib.sha256(original.read_bytes()).hexdigest() == digest
        print("SAVED", target, flush=True)
        hall = mr = sigma = sheet = book = ane = index = fit = g = None
        books.clear()
        curves.clear()
        gc.collect()
    finally:
        op.exit()


if __name__ == "__main__":
    main()
