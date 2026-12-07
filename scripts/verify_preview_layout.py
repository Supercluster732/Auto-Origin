"""Check minimum plot space at a requested DPI without invoking Origin."""

import sys
import tkinter as tk

from auto_origin.appearance import configure_appearance, enable_high_dpi
from auto_origin.cleaning_gui import CleaningDialog
from auto_origin.electrical import preprocess
from auto_origin.hall_gui import HallDialog, MRDialog
from auto_origin.selection_gui import SelectionDialog
from scripts.verify_cleaning_gui import demo


def main():
    enable_high_dpi()
    root = tk.Tk()
    root.attributes("-alpha", 0)
    root.tk.call("tk", "scaling", float(sys.argv[1]) * 96 / 72)
    configure_appearance(root)
    root.update()
    data = demo() + demo()
    plan = preprocess(data)
    scale = root.winfo_fpixels("1i") / 96
    try:
        for cls in (SelectionDialog, CleaningDialog, HallDialog, MRDialog):
            dialog = cls(root, data if cls is CleaningDialog else plan)
            dialog.window.attributes("-alpha", 0)
            root.update()
            minimum = round((280 if cls is SelectionDialog else 300) * scale)
            for geometry in (None, "950x650"):
                if geometry:
                    dialog.window.geometry(geometry)
                    root.update()
                assert dialog.canvas.winfo_height() >= minimum, (
                    cls.__name__,
                    dialog.canvas.winfo_height(),
                    minimum,
                )
                assert dialog.canvas.winfo_width() >= 450
            if cls is SelectionDialog:
                # Attempt to give all vertical space to the table: plot stays usable.
                dialog.splitter.sash_place(0, 0, 10000)
                root.update()
                assert dialog.canvas.winfo_height() >= minimum
            dialog.window.destroy()
        print(
            f"PREVIEW_LAYOUT_PASS scale={sys.argv[1]} selection/cleaning/Hall/MR default+small+splitter"
        )
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
