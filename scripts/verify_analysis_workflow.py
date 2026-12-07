"""Exercise caching, branch visibility, shortcuts and readiness without Origin."""

import tkinter as tk
from dataclasses import replace
from unittest.mock import patch

from auto_origin.cleaning_gui import CleaningDialog
from auto_origin.electrical import preprocess
from auto_origin.gui import App
from auto_origin.hall_gui import HallDialog, MRDialog
from scripts.verify_cleaning_gui import demo


def main():
    root = tk.Tk()
    root.attributes("-alpha", 0)
    try:
        app = App(root)
        app.refresh_readiness()
        assert "未设置" in app.geometry_state.cget("text")
        app.electrical_geometry = ("in_plane", ".05", "1", "2")
        app.refresh_readiness()
        assert all("已填" in label.cget("text") for label in app.dimension_states)
        plan = preprocess(demo())
        for cls in (HallDialog, MRDialog):
            dialog = cls(root, plan, geometry=app.electrical_geometry)
            dialog.window.attributes("-alpha", 0)
            first = dialog.items[0]
            second = replace(first, key=first.key + "_second")
            dialog.items.append(second)
            dialog.spans[second.key], dialog.slopes[second.key] = "0.1", ""
            dialog.listbox.insert("end", "第二温度测试")
            root.update()
            cols = [[] for _ in range(26)]
            for xi in (0, 2, 4, 6, 8, 10):
                cols[xi], cols[xi + 1] = [-1, 0, 1], [-1, 0, 1]
            result = {"columns": cols, "note": "缓存测试"}
            dialog.preview_cache[dialog.cache_key()] = result
            with patch(
                "auto_origin.hall_gui.start_preview",
                side_effect=AssertionError("cache must avoid recomputation"),
            ):
                dialog.preview()
                assert dialog.preview_data is result
                for index in (1, 0):
                    dialog.listbox.selection_clear(0, "end")
                    dialog.listbox.selection_set(index)
                    dialog.select()
                    assert (dialog.preview_data is result) == (index == 0)
                dialog.preview()
                dialog.span.set("0.2")
                assert dialog.preview_data is None
                dialog.span.set("0.1")
                assert dialog.preview_data is result
            dialog.sweep.set("下降扫场")
            labels = [
                dialog.canvas.itemcget(i, "text")
                for i in dialog.canvas.find_all()
                if dialog.canvas.type(i) == "text"
            ]
            assert "Loess 下降" in labels and "Loess 上升" not in labels
            dialog.close()
            assert not dialog.preview_cache and dialog.preview_data is None
        clean = CleaningDialog(root, demo())
        clean.window.attributes("-alpha", 0)
        root.update()
        all_rows = {p[0] for p in clean.points}
        clean.sweep.set("下降扫场")
        clean.change_sweep()
        down = {p[0] for p in clean.points}
        clean.sweep.set("上升扫场")
        clean.change_sweep()
        up = {p[0] for p in clean.points}
        assert down | up == all_rows
        assert len(down & up) == 1
        assert len(down) < len(all_rows) and len(up) < len(all_rows)
        clean.window.destroy()
        print(
            "ANALYSIS_WORKFLOW_PASS cache, parameter invalidation, branch filtering, readiness"
        )
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
