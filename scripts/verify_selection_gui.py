"""Exercise explicit decisions on two synthetic interrupted acquisitions."""

import tkinter as tk
from unittest.mock import patch

from auto_origin.electrical import preprocess
from auto_origin.selection import require_review
from auto_origin.selection_gui import SelectionDialog
from scripts.verify_cleaning_gui import demo


def main():
    data = demo() + demo()
    root = tk.Tk()
    root.attributes("-alpha", 0)
    plan = preprocess(data)
    dialog = SelectionDialog(root, plan)
    dialog.window.attributes("-alpha", 0)
    root.update()
    with patch("auto_origin.selection_gui.messagebox.showerror") as error:
        dialog.apply()
        error.assert_called_once()
        assert dialog.result is None
    for i in range(len(dialog.groups)):
        dialog.group.current(i)
        dialog.refresh()
        root.update()
        assert len(dialog.table.get_children()) == 2
        assert dialog.canvas.find_all()
        dialog.table.selection_set("0")
        dialog.decide(False)
        dialog.table.selection_set("1")
        dialog.decide(True)
    dialog.apply()
    selected = require_review(data, plan, dialog.result)
    assert len(selected.segments) == 2
    assert {s.source for s in selected.segments} == {1}
    assert len(data[0].rows) == 903
    root.destroy()
    print("SELECTION_GUI_PASS pending-block RT-and-field-review source-preserved")


if __name__ == "__main__":
    main()
