from types import SimpleNamespace

import pytest

from auto_origin.ane_origin import ANECurve, from_hall_sheet, write_ane


class Sheet:
    def __init__(self, values=None):
        self.values = values or {}
        self.written = {}
        self.name = "Hall"

    def to_list(self, col):
        return self.values.get(col, [])

    def from_list(self, col, values, **metadata):
        self.written[col] = (values, metadata)

    def set_label(self, *args):
        pass


def test_ane_copies_hall_anomalous_u_and_z_not_raw_hall_t_and_y():
    hall = Sheet({17: [-9, 0, 9], 20: [-0.3, 0.1, 0.3], 25: [0.2, -0.1, -0.2]})
    curve = from_hall_sheet(
        hall, SimpleNamespace(key="F1_S2", temperature=2, single=False), 3
    )
    book = [Sheet()]
    records = write_ane(book, [curve])
    assert [book[0].written[i][0] for i in range(3)] == [
        [-9, 0, 9],
        [-0.3, 0.1, 0.3],
        [0.2, -0.1, -0.2],
    ]
    assert [book[0].written[i][1]["lname"] for i in range(3)] == ["B", "2K", "2K1"]
    assert all(book[0].written[i][1]["units"] == "µΩ cm" for i in (1, 2))
    assert records == [
        ("F1_S2", 2, "Hall", "2K", 2),
        ("F1_S2", 2, "Hall", "2K1", 3),
    ]


def test_repeated_temperature_has_distinct_labels():
    curves = [
        ANECurve(f"key{i}", 2, [-1, 0, 1], [i] * 3, [i + 1] * 3, f"Hall_{i}")
        for i in (1, 2)
    ]
    book = [Sheet()]
    write_ane(book, curves)
    assert [book[0].written[i][1]["lname"] for i in range(1, 5)] == [
        "2K",
        "2K1",
        "2K_2",
        "2K_21",
    ]


def test_mismatched_field_grid_does_not_silently_misalign_temperatures():
    curves = [
        ANECurve("2", 2, [-1, 0, 1], [1] * 3, [2] * 3, "Hall"),
        ANECurve("4", 4, [-1, 0.1, 1], [3] * 3, [4] * 3, "Hall"),
    ]
    book = [Sheet()]
    with pytest.raises(ValueError, match="相同"):
        write_ane(book, curves)
    assert book[0].written == {}


def test_single_hall_has_no_second_anomalous_branch():
    hall = Sheet({17: [-1, 0, 1], 20: [-0.3, 0, 0.3]})
    curve = from_hall_sheet(
        hall, SimpleNamespace(key="F1_S12", temperature=30, single=True), 3
    )
    assert curve.second == []
    assert len(write_ane([Sheet()], [curve])) == 1


def test_incomplete_hall_curve_rejected():
    with pytest.raises(RuntimeError, match="不完整"):
        from_hall_sheet(
            Sheet({17: [-1, 0, 1], 20: [1, 2]}),
            SimpleNamespace(key="F1_S2", temperature=2, single=False),
            3,
        )
