"""Manual check: real Tk heartbeat during a background MH+MT Origin import."""

import time
import tkinter as tk
import sys
from pathlib import Path
from tkinter import messagebox

from auto_origin.gui import App


def main():
    root = tk.Tk()
    root.withdraw()
    app = App(root)
    errors = []
    messagebox.showerror = lambda *args: errors.append(args)
    app.load([Path(p) for p in sys.argv[1:]])
    app.formula.set("Fe2O3")
    app.mass.set("10")
    beats = []

    def heartbeat():
        beats.append(time.monotonic())
        root.after(50, heartbeat)

    heartbeat()
    app.import_data()
    deadline = time.monotonic() + 120
    last = ""
    while app.task is not None and time.monotonic() < deadline:
        root.update()
        status = app.status.get()
        if status != last:
            print(status, flush=True)
            last = status
        time.sleep(0.01)
    assert app.task is None, "Origin worker still waiting; inspect its log"
    assert not errors, errors
    assert app.task_result[0] == "done", app.task_result
    assert len(beats) > 5
    assert max(b - a for a, b in zip(beats, beats[1:])) < 1
    print("BACKGROUND_MIXED_PASS", len(beats), app.task_result, flush=True)
    root.destroy()


if __name__ == "__main__":
    main()
