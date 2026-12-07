"""Verify wiring confirmation, dimension persistence and diagram layout."""

import sys
import tkinter as tk
from unittest.mock import patch

from auto_origin.electrical import preprocess
from auto_origin.geometry_gui import GeometryDialog
from auto_origin.hall_gui import HallDialog, MRDialog
from scripts.verify_cleaning_gui import demo


def main():
    root = tk.Tk()
    root.attributes("-alpha", 0)
    plan = preprocess(demo())
    for is_mr in (False, True):
        editor = MRDialog(root, plan) if is_mr else HallDialog(root, plan)
        editor.window.attributes("-alpha", 0)
        dialog = GeometryDialog(
            editor.window, "out_of_plane", ".05", "1", "2", is_mr=is_mr
        )
        dialog.window.attributes("-alpha", 0)
        root.update()

        def visible(w):
            for child in w.winfo_children():
                if child.winfo_manager():
                    assert child.winfo_ismapped(), str(child)
                    assert (
                        child.winfo_y() + child.winfo_height() <= w.winfo_height() + 2
                    ), str(child)
                visible(child)

        visible(dialog.window)
        with patch("auto_origin.geometry_gui.messagebox.showerror") as error:
            dialog.apply()
            error.assert_called_once()
            assert dialog.result is None
        dialog.confirmed.set(True)
        dialog.mode.set("in_plane")
        dialog.changed()
        assert not dialog.confirmed.get()
        dialog.confirmed.set(True)
        dialog.apply()
        editor.geometry_mode, t, w, length = dialog.result
        editor.thickness.set(t)
        editor.width.set(w)
        editor.length.set(length)
        editor.geometry_confirmed = True
        editor.slope.set("0")
        editor.save()
        assert editor.result
        saved = next(iter(editor.result.settings.values()))
        assert saved.geometry_mode == "in_plane"
        assert saved.width_mm == 1 and saved.thickness_mm == 0.05
        restored = (
            MRDialog(root, plan, editor.result)
            if is_mr
            else HallDialog(root, plan, editor.result)
        )
        assert restored.geometry_mode == "in_plane"
        restored.close()
    print(
        "GEOMETRY_GUI_PASS diagrams confirmation mode-switch save restore", flush=True
    )
    if "--show" in sys.argv:
        root.attributes("-alpha", 1)
        root.title("尺寸示意测试")
        shown = GeometryDialog(root, "out_of_plane", ".05", "1", "2")
        shown.window.attributes("-topmost", True)
        shown.window.after(120000, shown.window.destroy)
        shown.window.wait_window()
    root.destroy()


if __name__ == "__main__":
    main()
