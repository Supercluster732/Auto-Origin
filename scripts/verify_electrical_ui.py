"""Verify shared geometry and interactive previews with synthetic data only."""

import sys
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import patch

from auto_origin.cleaning_gui import CleaningDialog
from auto_origin.electrical import preprocess
from auto_origin.gui import App
from auto_origin.hall_gui import HallDialog, MRDialog
from auto_origin.preview_navigation import clipped_segments
from scripts.verify_cleaning_gui import demo


def main():
    root = tk.Tk()
    root.attributes("-alpha", 0)
    app = App(root)
    app.mode.set("电学数据处理")
    app.change_mode()
    app.data = demo()
    plan = preprocess(app.data)
    geometry = ("in_plane", ".05", "1", "2")
    for kind, cls in [("hall_job", HallDialog), ("mr_job", MRDialog)]:
        dialog = cls(root, plan, geometry=geometry)
        dialog.window.attributes("-alpha", 0)
        dialog.slope.set("0")
        root.update()
        before = dialog.settings(dialog.items[0])
        cols = [[] for _ in range(26)]
        for offset in (0, 2, 4, 6, 8, 10):
            cols[offset] = [-2, -1, 0, 1, 2]
            cols[offset + 1] = [-4, -1, 0, 1, 4]
        dialog.preview_data = {"columns": cols}
        dialog.draw()
        limits = dialog.plot_limits
        nav = dialog.navigator
        event = SimpleNamespace(x=300, y=100, delta=120)
        nav.zoom(event)
        assert dialog.plot_limits[1] - dialog.plot_limits[0] < limits[1] - limits[0]
        nav.press(SimpleNamespace(x=250, y=80))
        nav.release(SimpleNamespace(x=450, y=160))
        assert dialog.plot_limits != limits
        dialog.navigation_mode.set("拖动平移")
        nav.press(event)
        nav.motion(SimpleNamespace(x=320, y=110))
        nav.release(event)
        dialog.reset_plot()
        assert dialog.plot_limits == limits
        assert dialog.settings(dialog.items[0]) == before
        dialog.save()
        assert dialog.result
        setattr(app, kind, dialog.result)
    result = ("out_of_plane", ".1", "2", "3")
    with (
        patch(
            "auto_origin.geometry_gui.GeometryDialog",
            return_value=SimpleNamespace(window=None, result=result),
        ),
        patch.object(root, "wait_window"),
    ):
        app.configure_geometry()
    for job in (app.hall_job, app.mr_job):
        for config in job.settings.values():
            assert config.thickness_mm == 0.1 and config.width_mm == 2
            assert config.geometry_mode == "out_of_plane"
            assert config.span == 0.1
    assert next(iter(app.mr_job.settings.values())).length_mm == 3
    clean = CleaningDialog(root, app.data)
    clean.window.attributes("-alpha", 0)
    assert clean.scope[2] == "Field"
    clean.step_region(1)
    assert clean.scope[2] == "RT"
    clean.step_region(-1)
    assert clean.scope[2] == "Field"
    clean.window.destroy()
    assert list(clipped_segments([(-2, 0), (2, 0)], (-1, 1, -1, 1))) == [
        ((-1.0, 0.0), (1.0, 0.0))
    ]
    assert not list(clipped_segments([(-2, 2), (2, 2)], (-1, 1, -1, 1)))
    print(
        "ELECTRICAL_UI_PASS shared dimensions, temperature scopes, zoom/pan/reset, clipping",
        flush=True,
    )
    if "--show" in sys.argv:
        root.attributes("-alpha", 1)
        root.title("电学处理界面验证")
        shown = HallDialog(root, plan, app.hall_job, geometry=app.electrical_geometry)
        shown.window.attributes("-topmost", True)
        shown.preview_data = {"columns": cols}
        shown.draw()
        shown.window.after(60000, shown.window.destroy)
        shown.window.wait_window()
    root.destroy()


if __name__ == "__main__":
    main()
