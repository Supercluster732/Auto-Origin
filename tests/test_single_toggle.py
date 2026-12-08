import math
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from auto_origin.core import Measurement
from auto_origin.electrical import preprocess
from auto_origin.electrical_origin import (
    import_electrical,
    output_columns,
    segment_output_columns,
)
from auto_origin.hall import (
    HallSettings,
    is_single_sweep,
    prepare_hall,
)
from auto_origin.hall_origin import HallJob
from auto_origin.hall_origin import calculate_sheet as calculate_hall_sheet
from auto_origin.mr import MRSettings, prepare_mr
from auto_origin.mr_origin import MRJob
from auto_origin.mr_origin import calculate_sheet as calculate_mr_sheet
from auto_origin.selection import require_review


def _make_measurement(
    rows,
    *,
    name="1.dat",
    headers=(
        "Temperature (K)",
        "Field (Oe)",
        "Resistance Ch1 (Ohms)",
        "Resistance Ch2 (Ohms)",
    ),
):
    return Measurement(Path(name), list(headers), rows, "utf-8", None)


def _fake_origin(monkeypatch):
    books = []
    monkeypatch.setattr(
        "auto_origin.transport_origin.plot_transport",
        lambda name, curves, ylabel: name + "Graph",
    )

    class Sheet:
        def __init__(self):
            self.columns = {}
            self.metadata = {}
            self.formulas = {}
            self.labels = {}
            self.name = "Data"
            self.cols = 0

        def from_list(self, index, values, **kwargs):
            self.columns[index] = list(values)
            self.metadata[index] = kwargs

        def to_list(self, col):
            return list(self.columns.get(col, []))

        def set_label(self, col, text, kind="C"):
            self.labels[col, kind] = text

        def set_formula(self, col, formula):
            self.formulas[col] = formula

        def get_book(self):
            return self._book

        def lt_exec(self, code):
            import re

            smooth = re.search(r"smooth iy:=\((\d+),(\d+)\).*oy:=\((\d+),(\d+)\)", code)
            if smooth:
                ix, iy, ox, oy = (int(g) - 1 for g in smooth.groups())
                self.columns[ox] = list(self.columns[ix])
                self.columns[oy] = list(self.columns[iy])
                return
            interp = re.search(
                r"interp1xy iy:=\((\d+),(\d+)\).*npts:=(\d+) xmin:=([-\d.eE+]+) xmax:=([-\d.eE+]+) oy:=\((\d+),(\d+)\)",
                code,
            )
            if interp:
                ix, iy = int(interp.group(1)) - 1, int(interp.group(2)) - 1
                npts = int(interp.group(3))
                xmin, xmax = float(interp.group(4)), float(interp.group(5))
                ox, oy = int(interp.group(6)) - 1, int(interp.group(7)) - 1
                grid = [
                    xmin + (xmax - xmin) * k / (npts - 1) for k in range(npts)
                ]
                ys = self.columns[iy]
                finite_y = [v for v in ys if math.isfinite(v)]
                base = finite_y[0] if finite_y else 1.0
                self.columns[ox] = grid
                self.columns[oy] = [base + 1e-4 * g for g in grid]

    class Book(list):
        def __init__(self, label):
            first = Sheet()
            first._book = self
            super().__init__([first])
            self.lname = label
            self.name = f"Book{len(books)}"

        def set_int(self, *args):
            pass

        def __getitem__(self, index):
            if isinstance(index, str):
                return next(sheet for sheet in self if sheet.name == index)
            return super().__getitem__(index)

        def add_sheet(self, name="Sheet"):
            sheet = Sheet()
            sheet._book = self
            sheet.name = name
            self.append(sheet)
            return sheet

    def new_book(kind, lname):
        book = Book(lname)
        books.append(book)
        return book

    op = SimpleNamespace(
        attach=Mock(),
        detach=Mock(),
        set_show=Mock(),
        new_book=new_book,
        pe=SimpleNamespace(
            cd=Mock(),
            root_folder=lambda: SimpleNamespace(path="/"),
            mkdir=lambda name: "/test",
        ),
    )
    plot_rt_mock = Mock(return_value=SimpleNamespace(name="RTGraph"))
    plot_ane_mock = Mock(return_value=SimpleNamespace(name="AHEGraph"))
    monkeypatch.setattr("auto_origin.electrical_origin.plot_rt", plot_rt_mock)
    monkeypatch.setattr("auto_origin.electrical_origin.plot_ane", plot_ane_mock)
    monkeypatch.setitem(sys.modules, "originpro", op)
    return op, books, plot_rt_mock, plot_ane_mock, Sheet


def test_field_direction_identifies_single_without_masking_bad_bidirectional():
    assert is_single_sweep([0, 20000, 40000, 60000, 90000])
    assert is_single_sweep([90000, 45000, 0, -45000, -90000])
    assert not is_single_sweep([90000, 0, -90000, 0, 90000])
    assert not is_single_sweep([0, 45000, 90000, 45000, 0])
    assert not is_single_sweep([0, 90000, 0, -90000, 0, 90000])
    assert not is_single_sweep([100.0, 100.2, 99.9, 100.1, 100.0])

    bidir_fields = [10000, 5000, 0, -5000, -10000, -5000, 0, 5000, 10000]
    good_bidir_rows = [
        ["2", str(b), str(10 + abs(b) * 1e-4), str(0.01 * b * 1e-3)]
        for b in bidir_fields
    ]

    # Diverse bad unidirectional sweeps: non-zero-crossing ramp, too few points/NaN,
    # non-numeric resistance, inf resistance, and missing Ch2 file.
    bad_single_cases = [
        [["300", str(b), "10", "0.1"] for b in [0, 2000, 4000, 6000, 10000]],
        [["200", str(b), "", ""] for b in [10000, 5000, 0, -5000, -10000]],
        [["150", str(b), "bad", "bad"] for b in [10000, 5000, 0, -5000, -10000]],
        [["120", str(b), "inf", "inf"] for b in [10000, 5000, 0, -5000, -10000]],
    ]
    rows = [row for block in bad_single_cases for row in block] + good_bidir_rows
    ch1_only_single = _make_measurement(
        [["80", str(b), "5.0"] for b in [0, 3000, 6000, 9000, 12000]],
        name="single_ch1.dat",
        headers=("Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"),
    )
    main_file = _make_measurement(rows, name="main.dat")
    plan = preprocess([ch1_only_single, main_file])

    # With include_single=True (default), validation MUST reject bad single sweeps.
    with pytest.raises(ValueError, match="缺少 Hall 通道"):
        prepare_hall(plan, include_single=True)
    with pytest.raises(ValueError, match="跨过零场"):
        prepare_mr(plan, include_single=True)

    # With include_single=False, bad single sweeps are skipped and key stays F2_S6!
    (hall_item,) = prepare_hall(plan, include_single=False)
    (mr_item,) = prepare_mr(plan, include_single=False)
    assert hall_item.key == mr_item.key == "F2_S6"
    assert not hall_item.single and not mr_item.single

    hall_cfg = HallSettings(
        thickness_mm=0.2, points=5, start_oe=-10000, end_oe=10000, slope_mode="off"
    )
    mr_cfg = MRSettings(
        thickness_mm=0.2, width_mm=1.0, length_mm=2.0, points=5, start_oe=-10000, end_oe=10000
    )
    assert len(HallJob(plan.settings, {"F2_S6": hall_cfg}, include_single=False).validate(plan)) == 1
    assert len(MRJob(plan.settings, {"F2_S6": mr_cfg}, include_single=False).validate(plan)) == 1

    # Retained bad BIDIRECTIONAL / multi-turn segments must NEVER be masked when include_single=False!
    bad_non_single_blocks = [
        # 1) Two-branch sweep whose return branch has all-NaN resistance (must use field direction first!).
        (
            [
                ["10", str(b), "10", "" if idx >= 5 else "0.1"]
                for idx, b in enumerate(bidir_fields)
            ],
            "至少需要 5 个有效电阻点",
        ),
        # 2) Two-branch pre-sweep + down-sweep where branch 1 does not cross zero.
        (
            [
                ["10", str(b), "10", "0.1"]
                for b in [0, 2500, 5000, 7500, 10000, 5000, 0, -5000, -10000]
            ],
            "跨过零场",
        ),
        # 3) Two-branch sweep with non-numeric resistance.
        (
            [
                ["10", str(b), "10", "corrupt" if idx == 6 else "0.1"]
                for idx, b in enumerate(bidir_fields)
            ],
            "非数值",
        ),
        # 4) Three-branch unreviewed multi-turn sweep.
        (
            [
                ["10", str(b), "10", "0.1"]
                for b in [0, 5000, 10000, 5000, 0, -5000, -10000, -5000, 0, 5000, 10000]
            ],
            "多次往返",
        ),
    ]
    for bad_rows, expected_msg in bad_non_single_blocks:
        bad_plan = preprocess([_make_measurement(bad_rows + good_bidir_rows)])
        with pytest.raises(ValueError, match=expected_msg):
            prepare_hall(bad_plan, include_single=False)
        with pytest.raises(ValueError, match=expected_msg):
            prepare_hall(bad_plan, allow_invalid_single=True)

    # Bidirectional file missing Ch2 must still fail even when include_single=False.
    bidir_no_ch2 = _make_measurement(
        [["2", str(b), "10"] for b in bidir_fields],
        headers=("Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"),
    )
    with pytest.raises(ValueError, match="缺少 Hall 通道"):
        prepare_hall(preprocess([bidir_no_ch2]), include_single=False)

    # Only unidirectional sweeps with include_single=False has no processable sweeps.
    only_single_plan = preprocess(
        [
            _make_measurement(
                [["2", str(b), "10", "0.1"] for b in [10000, 5000, 0, -5000, -10000]]
            )
        ]
    )
    for job_type in (HallJob, MRJob):
        assert job_type(only_single_plan.settings, {}, include_single=False).validate(
            only_single_plan
        ) == []


def test_single_enabled_preserves_existing_formulas(monkeypatch):
    _, _, _, _, sheet_cls = _fake_origin(monkeypatch)
    single_plan = preprocess(
        [
            _make_measurement(
                [
                    ["30", str(b), str(10 + abs(b) * 1e-4), str(0.02 * b * 1e-3)]
                    for b in [10000, 5000, 0, -5000, -10000]
                ]
            )
        ]
    )
    (hall_item,) = prepare_hall(single_plan, include_single=True)
    (mr_item,) = prepare_mr(single_plan, include_single=True)
    hsheet = sheet_cls()
    hall_res = calculate_hall_sheet(
        hsheet,
        hall_item,
        HallSettings(
            span=None,
            thickness_mm=0.2,
            points=5,
            start_oe=-10000,
            end_oe=10000,
            slope_mode="manual",
            slope=1.5,
        ),
    )
    assert hall_res["formulas"][17] == "col(I)/10000"
    assert hall_res["formulas"][18] == "(col(J)-col(N))/2"
    assert 22 not in hall_res["formulas"] and 25 not in hall_res["formulas"]

    msheet = sheet_cls()
    mr_res = calculate_mr_sheet(
        msheet,
        mr_item,
        MRSettings(
            span=None,
            thickness_mm=0.2,
            width_mm=1.0,
            length_mm=2.0,
            points=5,
            start_oe=-10000,
            end_oe=10000,
        ),
    )
    assert mr_res["formulas"][17] == "col(I)/10000"
    assert mr_res["formulas"][18] == "(col(J)+col(N))/2"
    assert 22 not in mr_res["formulas"] and 25 not in mr_res["formulas"]


def test_export_preserves_bad_single_raw_split_and_key_alignment(monkeypatch):
    op, books, plot_rt_mock, plot_ane_mock, _ = _fake_origin(monkeypatch)

    # File 1: Ch1-only file with RT + bad unidirectional Field sweep (1000 -> 10000 Oe, no Ch2!).
    f1 = _make_measurement(
        [
            *[[str(300 - i * 40), "0", str(5.0 - 0.2 * i)] for i in range(6)],
            *[["100", str(b), "4.0"] for b in [1000, 3000, 5000, 7500, 10000]],
        ],
        name="ramp_ch1.dat",
        headers=("Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"),
    )
    # File 2: bad single sweep at 50K (corrupt Ch2 & short span) + good bidirectional 2K sweep.
    bidir_fields = [10000, 5000, 0, -5000, -10000, -5000, 0, 5000, 10000]
    f2 = _make_measurement(
        [
            *[["50", str(b), "8.0", "bad_ch2"] for b in [10000, 7500, 5000, 2500, 0]],
            *[
                ["2", str(b), str(12.0 + (b / 10000) ** 2), str(0.05 * (b / 10000))]
                for b in bidir_fields
            ],
        ],
        name="transport.dat",
    )
    data = [f1, f2]
    raw_plan = preprocess(data)
    active_plan = require_review(data, raw_plan, None, kinds={"RT", "Field"})

    # Segments in active_plan:
    # S1: f1 RT -> F1_S1
    # S2: f1 100K bad single (missing Ch2) -> F1_S2
    # S3: f2 50K bad single (bad_ch2) -> F2_S3
    # S4: f2 2K good bidirectional -> F2_S4
    assert [
        segment_output_columns(
            data[seg.source],
            seg,
            hall=True,
            mr=True,
            hall_include_single=False,
            mr_include_single=False,
        )
        for seg in active_plan.segments
    ] == [[0, 2], [1, 2], [1, 2, 3], [1, 2, 3]]

    # When hall_include_single=True, missing Ch2 on F1_S2 is still caught by segment_output_columns!
    with pytest.raises(ValueError, match="缺少列 Resistance Ch2"):
        segment_output_columns(
            data[active_plan.segments[1].source],
            active_plan.segments[1],
            hall=True,
            mr=False,
            hall_include_single=True,
            mr_include_single=False,
        )
    # Legacy output_columns behavior remains intact.
    with pytest.raises(ValueError, match="缺少列 Resistance Ch2"):
        output_columns(f1, "Field", hall=True, mr=False)

    hall_cfg = HallSettings(
        span=None,
        thickness_mm=0.2,
        points=5,
        start_oe=-10000,
        end_oe=10000,
        slope_mode="manual",
        slope=0.1,
    )
    mr_cfg = MRSettings(
        span=None,
        thickness_mm=0.2,
        width_mm=1.0,
        length_mm=2.0,
        points=5,
        start_oe=-10000,
        end_oe=10000,
    )

    # Turning include_single=True on HallJob or MRJob fails before Origin attach.
    bad_hall_job = HallJob(raw_plan.settings, {"F2_S4": hall_cfg}, include_single=True)
    with pytest.raises(ValueError):
        import_electrical(
            data,
            hall_job=bad_hall_job,
            geometry=("out_of_plane", 0.2, 1.0, 2.0),
            rt=True,
        )
    op.attach.assert_not_called()

    hall_job = HallJob(raw_plan.settings, {"F2_S4": hall_cfg}, include_single=False)
    mr_job = MRJob(raw_plan.settings, {"F2_S4": mr_cfg}, include_single=False)
    result = import_electrical(
        data,
        hall_job=hall_job,
        mr_job=mr_job,
        ane_summary=True,
        assume_equal_resistivity=True,
        geometry=("out_of_plane", 0.2, 1.0, 2.0),
        rt=True,
    )["电学数据处理"]

    # Unidirectional raw split books ("100K" -> F1_S2, "50K" -> F2_S3) ARE preserved,
    # and bidirectional 2K keeps exact key F2_S4 + Hall + MR + sigma + AHE!
    assert list(result.split_books) == ["RT", "100K", "50K", "2K"]
    book_100k = next(b for b in books if b.lname == "100K")
    assert [s.name for s in book_100k] == ["F1_S2"]
    assert book_100k[0].cols == 2  # Field + available Ch1

    book_50k = next(b for b in books if b.lname == "50K")
    assert [s.name for s in book_50k] == ["F2_S3"]
    assert book_50k[0].cols == 3

    book_2k = next(b for b in books if b.lname == "2K")
    assert [s.name for s in book_2k] == ["F2_S4", "Hall", "MR", "sigma"]
    assert len(result.hall_sheets) == 1
    assert len(result.mr_sheets) == 1
    assert len(result.sigma_sheets) == 1
    assert result.rt_graph == "RTGraph"
    assert result.ane_graph == "AHEGraph"
    plot_rt_mock.assert_called_once()
    plot_ane_mock.assert_called_once()

    manifest = next(b for b in books if b.lname == "Preprocess_Index")
    assert manifest[0].columns[8] == ["F1_S1", "F1_S2", "F2_S3", "F2_S4"]
    hall_settings_sheet = manifest["Hall_Settings"]
    assert hall_settings_sheet.columns[0][-1] == "All"
    assert hall_settings_sheet.columns[1][-1] == "include_single"
    assert hall_settings_sheet.columns[2][-1] == 0


def test_mixed_single_switches_and_narrow_single_grid_or_fit_skip(monkeypatch):
    op, books, _, _, _ = _fake_origin(monkeypatch)

    # 1) Narrow valid single (-3T -> 3T) + full ±9T bidirectional sweep with 7–9 T fit:
    bidir_9t = [
        90000,
        80000,
        70000,
        35000,
        0,
        -35000,
        -70000,
        -80000,
        -90000,
        -80000,
        -70000,
        -35000,
        0,
        35000,
        70000,
        80000,
        90000,
    ]
    narrow_and_full = _make_measurement(
        [
            *[["100", str(b), "10.0", str(0.01 * b / 10000)] for b in [-30000, -15000, 0, 15000, 30000]],
            *[
                ["2", str(b), str(12.0 + (b / 90000) ** 2), str(0.05 * b / 10000)]
                for b in bidir_9t
            ],
        ]
    )
    plan_9t = preprocess([narrow_and_full])
    fit_cfg = HallSettings(
        span=None,
        thickness_mm=0.2,
        points=7,
        start_oe=-90000,
        end_oe=90000,
        slope_mode="fit",
        fit_min_t=7.0,
        fit_max_t=9.0,
    )
    with pytest.raises(ValueError, match="小于 1000 Oe"):
        HallJob(
            plan_9t.settings,
            {"F1_S1": fit_cfg, "F1_S2": fit_cfg},
            include_single=True,
        ).validate(plan_9t)

    validated = HallJob(
        plan_9t.settings,
        {"F1_S2": fit_cfg},
        include_single=False,
    ).validate(plan_9t)
    assert [i.key for i in validated] == ["F1_S2"]

    # 2) Mixed switches: Hall include_single=False + MR include_single=True on Ch1-only single file + Ch1/Ch2 bidirectional file.
    single_mr_file = _make_measurement(
        [["50", str(b), str(10.0 + abs(b) * 1e-4)] for b in [-10000, -5000, 0, 5000, 10000]],
        name="mr_single.dat",
        headers=("Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"),
    )
    bidir_both_file = _make_measurement(
        [
            ["2", str(b), str(12.0 + abs(b) * 1e-4), str(0.02 * b * 1e-3)]
            for b in [10000, 5000, 0, -5000, -10000, -5000, 0, 5000, 10000]
        ],
        name="both_bidir.dat",
    )
    mixed_data = [single_mr_file, bidir_both_file]
    mixed_plan = preprocess(mixed_data)
    hall_cfg = HallSettings(
        span=None, thickness_mm=0.2, points=5, start_oe=-10000, end_oe=10000, slope_mode="off"
    )
    mr_cfg = MRSettings(
        span=None, thickness_mm=0.2, width_mm=1.0, length_mm=2.0, points=5, start_oe=-10000, end_oe=10000
    )
    res = import_electrical(
        mixed_data,
        hall_job=HallJob(mixed_plan.settings, {"F2_S2": hall_cfg}, include_single=False),
        mr_job=MRJob(
            mixed_plan.settings,
            {"F1_S1": mr_cfg, "F2_S2": mr_cfg},
            include_single=True,
        ),
        assume_equal_resistivity=True,
        geometry=("out_of_plane", 0.2, 1.0, 2.0),
        rt=False,
    )["电学数据处理"]
    assert len(res.hall_sheets) == 1
    assert len(res.mr_sheets) == 2
    assert len(res.sigma_sheets) == 1
    assert [s.name for s in next(b for b in books if b.lname == "50K")] == ["F1_S1", "MR"]
    assert [s.name for s in next(b for b in books if b.lname == "2K")] == [
        "F2_S2",
        "Hall",
        "MR",
        "sigma",
    ]
    assert op.attach.called


def _run_dialog_and_gui_single_toggle_check(tmp_dir):
    import tkinter as tk

    from auto_origin.gui import App
    from auto_origin.hall_gui import HallDialog, MRDialog

    # File 1: RT + Ch1-only bad unidirectional ramp (missing Ch2!).
    p1 = Path(tmp_dir) / "01_rt_and_bad_single.dat"
    p1.write_text(
        "Temperature (K),Field (Oe),Resistance Ch1 (Ohms)\n"
        + "".join(f"{300 - i * 40},0,{5.0 - 0.2 * i}\n" for i in range(6))
        + "".join(f"100,{b},4.0\n" for b in [1000, 3000, 5000, 7500, 10000]),
        encoding="utf-8",
    )
    # File 2: bad single at 50K (non-zero-crossing) + good bidirectional at 2K.
    bidir = [10000, 5000, 0, -5000, -10000, -5000, 0, 5000, 10000]
    p2 = Path(tmp_dir) / "02_bidir.dat"
    p2.write_text(
        "Temperature (K),Field (Oe),Resistance Ch1 (Ohms),Resistance Ch2 (Ohms)\n"
        + "".join(f"50,{b},8.0,0.2\n" for b in [10000, 7500, 5000, 2500, 0])
        + "".join(
            f"2,{b},{12.0 + (b / 10000) ** 2},{0.05 * (b / 10000)}\n"
            for b in bidir
        ),
        encoding="utf-8",
    )

    root = tk.Tk()
    root.withdraw()
    try:
        app = App(root)
        app.mode.set("电学数据处理")
        app.change_mode()
        app.load([p1, p2])
        app.hall_enabled.set(True)
        app.mr_enabled.set(True)
        app.electrical_geometry = ("out_of_plane", "0.2", "1.0", "2.0")
        app.refresh_readiness()

        # RT is initially False -> active Field plan has F1_S1 (100K bad single),
        # F2_S2 (50K bad single), F2_S3 (2K good bidirectional).
        plan = require_review(
            app.data,
            preprocess(app.data, app.get_electrical_settings()),
            app.selection,
            kinds=app._active_electrical_kinds(),
        )

        # The split-only choice is also available when every field sweep is one-way.
        only_bad_single_plan = preprocess([app.data[0]])
        single_dialog = HallDialog(root, only_bad_single_plan, geometry=app.electrical_geometry)
        single_dialog.window.withdraw()
        single_dialog.include_single.set(False)
        single_dialog.save()
        assert single_dialog.result.settings == {}
        assert app._hall_job_matches_ahe(single_dialog.result)

        # 1) First open of HallDialog on files with bad unidirectional sweeps:
        hdlg = HallDialog(
            root,
            plan,
            None,
            geometry=app.electrical_geometry,
            ahe_enabled=False,
        )
        hdlg.window.withdraw()
        assert hdlg.include_single.get() is True
        assert hdlg.current == 2
        assert hdlg.items[hdlg.current].key == "F2_S3"
        assert hdlg.items[0].error and "缺少 Hall 通道" in hdlg.items[0].error
        assert hdlg.items[1].error and "跨过零场" in hdlg.items[1].error

        # Saving while include_single=True must fail validation.
        with patch("auto_origin.hall_gui.messagebox.showerror") as err:
            hdlg.save()
            err.assert_called_once()
        assert hdlg.result is None

        # Selecting a bad single item updates info safely and rejects preview.
        hdlg.listbox.selection_clear(0, "end")
        hdlg.listbox.selection_set(0)
        hdlg.select()
        assert "缺少 Hall 通道" in hdlg.info.get()
        with patch("auto_origin.hall_gui.messagebox.showerror") as err:
            hdlg.preview()
            err.assert_called_once()

        # Unchecking include_single moves focus back to good bidirectional F2_S3.
        hdlg.include_single.set(False)
        assert hdlg.current == 2
        hdlg.points.set("5")
        hdlg.start.set("-10000")
        hdlg.end.set("10000")
        hdlg.span.set("0.15")

        # Cached preview on good bidirectional sweep works cleanly.
        cols = [[] for _ in range(26)]
        for xi in (0, 2, 4, 6, 8, 10):
            cols[xi], cols[xi + 1] = [-10000, 0, 10000], [-0.05, 0.0, 0.05]
        cols[17], cols[19] = [-1.0, 0.0, 1.0], [-10.0, 0.0, 10.0]
        cols[22], cols[24] = [-1.0, 0.0, 1.0], [-10.0, 0.0, 10.0]
        hdlg.preview_cache[hdlg.cache_key()] = {"columns": cols, "note": "双向预览"}
        hdlg.preview()
        assert hdlg.preview_data is not None

        # Selecting single item while include_single=False rejects preview with clear notice.
        hdlg.listbox.selection_clear(0, "end")
        hdlg.listbox.selection_set(1)
        hdlg.select()
        with patch("auto_origin.hall_gui.messagebox.showerror") as err:
            hdlg.preview()
            err.assert_called_once()
            assert "已取消单向处理" in err.call_args[0][1]

        # Save Hall settings with include_single=False.
        hdlg.save()
        assert hdlg.result is not None
        assert hdlg.result.include_single is False
        assert list(hdlg.result.settings) == ["F2_S3"]
        app.hall_job = hdlg.result

        # 2) Re-open saved Hall settings on the same plan with bad single sweeps.
        reopened = HallDialog(
            root,
            plan,
            app.hall_job,
            geometry=app.electrical_geometry,
            ahe_enabled=False,
        )
        reopened.window.withdraw()
        assert reopened.include_single.get() is False
        assert reopened.current == 2
        assert reopened.span.get() == "0.15"
        reopened.save()
        assert reopened.result is not None
        assert list(reopened.result.settings) == ["F2_S3"]
        app.hall_job = reopened.result

        # 3) MRDialog first open, uncheck include_single, save, and re-open.
        mdlg = MRDialog(root, plan, None, geometry=app.electrical_geometry)
        mdlg.window.withdraw()
        assert mdlg.include_single.get() is True
        with patch("auto_origin.hall_gui.messagebox.showerror") as err:
            mdlg.save()
            err.assert_called_once()
        mdlg.include_single.set(False)
        mdlg.points.set("5")
        mdlg.start.set("-10000")
        mdlg.end.set("10000")
        mdlg.save()
        assert mdlg.result is not None and mdlg.result.include_single is False
        assert list(mdlg.result.settings) == ["F2_S3"]
        app.mr_job = mdlg.result

        mreopen = MRDialog(root, plan, app.mr_job, geometry=app.electrical_geometry)
        mreopen.window.withdraw()
        assert mreopen.include_single.get() is False
        mreopen.close()

        # 4) Toggle RT on/off -> cached job keys sync F2_S3 <-> F2_S4!
        app.refresh_readiness()
        assert "准备就绪" in app.electrical_next_step.get()
        app.rt_enabled.set(True)
        assert list(app.hall_job.settings) == ["F2_S4"]
        assert list(app.mr_job.settings) == ["F2_S4"]
        assert "准备就绪" in app.electrical_next_step.get()

        # 5) Main GUI import_data passes early segment_output_columns check and launches worker.
        launched = []

        def fake_start(data, sample, magnetic, settings):
            launched.append(settings)
            proc = SimpleNamespace(
                is_alive=lambda: False,
                exitcode=0,
                join=lambda timeout=None: None,
                close=lambda: None,
            )
            ev = SimpleNamespace(poll=lambda: False, close=lambda: None)
            return proc, ev

        with (
            patch("auto_origin.gui.start_import", fake_start),
            patch.object(root, "after", lambda *args: None),
        ):
            app.import_data()
        assert len(launched) == 1
        assert launched[-1].rt is True
        assert list(launched[-1].hall.settings) == ["F2_S4"]
        assert list(launched[-1].mr.settings) == ["F2_S4"]
        app.task = None

        app.rt_enabled.set(False)
        assert list(app.hall_job.settings) == ["F2_S3"]
        assert list(app.mr_job.settings) == ["F2_S3"]
    finally:
        root.destroy()


def test_dialog_first_load_uncheck_preview_reopen_rt_key_sync_and_gui_export(tmp_path):
    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from tests.test_single_toggle import "
                f"_run_dialog_and_gui_single_toggle_check; _run_dialog_and_gui_single_toggle_check({str(tmp_path)!r})"
            ),
        ],
        check=True,
    )
