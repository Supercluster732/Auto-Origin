"""Window-local, editable cleaning shortcuts with per-user persistence."""

import json
import os
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from . import dialogs as messagebox

DEFAULTS = {
    "选点 / 框选": "Ctrl+1",
    "框选放大": "Ctrl+2",
    "拖动平移": "Ctrl+3",
    "标记为坏点": "Ctrl+D",
    "恢复所选点": "Ctrl+R",
    "撤销": "Ctrl+Z",
}
CHOICES = [f"Ctrl+{key}" for key in "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + [
    f"F{i}" for i in range(1, 13)
]


def validate(mapping):
    if set(mapping) != set(DEFAULTS) or any(v not in CHOICES for v in mapping.values()):
        raise ValueError("请选择列表中的快捷键。")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("不同操作不能使用相同快捷键。")


class CleaningShortcuts:
    def __init__(self, window, actions):
        self.window, self.actions = window, actions
        self.path = (
            Path(os.environ.get("LOCALAPPDATA", Path.home()))
            / "AutoOrigin"
            / "shortcuts.json"
        )
        self.mapping = dict(DEFAULTS)
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            validate(saved)
            self.mapping = saved
        except (OSError, ValueError, TypeError):
            pass
        self.widgets = {}

        def collect(parent):
            for widget in parent.winfo_children():
                if (
                    isinstance(widget, (ttk.Button, ttk.Radiobutton))
                    and widget.cget("text") in actions
                ):
                    self.widgets[widget.cget("text")] = widget
                collect(widget)

        collect(window)
        self.update_labels()
        window.bind("<KeyPress>", self.dispatch, add="+")

    def update_labels(self):
        for name, widget in self.widgets.items():
            widget.configure(text=f"{name} ({self.mapping[name]})")

    def dispatch(self, event):
        # Do not steal editing shortcuts or keystrokes in parameter inputs.
        if event.widget.winfo_class() in {
            "Entry",
            "TEntry",
            "Text",
            "TCombobox",
            "Spinbox",
        }:
            return
        if event.state & (1 | 8):
            return
        key = ("Ctrl+" if event.state & 4 else "") + event.keysym.upper()
        for name, configured in self.mapping.items():
            if key == configured:
                self.actions[name]()
                return "break"

    def configure(self):
        dialog = tk.Toplevel(self.window)
        dialog.title("坏点处理快捷键")
        dialog.transient(self.window)
        dialog.grab_set()
        body = ttk.Frame(dialog, padding=20)
        body.pack(fill="both", expand=True)
        values = {}
        for row, name in enumerate(DEFAULTS):
            ttk.Label(body, text=name).grid(row=row, column=0, sticky="w", pady=7)
            value = tk.StringVar(value=self.mapping[name])
            values[name] = value
            ttk.Combobox(
                body, textvariable=value, values=CHOICES, state="readonly", width=14
            ).grid(row=row, column=1, padx=20)
        ttk.Label(body, text="仅在坏点窗口生效；输入框内保留文字编辑快捷键。").grid(
            row=6, column=0, columnspan=2, pady=12
        )

        def save():
            mapping = {name: value.get() for name, value in values.items()}
            try:
                validate(mapping)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.path.with_suffix(".tmp")
                temporary.write_text(
                    json.dumps(mapping, ensure_ascii=False), encoding="utf-8"
                )
                temporary.replace(self.path)
            except (OSError, ValueError) as exc:
                messagebox.showerror("快捷键未保存", str(exc), parent=dialog)
                return
            self.mapping = mapping
            self.update_labels()
            dialog.destroy()

        ttk.Button(
            body,
            text="恢复默认",
            command=lambda: [v.set(DEFAULTS[k]) for k, v in values.items()],
        ).grid(row=7, column=0)
        ttk.Button(body, text="保存快捷键", command=save).grid(row=7, column=1)
        self.window.wait_window(dialog)
        if self.window.winfo_exists():
            self.window.grab_set()
