import math
import sys
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from auto_origin.core import Measurement
from auto_origin.electrical import ElectricalSettings, load_electrical, preprocess
from auto_origin.electrical_origin import import_electrical


def measurement(temperatures, fields, name="1.dat"):
    return Measurement(
        Path(name),
        [
            "Comment",
            "Temperature (K)",
            "Field (Oe)",
            "Resistance Ch1 (Ohms)",
            "Resistance Ch2 (Ohms)",
        ],
        [["note", str(t), str(b), "1.5", ""] for t, b in zip(temperatures, fields)],
        "utf-8",
        None,
    )


@pytest.mark.parametrize("marker", ["", "[Header]\nINFO,example\n[Data]\n"])
def test_electrical_reader_with_and_without_marker(tmp_path, marker):
    path = tmp_path / "1.dat"
    path.write_text(
        marker + '\nComment,Temperature (K),Field (Oe),Signal\n"note,quoted",2,100,\n',
        encoding="utf-8-sig",
    )
    item = load_electrical([path, path])[0]
    assert item.rows[0][0] == "note,quoted"
    assert math.isnan(item.column(3)[0])
    assert len(load_electrical([path, path])) == 1


def test_short_timestamp_rows_do_not_split_a_field_sweep(tmp_path):
    path = tmp_path / "2.dat"
    header = "Comment,Time Stamp (s),Temperature (K),Field (Oe),Resistance Ch2 (Ohms)"
    fields = [100, 50, 0, -50, -100]
    rows = [f",100{i},4,{field},0.25" for i, field in enumerate(fields)]
    path.write_text("[Data]\n" + header + "\n" + "\n,1000.5,,\n".join(rows))
    item = load_electrical([path])[0]
    assert item.rows == [row.split(",") for row in rows]
    assert item.skipped_timestamp_rows == 4
    assert [(s.kind, s.start, s.stop) for s in preprocess([item]).segments] == [
        ("Field", 0, 5)
    ]


@pytest.mark.parametrize("bad_row", [",1,4", "note,1,", ",oops,", ",nan,", ",1,,,,"])
def test_other_ragged_electrical_rows_report_the_source_line(tmp_path, bad_row):
    path = tmp_path / "2.dat"
    path.write_text(
        "[Header]\n[Data]\nComment,Time Stamp (s),Temperature (K),Field (Oe),Signal\n"
        "\n,1,4,50,1.2\n" + bad_row
    )
    with pytest.raises(ValueError, match="原文件第 6 行.*列数不一致"):
        load_electrical([path])


def test_only_short_timestamp_rows_cannot_supply_a_measurement(tmp_path):
    path = tmp_path / "log.dat"
    path.write_text("Temperature (K),Time Stamp (sec),Field (Oe)\n,1\n,2\n")
    with pytest.raises(ValueError, match="仅有 2 行时间戳，没有测量数据"):
        load_electrical([path])


def test_rt_endpoint_and_sweep_zero_crossings_are_preserved():
    item = measurement(
        [300, 200, 100, 20, 2, 2, 2] + [2.01, 2, 1.99, 2, 2.01],
        [0.3] * 7 + [100, 50, 0, -50, -100],
    )
    plan = preprocess([item])
    assert [(s.kind, s.start, s.stop) for s in plan.segments] == [
        ("RT", 0, 7),
        ("Field", 7, 12),
    ]
    assert plan.temperatures == [2]
    assert plan.unassigned_rows == 0


def test_multifile_repeated_temperature_keeps_sources():
    a = measurement([2.01] * 5, [100, 50, 0, -50, -100])
    b = measurement([1.99] * 5 + [10.01] * 5, [-100, -50, 0, 50, 100] * 2, "2.dat")
    plan = preprocess([a, b])
    assert plan.temperatures == [2, 10]
    assert [(s.source, s.start, s.stop) for s in plan.segments] == [
        (0, 0, 5),
        (1, 0, 5),
        (1, 5, 10),
    ]


def test_temperature_groups_do_not_depend_on_file_order_or_chain_neighbors():
    fields = [100, 50, 0, -50, -100]
    temps = [2.09, 2.18, 2.26, 2.34]
    files = [measurement([t] * 5, fields, f"{t}.dat") for t in temps]
    expected = dict(zip(temps, [2.0, 2.18, 2.18, 2.34]))
    for order in permutations(files):
        plan = preprocess(list(order))
        assert plan.temperatures == [2.0, 2.18, 2.34]
        assert [(s.source, s.start, s.stop, s.temperature) for s in plan.segments] == [
            (i, 0, 5, expected[float(item.path.stem)]) for i, item in enumerate(order)
        ]


def test_temperature_groups_preserve_separate_runs_in_one_file():
    fields = [100, 50, 0, -50, -100]
    for t1, t2 in ((2.09, 2.18), (2.18, 2.09)):
        item = measurement([t1] * 5 + [math.nan] + [t2] * 5, fields + [0] + fields)
        segments = preprocess([item]).segments
        labels = {2.09: 2.0, 2.18: 2.18}
        assert [(s.start, s.stop, s.kind, s.temperature) for s in segments] == [
            (0, 5, "Field", labels[t1]),
            (5, 6, "Unassigned", None),
            (6, 11, "Field", labels[t2]),
        ]


@pytest.mark.parametrize("low", [2.09, 2.10])
def test_two_distinct_nominal_temperatures_need_no_duplicate_review(low):
    from auto_origin.selection import require_review

    fields = [100, 50, 0, -50, -100]
    files = [measurement([t] * 5, fields, f"{t}.dat") for t in (low, 2.18)]
    for order in (files, files[::-1]):
        plan = require_review(order, preprocess(order), None)
        assert plan.temperatures == [2.0, 2.18]


@pytest.mark.parametrize("kind", ["Hall", "MR"])
def test_electrical_grid_limit_checked_before_origin_and_in_preview(monkeypatch, kind):
    from dataclasses import replace

    from auto_origin.hall import HallSettings
    from auto_origin.hall_origin import HallJob
    from auto_origin.hall_origin import calculate_sheet as calculate_hall
    from auto_origin.mr import MRSettings
    from auto_origin.mr_origin import MRJob
    from auto_origin.mr_origin import calculate_sheet as calculate_mr

    data = [measurement([2] * 5, [-10000, -5000, 0, 5000, 10000])]
    for row in data[0].rows:
        row[-1] = "1"
    plan = preprocess(data)
    if kind == "Hall":
        job_type, calculate = HallJob, calculate_hall
        config = HallSettings(thickness_mm=1, slope_mode="off")
    else:
        job_type, calculate = MRJob, calculate_mr
        config = MRSettings(thickness_mm=1, width_mm=1, length_mm=2)
    job = job_type(plan.settings, {"F1_S1": config})
    op = Mock()
    monkeypatch.setitem(sys.modules, "originpro", op)
    args = {f"{kind.lower()}_job": job}
    with pytest.raises(ValueError, match="80000 Oe.*小于 1000 Oe"):
        import_electrical(data, **args)
    op.attach.assert_not_called()
    op.new_book.assert_not_called()

    for distance in (0, 500, 999, 999.9999):
        end = 10000 + distance
        job.settings["F1_S1"] = replace(config, start_oe=-end, end_oe=end)
        (item,) = job.validate(plan)
    for distance in (1000, 1001):
        end = 10000 + distance
        setting = replace(config, start_oe=-end, end_oe=end)
        job.settings["F1_S1"] = setting
        with pytest.raises(ValueError, match="小于 1000 Oe"):
            job.validate(plan)
        sheet = Mock()
        with pytest.raises(ValueError, match="小于 1000 Oe"):
            calculate(sheet, item, setting, preview=True)
        sheet.lt_exec.assert_not_called()


def test_missing_coordinates_and_short_or_constant_runs_are_not_lost():
    item = measurement(
        [2] * 5 + [float("nan")] + [3] * 3 + [4] * 5,
        [10] * 5 + [0] + [100, 0, -100] + [0] * 5,
    )
    plan = preprocess([item])
    assert plan.unassigned_rows == 14
    assert sum(s.stop - s.start for s in plan.segments) == len(item.rows)


def test_temperature_ramp_cannot_chain_into_one_plateau():
    item = measurement([2 + i * 0.09 for i in range(20)], [i * 100 for i in range(20)])
    assert preprocess([item]).unassigned_rows == 20


@pytest.mark.parametrize(
    "kwargs",
    [
        {"zero_field_oe": 0},
        {"temperature_tolerance_k": float("nan")},
        {"min_points": 1},
    ],
)
def test_settings_reject_invalid_values(kwargs):
    with pytest.raises(ValueError):
        ElectricalSettings(**kwargs)


def test_non_numeric_field_fails_before_origin_write(monkeypatch):
    op = SimpleNamespace(attach=Mock(), detach=Mock())
    monkeypatch.setattr(
        "auto_origin.electrical_origin.plot_rt",
        Mock(return_value=SimpleNamespace(name="RTGraph")),
    )
    monkeypatch.setitem(sys.modules, "originpro", op)
    with pytest.raises(ValueError, match="非数值"):
        import_electrical([measurement([2], ["bad"])])
    op.attach.assert_not_called()


@pytest.mark.parametrize("analyses", [(), ("MR",), ("Hall", "MR"), ("Hall", "AHE")])
@pytest.mark.parametrize("cleaned", [False, True])
@pytest.mark.parametrize("geometry_mode", ["out_of_plane", "in_plane"])
def test_origin_books_sheets_and_lossless_partition(
    monkeypatch, analyses, cleaned, geometry_mode
):
    books = []
    monkeypatch.setattr(
        "auto_origin.transport_origin.plot_transport",
        lambda name, curves, ylabel: name + "Graph",
    )
    monkeypatch.setattr(
        "auto_origin.transport_origin.write_sigma",
        lambda book, *args, **kwargs: SimpleNamespace(
            name="sigma", get_book=lambda: book
        ),
    )

    class Sheet:
        def __init__(self):
            self.columns = {}
            self.metadata = {}
            self.name = "Data"

        def from_list(self, index, values, **kwargs):
            self.columns[index] = values
            self.metadata[index] = kwargs

        def set_label(self, *args):
            pass

    class Book(list):
        def __init__(self, label):
            super().__init__([Sheet()])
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
    monkeypatch.setattr(
        "auto_origin.electrical_origin.plot_rt",
        Mock(return_value=SimpleNamespace(name="RTGraph")),
    )
    monkeypatch.setitem(sys.modules, "originpro", op)
    data = [
        measurement(
            [300, 200, 100, 20, 2] + [2] * 5, [0.3] * 5 + [100, 50, 0, -50, -100]
        ),
        measurement([2] * 5, [-100, -50, 0, 50, 100], "2.dat"),
    ]
    from auto_origin.cleaning import data_signatures
    from auto_origin.hall import HallInput, HallSettings
    from auto_origin.mr import MRSettings
    from auto_origin.selection import SegmentSelection, segment_key

    plan = preprocess(data)
    selection = SegmentSelection(
        data_signatures(data),
        plan.settings,
        {segment_key(s): True for s in plan.segments},
    )
    jobs = {"selection": selection, "geometry": (geometry_mode, .2, 1, 2)}
    down = ([100, 50, 0, -50, -100], [1] * 5)
    up = (list(reversed(down[0])), [1] * 5) if "AHE" in analyses else ([], [])
    sweeps = [HallInput(key, 2, "test", down, up, "") for key in ("F1_S2", "F2_S3")]
    for kind in analyses:
        if kind == "AHE":
            continue
        settings = (
            HallSettings(
                thickness_mm=0.2,
                width_mm=1,
                geometry_mode=geometry_mode,
                slope=0,
                points=3,
                start_oe=-1,
                end_oe=1,
            )
            if kind == "Hall"
            else MRSettings(
                thickness_mm=0.2,
                geometry_mode=geometry_mode,
                width_mm=1,
                length_mm=2,
                points=3,
                start_oe=-1,
                end_oe=1,
            )
        )
        jobs[f"{kind.lower()}_job"] = SimpleNamespace(
            electrical=ElectricalSettings(),
            include_single=True,
            settings={s.key: settings for s in sweeps},
            validate=Mock(return_value=sweeps),
        )

        def writer(book, item, settings, number=1, kind=kind):
            sheet = book.add_sheet(kind if number == 1 else f"{kind}_{number}")
            if kind == "Hall" and "AHE" in analyses:
                for col, values in (
                    (17, [-1, 0, 1]),
                    (20, [-2, 0, 2]),
                    (25, [3, 0, -3]),
                ):
                    sheet.from_list(col, values)
            return sheet.name

        monkeypatch.setattr(
            f"auto_origin.{kind.lower()}_origin.write_{kind.lower()}", writer
        )
    if "AHE" in analyses:
        jobs["ane_summary"] = True
        Sheet.to_list = lambda self, col: self.columns.get(col, [])
        plotted = Mock(return_value=SimpleNamespace(name="AHEGraph"))
        monkeypatch.setattr("auto_origin.electrical_origin.plot_ane", plotted)
    if cleaned:
        from auto_origin.cleaning import CHANNELS, CleaningEditor

        editor = CleaningEditor(data)
        editor.mark(0, [1, 7], (CHANNELS[0],), "spike")
        jobs["cleaning"] = editor.plan()
    if cleaned:
        jobs["assume_equal_resistivity"] = True
    result = import_electrical(data, **jobs)["电学数据处理"]
    if not cleaned:
        assert not result.sigma_sheets
        assert not any(name.startswith("sigma") for name in result.transport_graphs)
    if cleaned and "Hall" in analyses and "MR" in analyses:
        assert len(result.sigma_sheets) == 2
        axis = "z" if geometry_mode == "in_plane" else "y"
        assert f"sigmax{axis}Graph" in result.transport_graphs
        assert f"sigmax{axis}anomalGraph" not in result.transport_graphs
    assert len(result.raw_books) == 2
    assert list(result.split_books) == ["RT", "2K"]
    rt = next(b for b in books if b.lname == "RT")[0]
    assert rt.cols == 2
    assert rt.columns[0] == [300, 200, 100, 20, 2]
    assert rt.metadata[0] == {"lname": "Temperature", "units": "K", "axis": "X"}
    assert rt.columns[1][0] == 1.5
    if cleaned:
        assert math.isnan(rt.columns[1][1])
        raw = next(b for b in books if b.lname.startswith("Raw_1"))[0]
        assert raw.columns[data[0].headers.index("Resistance Ch1 (Ohms)")][1] == 1.5
        index = next(b for b in books if b.lname == "Preprocess_Index")[
            "Excluded_Points"
        ]
        assert index.columns[2] == [2, 8]
        assert index.columns[4] == ["1.5", "1.5"]
        assert result.excluded_points == 2
    else:
        assert rt.columns[1] == [1.5] * 5
    target = next(b for b in books if b.lname == "2K")
    analysis_sheets = [kind for kind in analyses if kind != "AHE"]
    assert len(target) == 2 + 2 * len(analysis_sheets)
    assert [s.name for s in target[2:]] == [
        name for kind in analysis_sheets for name in (kind, f"{kind}_2")
    ]
    for kind in analyses:
        if kind == "AHE":
            summary = next(b for b in books if b.lname == "AHE")
            assert result.ane_book == summary.name
            assert summary[0].cols == 5
            assert summary[0].columns[1] == [-2, 0, 2]
            assert summary[0].columns[2] == [3, 0, -3]
            assert result.ane_graph == "AHEGraph"
            plotted.assert_called_once()
            continue
        refs = getattr(result, f"{kind.lower()}_sheets")
        assert refs == [f"[{target.name}]{kind}", f"[{target.name}]{kind}_2"]
        jobs[f"{kind.lower()}_job"].validate.assert_called_once()
    assert target[0].cols == target[1].cols == 3
    assert target[0].columns[0] == [100, 50, 0, -50, -100]
    assert target[1].columns[0] == [-100, -50, 0, 50, 100]
    if cleaned:
        assert math.isnan(target[0].columns[1][2])
    else:
        assert target[0].columns[1] == [1.5] * 5
    assert all(math.isnan(v) for v in target[0].columns[2])
    op.detach.assert_called_once()
    books.clear()
    selection.decisions[segment_key(plan.segments[1])] = False
    selected_result = import_electrical(data, selection=selection, geometry=(geometry_mode,.2,1,2))["电学数据处理"]
    assert len(selected_result.raw_books) == 2
    selected_book = next(b for b in books if b.lname == "2K")
    assert len(selected_book) == 1
    assert selected_book[0].columns[0] == [-100, -50, 0, 50, 100]
    audit = next(b for b in books if b.lname == "Preprocess_Index")["Segment_Selection"]
    assert audit.columns[6] == ["Keep", "Exclude", "Keep"]


@pytest.mark.parametrize(
    "drop, expected",
    [
        (0, [(1, 4, "Exclude"), (5, 21, "Keep")]),
        (1, [(1, 5, "Keep"), (6, 12, "Exclude"), (13, 21, "Keep")]),
        (2, [(1, 13, "Keep"), (14, 21, "Exclude")]),
    ],
)
def test_branch_audit_matches_exported_row_ranges(monkeypatch, drop, expected):
    from auto_origin.cleaning import data_signatures
    from auto_origin.selection import SegmentSelection, segment_key

    _, books, _ = _fake_origin(monkeypatch)
    fields = [*range(0, 101, 25), *range(75, -101, -25), *range(-75, 101, 25)]
    data = [measurement([2] * len(fields), fields)]
    plan = preprocess(data)
    (segment,) = plan.segments
    key = segment_key(segment)
    selection = SegmentSelection(data_signatures(data), plan.settings, {key: True}, {key: (drop,)})
    import_electrical(data, rt=False, selection=selection)
    manifest = next(b for b in books if b.lname == "Preprocess_Index")
    audit = manifest["Segment_Selection"].columns
    assert list(zip(audit[2], audit[3], audit[6])) == expected
    assert audit[7] == [1] * len(expected) and audit[8] == [21] * len(expected)
    assert audit[9] == [str(drop + 1)] * len(expected)
    kept = [(a, b) for a, b, action in expected if action == "Keep"]
    assert list(zip(manifest[0].columns[2], manifest[0].columns[3])) == kept
    book = next(b for b in books if b.lname == "2K")
    for i, (start, stop) in enumerate(kept):
        assert book[i].columns[0] == fields[start - 1 : stop]


def _fake_origin(monkeypatch):
    books = []
    monkeypatch.setattr(
        "auto_origin.transport_origin.plot_transport",
        lambda name, curves, ylabel: name + "Graph",
    )
    monkeypatch.setattr(
        "auto_origin.transport_origin.write_sigma",
        lambda book, *args, **kwargs: SimpleNamespace(
            name="sigma", get_book=lambda: book
        ),
    )

    class Sheet:
        def __init__(self):
            self.columns = {}
            self.metadata = {}
            self.name = "Data"
            self.cols = 0

        def from_list(self, index, values, **kwargs):
            self.columns[index] = values
            self.metadata[index] = kwargs

        def to_list(self, col):
            return self.columns.get(col, [])

        def set_label(self, *args):
            pass

        def set_formula(self, *args):
            pass

    class Book(list):
        def __init__(self, label):
            super().__init__([Sheet()])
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
    monkeypatch.setattr("auto_origin.electrical_origin.plot_rt", plot_rt_mock)
    monkeypatch.setitem(sys.modules, "originpro", op)
    return op, books, plot_rt_mock


def test_rt_only_ch1_only_ignores_broken_duplicate_field_segments(monkeypatch):
    op, books, plot_rt_mock = _fake_origin(monkeypatch)
    # Ch1-only input, mixed with duplicate & multi-turn invalid Field sweeps.
    rows = [
        *[[str(300 - i * 50), "0.2", str(1.0 + 0.1 * i)] for i in range(6)],
        *[["2", str(b), "bad_in_field"] for b in [100, 0, -100, 0, 100, 0, -100]],
    ]
    item1 = Measurement(
        Path("rt_ch1.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"],
        rows,
        "utf-8",
        None,
    )
    item2 = Measurement(
        Path("dup_field.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"],
        [["2", str(b), "2.0"] for b in [100, 50, 0, -50, -100]],
        "utf-8",
        None,
    )
    result = import_electrical(
        [item1, item2],
        geometry=("out_of_plane", 0.2, 1.0, 2.0),
        rt=True,
    )["电学数据处理"]
    assert len(result.raw_books) == 2
    assert list(result.split_books) == ["RT"]
    assert result.rt_graph == "RTGraph"
    assert not result.hall_sheets and not result.mr_sheets
    plot_rt_mock.assert_called_once()
    rt_sheet = next(b for b in books if b.lname == "RT")[0]
    assert rt_sheet.name == "F1_S1"
    assert rt_sheet.cols == 2
    assert rt_sheet.columns[0] == [300, 250, 200, 150, 100, 50]
    raw1 = next(b for b in books if b.lname.startswith("Raw_1"))[0]
    assert raw1.cols == 3
    assert len(raw1.columns[0]) == len(rows)
    op.detach.assert_called_once()


def test_rt_validation_fails_before_origin_when_invalid(monkeypatch):
    op, _, _ = _fake_origin(monkeypatch)
    # No RT segments in field-only file when rt=True.
    field_only = Measurement(
        Path("field.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"],
        [["2", str(b), "1.0"] for b in [100, 50, 0, -50, -100]],
        "utf-8",
        None,
    )
    with pytest.raises(ValueError, match="RT 变温段"):
        import_electrical(
            [field_only], geometry=("out_of_plane", 0.2, 1.0, 2.0), rt=True
        )
    # RT segment with Ch2-only headers.
    ch2_rt = Measurement(
        Path("ch2_rt.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch2 (Ohms)"],
        [[str(300 - i * 50), "0", "0.5"] for i in range(6)],
        "utf-8",
        None,
    )
    with pytest.raises(ValueError, match="Resistance Ch1"):
        import_electrical([ch2_rt], geometry=("out_of_plane", 0.2, 1.0, 2.0), rt=True)
    # RT segment with non-numeric Ch1.
    bad_rt = Measurement(
        Path("bad_rt.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"],
        [[str(300 - i * 50), "0", "bad" if i == 2 else "1.0"] for i in range(6)],
        "utf-8",
        None,
    )
    with pytest.raises(ValueError, match="非数值"):
        import_electrical([bad_rt], geometry=("out_of_plane", 0.2, 1.0, 2.0), rt=True)
    # Missing RT geometry.
    good_rt = Measurement(
        Path("good_rt.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"],
        [[str(300 - i * 50), "0", "1.0"] for i in range(6)],
        "utf-8",
        None,
    )
    with pytest.raises(ValueError, match="RT"):
        import_electrical([good_rt], rt=True)
    op.attach.assert_not_called()


@pytest.mark.parametrize("with_ahe", [False, True])
def test_hall_only_ch2_only_and_mixed_rt_unselected_anomalies(monkeypatch, with_ahe):
    from auto_origin.cleaning import data_signatures
    from auto_origin.hall import HallSettings, prepare_hall
    from auto_origin.hall_origin import HallJob
    from auto_origin.selection import SegmentSelection, require_review, segment_key

    op, books, plot_rt_mock = _fake_origin(monkeypatch)
    monkeypatch.setattr(
        "auto_origin.electrical_origin.plot_ane",
        Mock(return_value=SimpleNamespace(name="AHEGraph")),
    )

    def write_hall_stub(book, item, settings, number=1):
        sheet = book.add_sheet("Hall" if number == 1 else f"Hall_{number}")
        sheet.from_list(17, [-1.0, 0.0, 1.0])
        sheet.from_list(19, [-2.0, 0.0, 2.0])
        if with_ahe:
            sheet.from_list(20, [-0.5, 0.0, 0.5])
            sheet.from_list(24, [2.0, 0.0, -2.0])
            sheet.from_list(25, [0.5, 0.0, -0.5])
        return sheet.name

    monkeypatch.setattr("auto_origin.hall_origin.write_hall", write_hall_stub)

    sweeps = [10000, 5000, 0, -5000, -10000, -5000, 0, 5000, 10000]
    # File 1: ONLY Ch2 (no Ch1 at all!) + RT cooling ramp + 2K Field + 1 Unassigned row.
    f1 = Measurement(
        Path("hall1.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch2 (Ohms)"],
        [
            *[[str(300 - i * 50), "0", str(0.01 * i)] for i in range(6)],
            ["nan", "0", "0.1"],
            *[["2", str(b), str(0.001 * b / 1000)] for b in sweeps],
        ],
        "utf-8",
        None,
    )
    # File 2: Ch2 + corrupt Ch1 + duplicate RT + duplicate 2K Field (to be excluded in review).
    f2 = Measurement(
        Path("hall2.dat"),
        [
            "Temperature (K)",
            "Field (Oe)",
            "Resistance Ch1 (Ohms)",
            "Resistance Ch2 (Ohms)",
        ],
        [
            *[[str(300 - i * 50), "0", "corrupt_ch1", "0.1"] for i in range(6)],
            *[["2", str(b), "corrupt_ch1", str(0.002 * b / 1000)] for b in sweeps],
        ],
        "utf-8",
        None,
    )
    data = [f1, f2]
    raw_plan = preprocess(data)
    field_decisions = {
        segment_key(s): s.source == 0
        for s in raw_plan.segments
        if s.kind == "Field"
    }
    selection = SegmentSelection(
        data_signatures(data), raw_plan.settings, field_decisions
    )
    active_plan = require_review(data, raw_plan, selection, kinds={"Field"})
    (hall_item,) = prepare_hall(active_plan)
    assert hall_item.key == "F1_S2"  # S1 is the Unassigned row in f1; RT was dropped.
    hall_cfg = HallSettings(
        thickness_mm=0.15,
        width_mm=0.0,
        geometry_mode="out_of_plane",
        points=3,
        start_oe=-10000,
        end_oe=10000,
        slope_mode="manual" if with_ahe else "off",
        slope=0.1 if with_ahe else None,
    )
    hall_job = HallJob(raw_plan.settings, {hall_item.key: hall_cfg})
    result = import_electrical(
        data,
        hall_job=hall_job,
        ane_summary=with_ahe,
        selection=selection,
        geometry=("out_of_plane", "0.15", "", ""),
        rt=False,
    )["电学数据处理"]

    assert "RT" not in result.split_books
    assert set(result.split_books) == {"Unassigned", "2K"}
    assert result.rt_graph is None
    plot_rt_mock.assert_not_called()
    book_2k = next(b for b in books if b.lname == "2K")
    assert book_2k[0].name == hall_item.key
    assert book_2k[0].cols == 2  # Field + Ch2 only!
    assert result.hall_sheets == [f"[{book_2k.name}]Hall"]
    assert not result.mr_sheets
    if with_ahe:
        assert result.ane_book is not None
        assert result.ane_graph == "AHEGraph"
    else:
        assert result.ane_book is None
        assert result.ane_graph is None
    audit = next(b for b in books if b.lname == "Preprocess_Index")["Segment_Selection"]
    assert audit.columns[6] == [
        "Unselected",
        "Unassigned",
        "Keep",
        "Unselected",
        "Exclude",
    ]


def test_mr_only_ch1_only_and_preprocess_only_modes(monkeypatch):
    from auto_origin.mr import MRSettings, prepare_mr
    from auto_origin.mr_origin import MRJob
    from auto_origin.selection import require_review

    op, books, plot_rt_mock = _fake_origin(monkeypatch)
    monkeypatch.setattr(
        "auto_origin.mr_origin.write_mr",
        lambda book, item, settings, number=1: book.add_sheet("MR").name,
    )
    sweeps = [10000, 5000, 0, -5000, -10000]
    # Ch1-only file with 2 unreviewed RT segments (even with corrupt Ch1 in RT!).
    f1 = Measurement(
        Path("mr1.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"],
        [
            *[[str(300 - i * 50), "0", "bad_rt"] for i in range(6)],
            *[["2", str(b), str(10 + abs(b) / 10000)] for b in sweeps],
        ],
        "utf-8",
        None,
    )
    f2 = Measurement(
        Path("rt_extra.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"],
        [[str(300 - i * 50), "0", "bad_rt"] for i in range(6)],
        "utf-8",
        None,
    )
    data = [f1, f2]
    raw_plan = preprocess(data)
    field_plan = require_review(data, raw_plan, None, kinds={"Field"})
    (mr_item,) = prepare_mr(field_plan)
    assert mr_item.key == "F1_S1"
    mr_cfg = MRSettings(
        thickness_mm=0.2,
        width_mm=1.0,
        length_mm=2.0,
        points=3,
        start_oe=-10000,
        end_oe=10000,
    )
    mr_job = MRJob(raw_plan.settings, {mr_item.key: mr_cfg})
    result = import_electrical(
        data,
        mr_job=mr_job,
        geometry=("out_of_plane", "0.2", "1.0", "2.0"),
        rt=False,
    )["电学数据处理"]
    assert list(result.split_books) == ["2K"]
    assert result.rt_graph is None
    plot_rt_mock.assert_not_called()
    book_2k = next(b for b in books if b.lname == "2K")
    assert book_2k[0].cols == 2  # Field + Ch1 only!
    assert result.mr_sheets == [f"[{book_2k.name}]MR"]

    # Preprocess-only (rt=False, no jobs, no geometry) on Ch2-only file.
    books.clear()
    ch2_only = Measurement(
        Path("ch2_only.dat"),
        ["Temperature (K)", "Field (Oe)", "Resistance Ch2 (Ohms)"],
        [
            *[[str(300 - i * 50), "0", "0.2"] for i in range(6)],
            *[["2", str(b), "0.3"] for b in sweeps],
        ],
        "utf-8",
        None,
    )
    prep_res = import_electrical([ch2_only], rt=False)["电学数据处理"]
    assert list(prep_res.split_books) == ["RT", "2K"]
    assert prep_res.rt_graph is None
    assert next(b for b in books if b.lname == "2K")[0].cols == 2


def test_worker_electrical_dispatch_forwards_rt_flag(monkeypatch, tmp_path):
    from auto_origin import worker
    from auto_origin.electrical_origin import ElectricalJob
    from auto_origin.hall_origin import HallJob
    from auto_origin.mr_origin import MRJob

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    calls = []

    def fake_import(data, settings=None, **kwargs):
        calls.append((settings, kwargs))
        return {"电学数据处理": SimpleNamespace(folder="/ok")}

    monkeypatch.setattr("auto_origin.electrical_origin.import_electrical", fake_import)

    def run_one(job):
        events = SimpleNamespace(sent=[], closed=False)
        events.send = lambda msg: events.sent.append(msg)
        events.close = lambda: setattr(events, "closed", True)
        worker.run_import(events, ["d"], None, None, job)
        assert events.sent[-1][0] == "done"

    es = ElectricalSettings()
    run_one(ElectricalJob(es, rt=True, geometry=("out_of_plane", 0.1, 1, 2)))
    assert calls[-1][1]["rt"] is True
    run_one(ElectricalJob(es, rt=False))
    assert calls[-1][1]["rt"] is False
    run_one(HallJob(es, {}))
    assert calls[-1][1]["rt"] is False and calls[-1][1]["hall_job"] is not None
    run_one(MRJob(es, {}))
    assert calls[-1][1]["rt"] is False and calls[-1][1]["mr_job"] is not None
    run_one(es)
    assert calls[-1][1]["rt"] is False


def _run_gui_electrical_switches_check(tmp_dir):
    import tkinter as tk
    from unittest.mock import patch

    from auto_origin.cleaning_gui import CleaningDialog
    from auto_origin.gui import App
    from auto_origin.hall import HallSettings
    from auto_origin.hall_origin import HallJob

    ch2_path = Path(tmp_dir) / "hall_mixed.dat"
    ch2_path.write_text(
        "Temperature (K),Field (Oe),Resistance Ch2 (Ohms)\n"
        + "".join(f"{300 - i * 50},0,{0.1 + 0.01 * i}\n" for i in range(6))
        + "".join(
            f"2,{b},{0.001 * b / 1000}\n"
            for b in [10000, 5000, 0, -5000, -10000, -5000, 0, 5000, 10000]
        ),
        encoding="utf-8",
    )

    root = tk.Tk()
    root.withdraw()
    try:
        app = App(root)
        app.mode.set("电学数据处理")
        app.change_mode()
        assert not app.rt_enabled.get()
        assert not app.hall_enabled.get()
        assert not app.mr_enabled.get()
        assert not app.ane_enabled.get()

        app.load([ch2_path])
        assert app.no_extra_params_frame.winfo_manager()
        assert not app.geometry_section.winfo_manager()
        assert "准备就绪" in app.electrical_next_step.get()

        cleaner = CleaningDialog(
            root, app.data, preferred_channel="Resistance Ch2 (Ohms)"
        )
        cleaner.window.withdraw()
        assert cleaner.channel == "Resistance Ch2 (Ohms)"
        assert cleaner.points
        cleaner.selected_rows = {6}
        cleaner.mark()
        assert (0, 6, "Resistance Ch2 (Ohms)") in cleaner.editor.excluded
        cleaner.cancel()

        app.hall_enabled.set(True)
        app.electrical_geometry = ("out_of_plane", "0.15", "", "")
        app.refresh_readiness()
        assert "已核对构型" in app.geometry_state.cget("text")

        hall_cfg = HallSettings(
            thickness_mm=0.15,
            geometry_mode="out_of_plane",
            points=3,
            start_oe=-10000,
            end_oe=10000,
            slope_mode="off",
        )
        app.hall_job = HallJob(app.get_electrical_settings(), {"F1_S1": hall_cfg})
        app.refresh_readiness()
        assert "准备就绪" in app.electrical_next_step.get()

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
        assert launched[-1].rt is False
        assert list(launched[-1].hall.settings) == ["F1_S1"]
        app.task = None

        app.rt_enabled.set(True)
        assert list(app.hall_job.settings) == ["F1_S2"]
        assert "尺寸待补全" in app.geometry_state.cget("text")
        with patch("auto_origin.gui.messagebox.showerror") as err:
            app.import_data()
            err.assert_called_once()
        app.rt_enabled.set(False)
        assert list(app.hall_job.settings) == ["F1_S1"]

        app.mr_enabled.set(True)
        app.ane_enabled.set(True)
        app.assume_equal_resistivity.set(True)
        app.hall_enabled.set(False)
        assert not app.ane_enabled.get()
        assert not app.assume_equal_resistivity.get()
    finally:
        root.destroy()


def test_gui_electrical_switches_consistency_and_single_channel_cleaning(tmp_path):
    import subprocess

    subprocess.run(
        [
            sys.executable,
            "-c",
            f"from tests.test_electrical import _run_gui_electrical_switches_check; _run_gui_electrical_switches_check({str(tmp_path)!r})",
        ],
        check=True,
    )
