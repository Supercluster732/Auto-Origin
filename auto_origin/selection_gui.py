"""Compare interrupted/repeated runs without silently merging or deleting them."""

import math
import tkinter as tk
from tkinter import font, ttk

from . import dialogs as messagebox
from .appearance import scrollable_body, size_dialog
from .cleaning import CHANNELS, data_signatures, finite_resistance
from .electrical import field_column
from .selection import (
    SegmentSelection,
    branch_ranges,
    normalize_kinds,
    review_groups,
    segment_key,
)


class SelectionDialog:
    def __init__(self, parent, plan, previous=None, *, kinds=None, channels=None):
        self.plan = plan
        self.result = None
        self.kinds = normalize_kinds(kinds)
        self.groups = review_groups(plan, kinds=self.kinds)
        if not self.groups:
            raise ValueError("当前所选处理项目没有可审核的分段。")
        all_keys = {segment_key(s) for s in plan.segments if s.kind != "Unassigned"}
        if previous:
            if (
                previous.signatures != data_signatures(plan.data)
                or previous.settings != plan.settings
                or not set(previous.decisions).issubset(all_keys)
                or not set(previous.discarded).issubset(all_keys)
                or any(type(v) is not bool for v in previous.decisions.values())
            ):
                raise ValueError(
                    "文件或切割容差已改变，请重新审核多文件 / 重复温度段。"
                )
        self._preserved_decisions = dict(previous.decisions) if previous else {}
        self.decisions = {
            segment_key(s): (
                previous.decisions[segment_key(s)]
                if previous and segment_key(s) in previous.decisions
                else (True if len(group) == 1 else None)
            )
            for group in self.groups.values()
            for s in group
        }
        self.discarded = dict(previous.discarded) if previous else {}
        self.window = tk.Toplevel(parent)
        self.window.title("多文件 / 重复温度段审核")
        self.scale = size_dialog(self.window, 1150, 850, 950, 650)
        self.window.transient(parent)
        self.window.grab_set()
        frame = scrollable_body(self.window)
        ttk.Label(
            frame,
            text="统一温度分组 · 人工选择保留段",
            font=("Microsoft YaHei UI", 16, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            frame,
            text="同温度的各段可能是重复测量或中断后的续测。请逐段保留 / 不采用，也可保留多段；不自动拼接或平均。",
            wraplength=900,
        ).pack(anchor="w", pady=8)
        controls = ttk.Frame(frame)
        controls.pack(fill="x")
        self.group = ttk.Combobox(
            controls, values=list(self.groups), state="readonly", width=35
        )
        self.group.pack(side="left")
        self.group.bind("<<ComboboxSelected>>", self.refresh)
        present = [c for c in CHANNELS if any(c in d.headers for d in plan.data)]
        if channels is not None:
            preferred = [c for c in channels if c in present]
            available_channels = preferred + [
                c for c in present if c not in preferred
            ]
        else:
            available_channels = present
        if not available_channels:
            available_channels = list(CHANNELS)
        self.channel = ttk.Combobox(
            controls, values=available_channels, state="readonly", width=30
        )
        self.channel.current(0)
        self.channel.pack(side="left", padx=10)
        self.channel.bind("<<ComboboxSelected>>", self.draw)
        self.splitter = tk.PanedWindow(
            frame,
            orient="vertical",
            sashwidth=round(8 * self.scale),
            background="#d5dce5",
            borderwidth=0,
            opaqueresize=True,
            height=round(520 * self.scale),
        )
        self.splitter.pack(fill="both", expand=True, pady=8)
        review = ttk.Frame(self.splitter)
        self.splitter.add(review, minsize=round(150 * self.scale), stretch="never")
        actions = ttk.Frame(review)
        actions.pack(side="bottom", fill="x", pady=6)
        table_frame = ttk.Frame(review)
        table_frame.pack(fill="both", expand=True)
        self.table = ttk.Treeview(
            table_frame,
            columns=("source", "rows", "range", "points", "decision"),
            show="headings",
            height=4,
            selectmode="extended",
        )
        for key, label, width in [
            ("source", "来源文件（序号与完整路径）", 390),
            ("rows", "原始行号", 130),
            ("range", "磁场 T / RT 温区 K", 190),
            ("points", "行数", 70),
            ("decision", "人工决定", 100),
        ]:
            self.table.heading(key, text=label)
            self.table.column(key, width=width, minwidth=50)
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        self.table.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(
            table_frame, orient="horizontal", command=self.table.xview
        )
        scrollbar.grid(row=1, column=0, sticky="ew")
        vertical = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.table.yview
        )
        vertical.grid(row=0, column=1, sticky="ns")
        self.table.configure(xscrollcommand=scrollbar.set, yscrollcommand=vertical.set)
        for label, value in [
            ("保留所选段", True),
            ("不采用所选段", False),
            ("重置为待决定", None),
        ]:
            ttk.Button(
                actions, text=label, command=lambda v=value: self.decide(v)
            ).pack(side="left", padx=4)
        ttk.Button(actions, text="选择保留的扫场支线…", command=self.branches).pack(
            side="left", padx=4
        )
        ttk.Label(actions, text="可多选整段").pack(side="left", padx=10)
        bottom = ttk.Frame(frame)
        bottom.pack(side="bottom", fill="x", pady=6)
        ttk.Button(bottom, text="应用并返回", command=self.apply).pack(side="right")
        ttk.Button(bottom, text="取消", command=self.window.destroy).pack(
            side="right", padx=8
        )
        self.status = tk.StringVar()
        ttk.Label(bottom, textvariable=self.status).pack(side="left")
        self.canvas = tk.Canvas(
            self.splitter,
            background="white",
            highlightthickness=0,
            height=round(320 * self.scale),
        )
        self.splitter.add(
            self.canvas, minsize=round(280 * self.scale), stretch="always"
        )
        self.canvas.bind("<Configure>", self.draw)
        if self.groups:
            self.group.current(0)
        self.refresh()

    def refresh(self, *_):
        self.table.delete(*self.table.get_children())
        for i, s in enumerate(self.groups.get(self.group.get(), [])):
            item = self.plan.data[s.source]
            axis = (
                item.headers.index("Temperature (K)")
                if s.kind == "RT"
                else field_column(item)
            )
            values = [
                float(row[axis]) / (1 if s.kind == "RT" else 10000)
                for row in item.rows[s.start : s.stop]
            ]
            state = self.decisions[segment_key(s)]
            self.table.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    f"{s.source + 1}. {item.path}",
                    f"{s.start + 1}–{s.stop}",
                    f"{min(values):g} → {max(values):g}",
                    len(values),
                    "待决定"
                    if state is None
                    else f"保留（弃{len(self.discarded[segment_key(s)])}支）"
                    if state and self.discarded.get(segment_key(s))
                    else "保留"
                    if state
                    else "不采用",
                ),
            )
        pending = sum(v is None for v in self.decisions.values())
        self.status.set(
            f"全批次：{len(self.groups)} 个分组，{pending} 段待决定，{sum(v is True for v in self.decisions.values())} 段保留"
        )
        self.draw()

    def branches(self):
        rows = self.table.selection()
        if len(rows) != 1:
            messagebox.showinfo(
                "扫场支线", "请先选中一个恒温扫场段。", parent=self.window
            )
            return
        segment = self.groups[self.group.get()][int(rows[0])]
        if segment.kind != "Field":
            messagebox.showinfo("扫场支线", "请选择恒温扫场段。", parent=self.window)
            return
        key = segment_key(segment)
        dialog = tk.Toplevel(self.window)
        dialog.title("选择保留的扫场支线")
        dialog.transient(self.window)
        dialog.grab_set()
        ttk.Label(dialog, text="按采集顺序列出。取消勾选要舍弃的支线。").pack(
            padx=14, pady=8
        )
        choices = []
        for i, (a, b, first, last) in enumerate(branch_ranges(self.plan, segment)):
            choice = tk.BooleanVar(dialog, value=i not in self.discarded.get(key, ()))
            choices.append(choice)
            ttk.Checkbutton(
                dialog,
                variable=choice,
                text=f"第 {i + 1} 支　{first / 10000:g} → {last / 10000:g} T　行 {a + 1}–{b}",
            ).pack(anchor="w", padx=14)

        def accept():
            dropped = tuple(i for i, choice in enumerate(choices) if not choice.get())
            if len(dropped) == len(choices):
                messagebox.showinfo(
                    "扫场支线",
                    "请至少保留一支，整段舍弃可用「不采用所选段」。",
                    parent=dialog,
                )
                return
            self.discarded[key] = dropped
            self.decisions[key] = True
            dialog.destroy()
            self.window.grab_set()
            self.refresh()

        ttk.Button(dialog, text="应用支线选择", command=accept).pack(pady=8)

    def decide(self, value):
        group = self.groups.get(self.group.get(), [])
        for index in self.table.selection():
            self.decisions[segment_key(group[int(index)])] = value
        self.refresh()

    def draw(self, *_):
        c = self.canvas
        c.delete("all")
        curves = []
        colors = ("#2563eb", "#dc2626", "#059669", "#9333ea", "#c26806", "#0891b2")
        for i, s in enumerate(self.groups.get(self.group.get(), [])):
            item = self.plan.data[s.source]
            axis = (
                item.headers.index("Temperature (K)")
                if s.kind == "RT"
                else field_column(item)
            )
            pts = []
            for row in range(s.start, s.stop):
                y = finite_resistance(item, row, self.channel.get())
                x = float(item.rows[row][axis]) / (1 if s.kind == "RT" else 10000)
                if y is not None and math.isfinite(x):
                    pts.append((x, y))
            curves.append((i, s, pts))
        points = [p for _, _, pts in curves for p in pts]
        if not points:
            c.create_text(250, 50, text="当前通道没有有效数据。")
            return
        x0, x1 = min(x for x, _ in points), max(x for x, _ in points)
        y0, y1 = min(y for _, y in points), max(y for _, y in points)
        dx, dy = max(x1 - x0, 1e-9), max(y1 - y0, 1e-12)
        scale = self.scale
        tick_font = font.nametofont("TkDefaultFont")
        tick_labels = [f"{y0 + dy * j / 4:.4g}" for j in range(5)]
        left = max(
            round(95 * scale), max(tick_font.measure(t) for t in tick_labels) + 16
        )
        top, right, bottom = (
            35 * scale,
            c.winfo_width() - 230 * scale,
            c.winfo_height() - 55 * scale,
        )
        if right <= left or bottom <= top:
            return
        c.create_rectangle(left, top, right, bottom, outline="#9ca3af")
        for j in range(5):
            c.create_text(
                left - 8 * scale,
                bottom - (bottom - top) * j / 4,
                anchor="e",
                text=f"{y0 + dy * j / 4:.4g}",
            )
            c.create_text(
                left + (right - left) * j / 4,
                bottom + 16 * scale,
                text=f"{x0 + dx * j / 4:.4g}",
            )
        c.create_text(left, 14 * scale, anchor="w", text=self.channel.get())
        c.create_text(
            (left + right) / 2,
            bottom + 38 * scale,
            text="温度 (K)" if self.group.get().startswith("RT") else "磁场 (T)",
        )
        for i, s, pts in curves:
            color = colors[i % len(colors)]
            c.create_text(
                right + 12 * scale,
                top + i * 24 * scale,
                anchor="w",
                fill=color,
                text=f"文件{s.source + 1} · 行{s.start + 1}–{s.stop}",
            )
            pixels = set()
            for x, y in pts:
                px, py = (
                    round(left + (x - x0) / dx * (right - left)),
                    round(bottom - (y - y0) / dy * (bottom - top)),
                )
                if (px, py) not in pixels:
                    c.create_oval(
                        px - 2, py - 2, px + 2, py + 2, fill=color, outline=""
                    )
                    pixels.add((px, py))

    def apply(self):
        if any(v is None for v in self.decisions.values()):
            messagebox.showerror(
                "还有待决定段",
                "请对所有分组中的待决定段逐一选择保留或不采用。",
                parent=self.window,
            )
            return
        merged_decisions = dict(self._preserved_decisions)
        merged_decisions.update(self.decisions)
        self.result = SegmentSelection(
            data_signatures(self.plan.data),
            self.plan.settings,
            merged_decisions,
            dict(self.discarded),
        )
        self.window.destroy()
