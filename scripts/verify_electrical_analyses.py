"""Private Origin integration check for RT + Hall + MR in shared books."""

import json
from pathlib import Path

from auto_origin import electrical_origin
from auto_origin.electrical import load_electrical, preprocess
from auto_origin.hall import HallSettings, prepare_hall
from auto_origin.hall_origin import HallJob
from auto_origin.mr import MRSettings, prepare_mr
from auto_origin.mr_origin import MRJob


def main():
    import originpro as op
    from originpro import config

    data = load_electrical([Path("artifacts/hall_reference_raw.dat")])
    plan = preprocess(data)
    hall = HallJob(
        plan.settings,
        {
            i.key: HallSettings(thickness_mm=0.2, slope_mode="fit")
            for i in prepare_hall(plan)
        },
    )
    mr = MRJob(
        plan.settings,
        {
            i.key: MRSettings(thickness_mm=0.2, width_mm=0.874, length_mm=1.005)
            for i in prepare_mr(plan)
        },
    )
    original_attach = electrical_origin.attach_origin
    original_show = op.set_show
    try:
        # Do not attach, show, save or close any of the user's projects.
        original_show(False)
        electrical_origin.attach_origin = lambda _: None
        op.set_show = lambda _: None
        result = electrical_origin.import_electrical.__wrapped__(
            data,
            plan.settings,
            print,
            hall_job=hall,
            mr_job=mr,
            ane_summary=True,
        )["电学数据处理"]
        assert op.find_graph(result.rt_graph).lname == "RTGraph"
        assert (
            len(op.find_graph(result.rt_graph)[0].plot_list())
            == op.find_book("w", result.split_books["RT"])["Summary"].cols // 2
        )
        assert op.find_book("w", result.ane_book).lname == "AHE"
        assert op.find_graph(result.ane_graph).lname == "AHEGraph"
        assert len(result.hall_sheets) == len(result.mr_sheets) == 19
        assert result.unassigned_rows == 0
        assert len(result.transport_graphs) == 6
        assert len(result.sigma_sheets) == 19
        for graph_name in result.transport_graphs:
            graph = op.find_graph(graph_name)
            assert graph is not None
            summary = op.find_book("w", graph.lname.removesuffix("Graph"))[0]
            assert summary.cols == 30
            assert (
                summary.to_list(0) == [-9 + i * 0.005 for i in range(3601)]
                or len(summary.to_list(0)) == 3601
            )
        for temperature in plan.temperatures:
            name = f"{temperature:.8g}K"
            book = op.find_book("w", result.split_books[name])
            assert book.lname == name
            assert book[0].cols == 3
            assert book["Hall"].cols == book["MR"].cols == 26
            from auto_origin.transport_origin import conductivity

            sigma = book["sigma"]
            expected = conductivity(
                book["MR"].to_list(19),
                book["Hall"].to_list(19),
                book["Hall"].to_list(20),
            )
            for col, values in zip((8, 9, 10), expected):
                actual = sigma.to_list(col)
                assert len(actual) == len(values)
                assert all(
                    abs(a - b) < max(1e-8, abs(b) * 1e-10)
                    for a, b in zip(actual, values)
                )
        assert op.find_book("w", result.split_books["RT"])[0].cols == 2
        manifest = op.find_book("w", result.manifest_book)
        assert manifest["Hall_Settings"].rows > 19
        assert manifest["MR_Settings"].rows > 19
        assert manifest["Hall_Fit"].rows == 19
        fit = manifest["Hall_Fit"]
        assert fit.cols >= 13
        import math

        for row in range(19):
            slopes = [fit.to_list(c)[row] for c in range(2, 6)]
            slopes = [v for v in slopes if math.isfinite(v)]
            assert len(slopes) == (4 if row < 10 else 2)
            assert abs(sum(slopes) / len(slopes) - fit.to_list(10)[row]) < 1e-12
        Path("artifacts/electrical_analyses_verification.json").write_text(
            json.dumps(vars(result), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print("ELECTRICAL_HALL_MR_PASS", flush=True)
    finally:
        electrical_origin.attach_origin = original_attach
        op.set_show = original_show
        book = manifest = None
        config.po.Exit()


if __name__ == "__main__":
    main()
