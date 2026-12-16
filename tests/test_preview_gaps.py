import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from auto_origin.hall_gui import HallDialog
from auto_origin.thermal_gui import ThermalPreviewDialog


@pytest.mark.parametrize("kind", ["S", "N", "K", "K1", "Hall", "MR"])
def test_preview_breaks_line_at_missing_sample(kind):
    canvas = Mock()
    canvas.winfo_width.return_value = 760
    canvas.winfo_height.return_value = 480
    cols = [[] for _ in range(31)]
    view = Mock()
    dialog = SimpleNamespace(canvas=canvas, plot_limits=None, view=view)
    if kind in ("Hall", "MR"):
        cols[17], cols[19] = [-1, 0, 1], [-2, math.nan, -2]
        view.get.return_value = kind + " 电阻率"
        dialog.preview_data = {"columns": cols}
        dialog.is_mr = kind == "MR"
        dialog.loess_enabled = Mock()
        dialog.sweep = Mock()
        dialog.sweep.get.return_value = "全部"
        dialog.items = [SimpleNamespace(single=False)]
        dialog.current = 0
        draw = HallDialog.draw
    else:
        xi, yi = {"S": (25, 29), "N": (25, 30), "K": (0, 9), "K1": (0, 9)}[kind]
        cols[xi], cols[yi] = [-10000, 0, 10000], [-2, math.nan, -2]
        view.get.return_value = "最终结果"
        dialog.preview_data = SimpleNamespace(
            stages={"κ" if kind == "K" else kind: cols}
        )
        dialog.kind = Mock()
        dialog.kind.get.return_value = kind
        dialog.navigation = Mock()
        dialog.navigation.bounds.return_value = (100, 45, 735, 430)
        draw = ThermalPreviewDialog.draw

    draw(dialog)
    assert canvas.create_oval.call_count == 2
    assert not any(
        call.kwargs.get("width") == 1.5 for call in canvas.create_line.call_args_list
    )

    # Zooming past one endpoint hides it. The intervening gap remains empty.
    dialog.plot_limits = (-0.5, 2, -3, -1)
    canvas.reset_mock()
    draw(dialog)
    assert canvas.create_oval.call_count == 1
    assert not any(
        call.kwargs.get("width") == 1.5 for call in canvas.create_line.call_args_list
    )


def test_preview_keeps_lines_inside_each_run():
    from auto_origin.preview_navigation import draw_curve, finite_runs

    runs = finite_runs([(0, 0), (1, 1), (math.inf, 2), (3, 3), (4, 4)])
    canvas = Mock()
    draw_curve(canvas, runs, (0.5, 3.5, 0, 4), lambda x, y: (x, y), "blue")
    assert [call.args for call in canvas.create_line.call_args_list] == [
        (0.5, 0.5, 1, 1),
        (3, 3, 3.5, 3.5),
    ]
