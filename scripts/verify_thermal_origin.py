"""Round-trip thermal export in a private Origin instance."""

import gc
import json
import math
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import originpro as op

import auto_origin.thermal_origin as exporter
from auto_origin.hall_origin import close_preview_origin
from auto_origin.preview_process import PreviewProcess
from auto_origin.thermal import (
    ThermalSettings,
    background,
    discover_thermal,
    load_thermal,
    pair_thermal,
)


def main():
    data = load_thermal(discover_thermal(Path(sys.argv[1])))
    if "--small" in sys.argv:
        first = min(d.temperature for d in data)
        data = [d for d in data if d.temperature == first]
    exporter.attach_origin = lambda origin: origin.set_show(False)
    owned = None
    books = None
    graphs = None
    try:
        op.set_show(False)
        owned = PreviewProcess(op)
        result = exporter.import_thermal.__wrapped__(
            data,
            exporter.ThermalJob(ThermalSettings()),
            progress=lambda msg: print(msg, flush=True),
        )
        target = Path(
            f"artifacts/thermal_validation_{datetime.now():%Y%m%d_%H%M%S}.opju"
        ).resolve()
        assert op.save(str(target)), f"Save failed: {target}"
        assert op.open(str(target), readonly=True)
        books = {b.lname or b.name: b for b in op.pages("w")}
        for item in data:
            book = books[item.path.name]
            assert len(list(book)) == 1
            sheet = book[0]
            field = item.headers.index("Field (Oe)")
            assert sheet.to_list(field)[:2] == item.column(field)[:2]
        labels = {d.temperature: exporter.temperature_label(d) + "K" for d in data}
        temperatures = sorted(labels)
        pairs = pair_thermal(data)
        checks = []
        for t in temperatures:
            book = books[labels[t]]
            assert [s.name for s in book] == ["S", "N", "K1"]
            pair = next(
                p
                for p in pairs
                if p.temperature == t and p.start_t < 0 < p.end_t
            )
            main = data[pair.main]
            bg = background(data[pair.raw])
            assert math.isclose(
                book["S"].to_list(1)[0],
                main.column(main.headers.index("dT"))[0] - bg["dT"],
                abs_tol=1e-10,
            )
            assert math.isclose(
                book["S"].to_list(2)[0],
                main.column(main.headers.index("dV mean"))[0] - bg["dV"],
                abs_tol=1e-10,
            )
            assert math.isclose(
                book["N"].to_list(2)[0],
                main.column(main.headers.index("dN mean"))[0] - bg["dN"],
                abs_tol=1e-10,
            )
            s, n, k = book["S"].to_list(29), book["N"].to_list(30), book["K1"].to_list(9)
            assert all(math.isfinite(v) for values in (s, n, k) for v in values)
            assert max(abs(a - b) for a, b in zip(s, reversed(s))) < 1e-10
            assert max(abs(a + b) for a, b in zip(n, reversed(n))) < 1e-10
            checks.append({"temperature": t, "rows": len(s)})
        assert [s.name for s in books["TScan"]] == ["S", "N", "K1"]
        for kind in ("S", "N", "K1"):
            assert books["TScan"][kind].to_list(0) == temperatures
            for i, t in enumerate(temperatures):
                assert books["HScan"][kind].get_label(2 * i + 1, "L") == labels[t]
        graphs = list(op.pages("g"))
        assert len(graphs) == 6
        for i, graph in enumerate(graphs):
            plots = graph[0].plot_list()
            assert [p.group for p in plots] == (
                [1] + [2] * (len(plots) - 1) if len(plots) > 1 else [0]
            )
            assert graph.save_fig(
                str(target.with_name(f"thermal_graph_{i + 1}.png")), width=1200
            )
        Path("artifacts/thermal_latest.txt").write_text(str(target), encoding="utf-8")
        Path("artifacts/thermal_export_checks.json").write_text(
            json.dumps(checks, indent=2), encoding="utf-8"
        )
        Path("artifacts/thermal_validation_result.json").write_text(
            json.dumps(
                {k: vars(v) for k, v in result.items()}, ensure_ascii=False, indent=2
            ),
            encoding="utf-8",
        )
        print("ROUNDTRIP VERIFIED", target, flush=True)
    finally:
        books = graphs = None
        gc.collect()
        close_preview_origin(op)
        if owned:
            owned.finish()


if __name__ == "__main__":
    main()
