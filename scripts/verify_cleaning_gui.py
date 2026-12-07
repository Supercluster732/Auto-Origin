"""Exercise manual cleaning with synthetic points; --show opens the test UI."""

import json
import math
import sys
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from auto_origin.cleaning import CHANNELS, apply_cleaning
from auto_origin.cleaning_gui import CleaningDialog
from auto_origin.core import Measurement
from auto_origin.electrical import ElectricalSettings
from auto_origin.gui import App


def demo():
    headers = ["Temperature (K)", "Field (Oe)", *CHANNELS]
    rows = []
    for i in range(101):
        t = 300 - 2.98 * i
        rows.append([str(t), "0", str(0.0004 + t * 2e-6), ""])
    for sign in (-1, 1):
        for i in range(401):
            b = (9 - i * 0.045) * -sign
            rxx = 0.0004 * (1 + 0.03 * b * b)
            rxy = 2e-5 * b + 0.0001 * math.tanh((b - sign * 0.4) / 0.1)
            rows.append(["2", str(b * 10000), str(rxx), str(rxy)])
    rows[221][3] = "0.0008"
    rows[331][3] = "-0.0006"
    return [Measurement(Path("界面验证_模拟数据.dat"), headers, rows, "utf-8", None)]


def main():
    root = tk.Tk()
    root.attributes("-alpha", 0)
    app = App(root)
    app.data = demo()
    errors = []
    with patch("tkinter.messagebox.showerror", lambda *args, **kw: errors.append(args)):
        dialog = CleaningDialog(root, app.data, ElectricalSettings())
        dialog.window.attributes("-alpha", 0)
        root.update()
        # Reserve enough space for the bottom actions at the supported minimum.
        dialog.window.geometry("1040x730")
        root.update()
        root.update_idletasks()

        def assert_visible(widget):
            for child in widget.winfo_children():
                if child.winfo_manager():
                    assert child.winfo_ismapped(), str(child)
                    # Scrollable canvas contents may exceed the visible viewport.
                    if not isinstance(widget, tk.Canvas):
                        assert (
                            child.winfo_y() + child.winfo_height()
                            <= widget.winfo_height() + 2
                        ), str(child)
                assert_visible(child)

        assert_visible(dialog.window)
        dialog.window.geometry("1280x880")
        root.update()
        assert len(dialog.regions) == 3  # 2 K / RT / All
        dialog.region_box.current(1)
        dialog.change_region()
        assert dialog.axis.get() == "温度 (K)"
        dialog.region_box.current(0)
        dialog.channel_box.current(1)
        dialog.change_region()
        root.update()
        assert dialog.axis.get() == "磁场 (T)"
        assert dialog.canvas.winfo_width() > 500
        spike = next(p for p in dialog.screen_points if p[0] == 221)
        event = SimpleNamespace(x=spike[1], y=spike[2], state=0)
        dialog.press(event)
        dialog.release(event)
        root.update()
        assert dialog.selected_rows == {221}
        dialog.reason.set("模拟尖峰")
        dialog.mark()
        root.update()
        assert dialog.editor.excluded == {(0, 221, CHANNELS[1]): "模拟尖峰"}
        dialog.undo()
        assert not dialog.editor.excluded
        dialog.redo()
        dialog.show_excluded.set(False)
        dialog.draw()
        assert 221 not in {p[0] for p in dialog.screen_points}
        dialog.show_excluded.set(True)
        dialog.draw()
        original_view = dialog.view
        dialog.zoom(SimpleNamespace(x=500, y=150, delta=120))
        assert dialog.view[1] - dialog.view[0] < original_view[1] - original_view[0]
        dialog.reset_view()
        dialog.row_text.set("332")
        dialog.select_rows()
        dialog.mark()
        root.update()
        assert len(dialog.editor.excluded) == 2
        dialog.table_mode.set("本区已剔除点")
        dialog.refresh_table()
        root.update()
        assert set(dialog.table.get_children()) == {"221", "331"}
        dialog.table.selection_set("221")
        root.update()
        assert dialog.selected_rows == {221}
        dialog.mark(restore=True)
        assert len(dialog.editor.excluded) == 1
        dialog.undo()
        dialog.apply()
        applied = dialog.result
        assert apply_cleaning(app.data, applied)[0].rows[221][3] == ""
        assert app.data[0].rows[221][3] == "0.0008"
        record = applied.to_document(app.data)
        Path("artifacts/cleaning_gui_demo_record.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        # Verify main-window settings invalidate whenever the applied mask changes.
        app.hall_job = app.mr_job = object()
        fake = SimpleNamespace(window=None, result=applied)
        with (
            patch("auto_origin.cleaning_gui.CleaningDialog", return_value=fake),
            patch.object(root, "wait_window"),
        ):
            app.configure_cleaning()
        assert app.cleaning == applied and app.hall_job is app.mr_job is None
        captured = []

        def preview(parent, plan, previous, **kwargs):
            captured.append(plan.data[0].rows[221][3])
            return SimpleNamespace(window=None, result=None)

        with (
            patch("auto_origin.hall_gui.HallDialog", side_effect=preview),
            patch.object(root, "wait_window"),
        ):
            app.configure_hall()
        assert captured == [""]
        assert not errors, errors
        print(
            "CLEANING_GUI_PASS RT-axis click mask undo redo restore zoom record preview",
            flush=True,
        )
        if "--show" in sys.argv:
            visible = CleaningDialog(root, app.data, ElectricalSettings(), applied)
            visible.window.title("人工去除坏点 · 界面验证（模拟数据）")
            visible.region_box.current(0)
            visible.channel_box.current(1)
            visible.change_region()
            visible.selected_rows = {221, 331}
            visible.changed_selection()
            visible.window.wait_window()
    root.destroy()


if __name__ == "__main__":
    main()
