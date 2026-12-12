import math

from auto_origin.transport_origin import align_summary_curves


def test_summary_preserves_values_on_different_and_reversed_grids():
    grid, curves = align_summary_curves(
        [
            ([1, 0, -1], [11, 10, 9]),
            ([-1, -0.5, 0, 0.5, 1], [2, 3, 4, 5, 6]),
        ]
    )
    assert grid == [-1, -0.5, 0, 0.5, 1]
    assert curves[0][::2] == [9, 10, 11]
    assert math.isnan(curves[0][1]) and math.isnan(curves[0][3])
    assert curves[1] == [2, 3, 4, 5, 6]


def test_transport_keeps_branch_entries_and_shows_only_temperatures(monkeypatch):
    import sys
    from unittest.mock import MagicMock

    from auto_origin.field_coverage import FieldRange
    from auto_origin.transport_origin import plot_transport

    op = MagicMock()
    monkeypatch.setitem(sys.modules, "originpro", op)
    curves = []
    for label, grid, support in (
        ("2K · sweep · branch 1", [-1.05, -1, 0, 1, 1.05], FieldRange(-1, 1)),
        ("2K · sweep · branch 2", [-1.05, -1, 0, 1, 1.05], FieldRange(-1.05, 1)),
        ("5K", [-0.5, 0, 0.5], FieldRange(-1, 1)),
    ):
        source = MagicMock()
        source.to_list.side_effect = {0: grid, 1: list(grid)}.__getitem__
        curves.append((label, source, 0, 1, "µΩ cm", support))
    plot_transport("HALL", curves, "Hall resistivity")
    book = op.new_book.return_value
    index = book.add_sheet.return_value
    index.from_list.assert_any_call(
        6, [-1, -1.05, -1], lname="Measured support min (T)", axis="N"
    )
    index.from_list.assert_any_call(
        7, [1, 1, 1], lname="Measured support max (T)", axis="N"
    )
    index.from_list.assert_any_call(
        8, [2, 1, 0], lname="Extrapolated grid points", axis="N"
    )
    index.from_list.assert_any_call(9, [5, 5, 3], lname="Grid points", axis="N")
    assert [c.args for c in book[0].set_label.call_args_list] == [
        (1, "2K", "C"), (2, "2K", "C"), (3, "5K", "C")
    ]
    legend = op.new_graph.return_value[0].label.return_value.text
    assert legend.splitlines() == [r"\l(1) 2K", r"\l(2) 2K", r"\l(3) 5K"]
