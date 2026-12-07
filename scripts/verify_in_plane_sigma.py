"""Check the complete in-plane export in an owned Origin instance."""

import gc
import math
from unittest.mock import patch

from auto_origin.electrical import preprocess
from auto_origin.electrical_origin import import_electrical
from auto_origin.hall import HallSettings, prepare_hall
from auto_origin.hall_origin import HallJob, close_preview_origin
from auto_origin.mr import MRSettings, prepare_mr
from auto_origin.mr_origin import MRJob
from auto_origin.preview_process import PreviewProcess
from auto_origin.transport_origin import conductivity
from scripts.verify_cleaning_gui import demo


def verify(op):
    data = demo()
    plan = preprocess(data)
    dims = dict(thickness_mm=0.05, width_mm=1, geometry_mode="in_plane", points=101)
    hall = HallJob(
        plan.settings,
        {i.key: HallSettings(**dims, slope=0) for i in prepare_hall(plan)},
    )
    mr = MRJob(
        plan.settings,
        {i.key: MRSettings(**dims, length_mm=2) for i in prepare_mr(plan)},
    )
    with (
        patch("auto_origin.electrical_origin.attach_origin"),
        patch.object(op, "set_show"),
    ):
        result = import_electrical.__wrapped__(
            data, plan.settings, print, hall_job=hall, mr_job=mr
        )["电学数据处理"]
    assert len(result.sigma_sheets) == 1
    book = op.find_book("w", result.split_books["2K"])
    sigma = book["sigma"]
    for offset in (0, 5):
        expected = conductivity(
            book["MR"].to_list(19 + offset),
            book["Hall"].to_list(19 + offset),
            book["Hall"].to_list(20 + offset),
        )
        for col, values in zip((8, 9, 10), expected):
            actual = sigma.to_list(col + (4 if offset else 0))
            assert len(actual) == 101
            assert all(
                math.isfinite(a) and math.isclose(a, b, rel_tol=1e-8, abs_tol=1e-8)
                for a, b in zip(actual, values)
            )
    assert sigma.get_label(9, "L") == "sigma_xz"
    assert "rho_zz = rho_xx" in sigma.get_label(9, "C")
    names = {op.find_graph(name).lname for name in result.transport_graphs}
    assert names == {
        "HALLGraph",
        "MRGraph",
        "sigmaxxGraph",
        "sigmaxzGraph",
        "sigmaxzanomalGraph",
    }
    for name in ("sigmaxx", "sigmaxz", "sigmaxzanomal"):
        assert "rho_zz = rho_xx" in op.find_book("w", name)[0].get_label(1, "C")
    print(
        "IN_PLANE_SIGMA_PASS values, both branches, formulas, labels, five graphs",
        flush=True,
    )


def main():
    import originpro as op

    owned = None
    try:
        op.set_show(False)
        owned = PreviewProcess(op)
        verify(op)
    finally:
        gc.collect()
        try:
            close_preview_origin(op)
        finally:
            if owned:
                owned.finish()


if __name__ == "__main__":
    main()
