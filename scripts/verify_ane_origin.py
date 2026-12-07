"""Verify the reference-style ANE anomalous Hall summary in private Origin."""

import json
import math
from pathlib import Path

from auto_origin import electrical_origin
from auto_origin.ane_origin import from_hall_sheet, write_ane
from auto_origin.electrical import load_electrical, preprocess
from auto_origin.hall import HallInput, HallSettings, prepare_hall
from auto_origin.hall_origin import HallJob, write_hall


def numeric(values):
    return [float(v) if str(v).strip() else math.nan for v in values]


def main():
    import originpro as op

    reference = json.loads(
        Path("artifacts/ane_reference.json").read_text(encoding="utf-8")
    )
    hall_reference = json.loads(
        Path("artifacts/hall_reference.json").read_text(encoding="utf-8")
    )
    summary_reference = reference["ANE/Sheet1"]
    transverse_reference = reference["HALL/Sheet1"]
    data = load_electrical([Path("artifacts/hall_reference_raw.dat")])
    plan = preprocess(data)
    items = [item for item in prepare_hall(plan) if not item.single]
    assert len(items) == 10
    settings = {
        item.key: HallSettings(
            thickness_mm=0.2,
            slope=(
                transverse_reference[1 + 2 * i]["values"][0]
                - summary_reference[1 + 2 * i]["values"][0]
            )
            / -9,
        )
        for i, item in enumerate(items)
    }
    job = HallJob(plan.settings, settings, include_single=False)
    original_attach = electrical_origin.attach_origin
    original_show = op.set_show
    book = sheet = None
    try:
        original_show(False)
        electrical_origin.attach_origin = lambda _: None
        op.set_show = lambda _: None
        result = electrical_origin.import_electrical.__wrapped__(
            data, plan.settings, hall_job=job, ane_summary=True
        )["电学数据处理"]
        assert len(result.hall_sheets) == 10
        book = op.find_book("w", result.ane_book)
        sheet = book[0]
        assert book.lname == "ANE" and sheet.cols == 21
        graph = op.find_graph(result.ane_graph)
        assert graph.lname == "ANEGraph" and len(graph[0].plot_list()) == 20
        assert sheet.to_list(0) == summary_reference[0]["values"]
        for i, item in enumerate(items):
            hall = op.find_book("w", result.split_books[f"{item.temperature:g}K"])[
                "Hall"
            ]
            for target, source in ((1 + 2 * i, 20), (2 + 2 * i, 25)):
                assert (
                    sheet.get_label(target, "L") == summary_reference[target]["label"]
                )
                assert sheet.to_list(target) == hall.to_list(source)
        index = op.find_book("w", result.manifest_book)["ANE_Index"]
        assert index.rows == 20
        # Exact reference check with the manually selected source branches.
        branch = hall_reference["A2K"]
        reference_item = HallInput(
            "reference",
            2,
            "reference",
            (numeric(branch[0]["values"]), numeric(branch[1]["values"])),
            (numeric(branch[2]["values"]), numeric(branch[3]["values"])),
            "reference",
        )
        source = op.new_book("w", lname="ANEReferenceSource")
        hall_sheet = source[write_hall(source, reference_item, settings[items[0].key])]
        curve = from_hall_sheet(hall_sheet, reference_item, 3601)
        reference_book = op.new_book("w", lname="ANEReferenceCheck")
        write_ane(reference_book, [curve])
        errors = [
            max(
                abs(a - b)
                for a, b in zip(
                    reference_book[0].to_list(col), summary_reference[col]["values"]
                )
            )
            for col in (1, 2)
        ]
        assert max(errors) < 1e-10, errors
        print(
            "ANE_ORIGIN_PASS",
            len(items),
            sheet.cols,
            len(graph[0].plot_list()),
            "reference_errors",
            errors,
            flush=True,
        )
    finally:
        electrical_origin.attach_origin = original_attach
        op.set_show = original_show
        source = reference_book = reference_item = curve = hall_sheet = index = graph = None
        book = sheet = None
        op.exit()


if __name__ == "__main__":
    main()
