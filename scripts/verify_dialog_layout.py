"""Check action visibility and wiring caption spacing at different DPI values."""

import sys
import tkinter as tk
from pathlib import Path

from auto_origin.appearance import configure_appearance, enable_high_dpi
from auto_origin.file_picker import FolderFileDialog
from auto_origin.geometry_gui import GeometryDialog


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def visible_button(button, window):
    assert button.winfo_ismapped()
    x = button.winfo_rootx() - window.winfo_rootx()
    y = button.winfo_rooty() - window.winfo_rooty()
    assert 0 <= x < x + button.winfo_width() <= window.winfo_width()
    assert 0 <= y < y + button.winfo_height() <= window.winfo_height()


def main():
    enable_high_dpi()
    root = tk.Tk()
    root.attributes("-alpha", 0)
    root.tk.call("tk", "scaling", float(sys.argv[1]) * 96 / 72)
    configure_appearance(root)
    root.update()
    try:
        folder = Path(
            "data/measurements/long-folder-name-for-dialog-layout-validation"
        )
        picker = FolderFileDialog(
            root,
            folder,
            [
                folder / name
                for name in ("eto_default.dat", "eto_default_1.dat", "log.dat")
            ],
        )
        picker.window.attributes("-alpha", 0)
        for geometry in (None, "560x340"):
            if geometry:
                picker.window.geometry(geometry)
            root.update()
            visible_button(picker.confirm, picker.window)
        picker.window.destroy()
        dialog = GeometryDialog(
            root, "out_of_plane", ".05", "1", "2", is_mr=True, shared=True
        )
        dialog.window.attributes("-alpha", 0)
        for geometry in (None, "850x600"):
            if geometry:
                dialog.window.geometry(geometry)
            root.update()
            visible_button(dialog.apply_button, dialog.window)
        diagrams = [
            w
            for w in descendants(dialog.window)
            if isinstance(w, tk.Canvas) and len(w.find_all()) > 3
        ]
        assert len(diagrams) == 2
        for canvas in diagrams:
            captions = [canvas.bbox(item) for item in canvas.find_all()[-3:]]
            assert captions[0][3] < captions[1][1] < captions[1][3] < captions[2][1]
            for x0, y0, x1, y1 in captions:
                assert x0 >= 0 and x1 <= canvas.winfo_width()
                assert y1 <= canvas.winfo_height()
        dialog.window.destroy()
        print(
            f"DIALOG_LAYOUT_PASS scale={sys.argv[1]} fixed-footer+long-path+geometry-captions"
        )
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
