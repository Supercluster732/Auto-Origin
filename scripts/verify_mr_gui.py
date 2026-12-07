"""Exercise the MR dialog and actual background previews using OPJU raw data."""

import os
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from auto_origin.electrical import preprocess
from auto_origin.gui import App
from auto_origin.hall_gui import HallDialog, MRDialog


def main():
    reports_dir = Path(os.environ["LOCALAPPDATA"]) / "CrashRpt" / "UnsentCrashReports"
    reports_before = set(reports_dir.rglob("crashrpt.xml"))
    root = tk.Tk()
    # Keep test windows invisible while allowing Tk to lay out real widgets.
    root.attributes("-alpha", 0)
    app = App(root)
    errors = []
    messagebox.showerror = lambda *args, **kwargs: errors.append(args)
    app.mode.set("电学数据处理")
    app.change_mode()
    app.load([Path("artifacts/hall_reference_raw.dat")])
    plan = preprocess(app.data, app.get_electrical_settings())
    assert len(plan.temperatures) == 19
    assert "电学数据处理" in root.title()
    assert app.import_button.cget("text") == "导入并处理电学数据"
    # Both dialog variants must initialize and close after sharing the UI code.
    hall = HallDialog(root, plan)
    hall.window.attributes("-alpha", 0)
    hall.close()
    mr = MRDialog(root, plan)
    mr.window.attributes("-alpha", 0)
    root.update()
    assert mr.canvas.winfo_width() > 300
    assert mr.listbox.size() == 19
    assert mr.span.get() == "0.1"
    assert mr.thickness.get() == mr.width.get() == mr.length.get() == ""
    assert mr.settings(mr.items[0]).geometry_factor is None
    mr.thickness.set("0.2")
    mr.width.set("0.874")
    mr.length.set("1.005")
    beats = []

    def heartbeat():
        beats.append(time.monotonic())
        root.after(50, heartbeat)

    heartbeat()
    for index in (0, 10):
        mr.listbox.selection_clear(0, "end")
        mr.listbox.selection_set(index)
        mr.select()
        mr.span.set("0.15" if index == 0 else "0.1")
        mr.preview()
        deadline = time.monotonic() + 120
        while mr.process and time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        assert mr.process is None
        assert not errors, errors
        assert mr.preview_data, mr.status.get()
        for view in ("原始 / Loess", "插值 / 外推", "MR 电阻率", "MR (%)"):
            mr.view.set(view)
            mr.draw()
            assert mr.canvas.find_all()
        print(
            "MR_PREVIEW_PASS", mr.items[index].temperature, mr.status.get(), flush=True
        )
    mr.geometry_confirmed = True  # Synthetic fixture uses the depicted wiring.
    mr.save()
    assert mr.result
    assert mr.result.settings[mr.items[0].key].span == 0.15
    assert mr.result.settings[mr.items[10].key].span == 0.1
    assert len(beats) > 5
    assert max(b - a for a, b in zip(beats, beats[1:])) < 1
    restored = MRDialog(root, plan, mr.result)
    restored.window.attributes("-alpha", 0)
    assert restored.width.get() == "0.874"
    assert restored.span.get() == "0.15"
    restored.close()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        root.update()
        time.sleep(0.01)
    assert set(reports_dir.rglob("crashrpt.xml")) == reports_before, (
        "Origin generated a new crash report"
    )
    root.destroy()
    print("MR_GUI_PASS", len(beats), flush=True)


if __name__ == "__main__":
    main()
