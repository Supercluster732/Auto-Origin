"""Choose folder DAT files before any measurement content is parsed."""

import re
import tkinter as tk
from tkinter import ttk


def is_log_file(path):
    return re.fullmatch(r"log(?:[_ -]\d+)?", path.stem, re.IGNORECASE) is not None


class FolderFileDialog:
    def __init__(self, parent, folder, paths):
        self.paths = list(paths)
        self.checked = {i for i, path in enumerate(self.paths) if not is_log_file(path)}
        self.result = None
        self.window = tk.Toplevel(parent)
        self.window.title("选择要读取的电学文件")
        self.window.transient(parent)
        scale = parent.winfo_fpixels("1i") / 96
        self.window.geometry(
            f"{min(round(780 * scale), parent.winfo_screenwidth() - 80)}x"
            f"{min(round(500 * scale), parent.winfo_screenheight() - 100)}"
        )
        self.window.minsize(560, 340)
        footer = ttk.Frame(self.window, padding=(20, 12))
        footer.pack(side="bottom", fill="x")
        self.confirm = ttk.Button(
            footer,
            text="确定 · 读取所选文件",
            style="Accent.TButton",
            command=self.accept,
        )
        self.confirm.pack(side="right")
        ttk.Button(footer, text="取消", command=self.window.destroy).pack(
            side="right", padx=10
        )
        body = ttk.Frame(self.window, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="选择本次需要的数据文件", style="Section.TLabel").pack(
            anchor="w"
        )
        ttk.Label(body, text=str(folder), style="Muted.TLabel", wraplength=760).pack(
            anchor="w", pady=(6, 8)
        )
        ttk.Label(
            body,
            text="点击文件行或按空格勾选；log.dat / log_数字.dat 默认不选。\n"
            "仅根据文件名预选，确认后才读取内容；可手动勾选日志文件。",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(0, 12))
        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(0, 10))
        ttk.Button(actions, text="全选", command=lambda: self.select_all(True)).pack(
            side="left"
        )
        ttk.Button(actions, text="全不选", command=lambda: self.select_all(False)).pack(
            side="left", padx=8
        )
        self.count = tk.StringVar()
        ttk.Label(actions, textvariable=self.count).pack(side="right")
        table_frame = ttk.Frame(body)
        table_frame.pack(fill="both", expand=True)
        self.table = ttk.Treeview(
            table_frame,
            columns=("check", "name", "note"),
            show="headings",
            selectmode="browse",
            height=9,
        )
        for name, text, width in [
            ("check", "读取", 65),
            ("name", "文件名", 380),
            ("note", "提示", 200),
        ]:
            self.table.heading(name, text=text)
            self.table.column(name, width=width, minwidth=50, stretch=name != "check")
        self.table.column("check", anchor="center")
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        for i, path in enumerate(self.paths):
            self.table.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    "",
                    path.name,
                    "疑似日志 · 可手动选择" if is_log_file(path) else "",
                ),
            )
        self.table.bind("<ButtonRelease-1>", self.click)
        self.table.bind("<space>", self.keyboard_toggle)
        self.window.bind("<Return>", lambda _event: self.accept())
        self.window.bind("<Escape>", lambda _event: self.window.destroy())
        self.refresh()
        if self.paths:
            self.table.focus("0")
            self.table.selection_set("0")
        self.table.focus_set()
        self.window.grab_set()

    def refresh(self):
        for i in range(len(self.paths)):
            self.table.set(str(i), "check", "☑" if i in self.checked else "☐")
        self.count.set(f"已选 {len(self.checked)} / {len(self.paths)} 个文件")
        self.confirm.configure(state="normal" if self.checked else "disabled")

    def select_all(self, selected):
        self.checked = set(range(len(self.paths))) if selected else set()
        self.refresh()

    def toggle(self, row):
        index = int(row)
        self.checked.symmetric_difference_update({index})
        self.refresh()

    def click(self, event):
        row = self.table.identify_row(event.y)
        if row and self.table.identify_region(event.x, event.y) == "cell":
            self.toggle(row)

    def keyboard_toggle(self, _event):
        row = self.table.focus()
        if row:
            self.toggle(row)
        return "break"

    def accept(self):
        if self.checked:
            self.result = [
                path for i, path in enumerate(self.paths) if i in self.checked
            ]
            self.window.destroy()
