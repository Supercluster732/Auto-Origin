"""Manual point selection before electrical analysis; no automatic rejection."""

import json
import math
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from . import dialogs as messagebox
from .appearance import scrollable_body, size_dialog
from .cleaning import (
    CleaningEditor,
    CleaningPlan,
    finite_resistance,
    parse_row_selection,
)
from .electrical import field_column, preprocess


def plain_number(value, significant=None):
    from decimal import Decimal, InvalidOperation

    try:
        if significant is not None:
            value = format(float(value), f".{significant}g")
        number = Decimal(str(value))
        if not number.is_finite():
            return str(value)
        text = format(number, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    except (ValueError, InvalidOperation):
        return str(value)


class CleaningDialog:
    def __init__(
        self,
        parent,
        data,
        settings=None,
        previous=None,
        *,
        magnetic=False,
        thermal=False,
        preferred_channel=None,
    ):
        from .magnetic_cleaning import MagneticCleaningPlan

        self.magnetic = magnetic
        self.thermal = thermal
        self.preferred_channel = preferred_channel
        self.plan_type = MagneticCleaningPlan if magnetic else CleaningPlan
        if thermal:
            from .thermal import ThermalCleaningPlan

            self.plan_type = ThermalCleaningPlan
            self.thermal_channels = {}
        self.channels = self.plan_type.channels
        self.value_name = "磁矩" if magnetic else "电阻"
        self.value_unit = "emu" if magnetic else "Ω"
        if thermal:
            self.value_name, self.value_unit = "热学信号", ""
        if not data:
            raise ValueError("请先选择数据文件。")
        self.data = data
        if not magnetic and not thermal and previous is None:
            from .marked_dat import marked_plan

            previous = marked_plan(data)
        self.editor = CleaningEditor(data, previous, self.plan_type)
        self.thermal_ranges = dict(getattr(previous, "field_ranges", {}))
        self.thermal_disabled = set(getattr(previous, "disabled_temperatures", set()))
        self.segments = (
            [] if magnetic or thermal else preprocess(data, settings).segments
        )
        self.result = None
        self.source = 0
        self.selected_rows = set()
        self.view = None
        self.screen_points = []
        self.drag = None
        self.rectangle = None
        self.table_rebuilding = False
        self.window = tk.Toplevel(parent)
        self.window.title(
            "人工去除坏点 · "
            + (
                "热学原始数据"
                if thermal
                else "磁学 MH / MT"
                if magnetic
                else "电学原始数据"
            )
        )
        scale = size_dialog(self.window, 1280, 950, 1040, 730)
        self.window.transient(parent)
        self.window.grab_set()
        self.window.protocol("WM_DELETE_WINDOW", self.cancel)
        frame = scrollable_body(self.window)
        ttk.Label(
            frame, text="人工去除坏点", font=("Microsoft YaHei UI", 17, "bold")
        ).pack(anchor="w")
        ttk.Label(
            frame,
            text="选择数据段 → 点击或框选点 → 标记 / 恢复 → 应用。剔除按通道记录，原始 DAT 和原始行号保留。",
        ).pack(anchor="w", pady=(4, 10))

        filters = ttk.Frame(frame)
        filters.pack(fill="x")
        self.file_box = ttk.Combobox(
            filters,
            state="readonly",
            width=29,
            values=[f"{i + 1}. {d.path.name}" for i, d in enumerate(data)],
        )
        self.file_box.current(0)
        self.file_box.pack(side="left", padx=(0, 8))
        self.file_box.bind("<<ComboboxSelected>>", self.change_file)
        self.region_box = ttk.Combobox(filters, state="readonly", width=34)
        self.region_box.pack(side="left", padx=(0, 8))
        self.region_box.bind("<<ComboboxSelected>>", self.change_region)
        self.channel_box = ttk.Combobox(filters, state="readonly", width=23)
        self.channel_box.pack(side="left", padx=(0, 8))
        self.channel_box.bind("<<ComboboxSelected>>", self.change_region)
        self.axis = tk.StringVar(value="原始数据行号")
        self.axis_box = ttk.Combobox(
            filters,
            textvariable=self.axis,
            state="readonly",
            width=15,
            values=["原始数据行号", "磁场 (T)", "温度 (K)"],
        )
        self.axis_box.pack(side="left")
        self.axis_box.bind("<<ComboboxSelected>>", lambda *_: self.refresh_points())

        navigation = ttk.Frame(frame)
        navigation.pack(fill="x", pady=(8, 3))
        if not magnetic:
            ttk.Button(
                navigation, text="上一温度 / 段", command=lambda: self.step_region(-1)
            ).pack(side="left", padx=3)
            ttk.Button(
                navigation, text="下一温度 / 段", command=lambda: self.step_region(1)
            ).pack(side="left", padx=3)
        self.mode = tk.StringVar(value="选点 / 框选")
        for name in ("选点 / 框选", "框选放大", "拖动平移"):
            ttk.Radiobutton(navigation, text=name, value=name, variable=self.mode).pack(
                side="left", padx=(0, 10)
            )
        ttk.Button(navigation, text="显示全图", command=self.reset_view).pack(
            side="left", padx=6
        )
        self.show_excluded = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            navigation,
            text="显示已剔除点（灰色 ×）",
            variable=self.show_excluded,
            command=self.draw,
        ).pack(side="left", padx=10)
        ttk.Label(navigation, text="滚轮缩放；Ctrl 多选").pack(side="right")

        branchbar = ttk.Frame(frame)
        branchbar.pack(fill="x", pady=4)
        ttk.Label(branchbar, text="显示扫描方向").pack(side="left")
        self.sweep = tk.StringVar(value="全部")
        self.sweep_box = ttk.Combobox(
            branchbar,
            textvariable=self.sweep,
            values=["全部", "下降扫场", "上升扫场"],
            state="readonly",
            width=14,
        )
        self.sweep_box.pack(side="left", padx=8)
        self.sweep_box.bind("<<ComboboxSelected>>", lambda *_: self.change_sweep())
        ttk.Label(
            branchbar, text="下降：高场→低场；上升：低场→高场；仅影响显示与选点"
        ).pack(side="left")
        ttk.Button(
            branchbar, text="自定义快捷键…", command=lambda: self.shortcuts.configure()
        ).pack(side="right")
        if thermal:
            region_controls = ttk.LabelFrame(
                frame, text="当前温度的处理范围 / 停用", padding=6
            )
            region_controls.pack(fill="x", pady=5)
            self.range_start, self.range_end = tk.StringVar(), tk.StringVar()
            self.temperature_disabled = tk.BooleanVar()
            ttk.Label(region_controls, text="磁场范围 a (T)").pack(side="left")
            ttk.Entry(region_controls, textvariable=self.range_start, width=10).pack(
                side="left", padx=5
            )
            ttk.Label(region_controls, text="至 b (T)").pack(side="left")
            ttk.Entry(region_controls, textvariable=self.range_end, width=10).pack(
                side="left", padx=5
            )
            ttk.Button(
                region_controls,
                text="应用范围（空白恢复全部）",
                command=self.save_thermal_scope,
            ).pack(side="left", padx=5)
            ttk.Checkbutton(
                region_controls,
                text="停用此温度：仅导入，book 标记 KFalse",
                variable=self.temperature_disabled,
                command=self.save_thermal_scope,
            ).pack(side="left", padx=8)
        self.canvas = tk.Canvas(
            frame,
            background="#ffffff",
            highlightthickness=1,
            highlightbackground="#d5dce5",
            height=round(300 * scale),
        )
        self.canvas.pack(fill="both", expand=True, pady=6)
        self.canvas.bind("<Configure>", lambda *_: self.draw())
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<MouseWheel>", self.zoom)
        self.canvas.bind("<Delete>", lambda *_: self.mark())
        self.hover_text = tk.StringVar(
            value="蓝色：保留；灰色 ×：已剔除；橙色：已选择。"
        )
        ttk.Label(frame, textvariable=self.hover_text).pack(anchor="w")

        edit = ttk.LabelFrame(frame, text="对所选原始数据点操作", padding=8)
        edit.pack(fill="x", pady=8)
        self.target = tk.StringVar(value="仅当前通道")
        ttk.Combobox(
            edit,
            textvariable=self.target,
            values=["仅当前通道"]
            if magnetic or thermal
            else ["仅当前通道", "两个电阻通道"],
            state="readonly",
            width=16,
        ).pack(side="left", padx=(0, 8))
        ttk.Label(edit, text="原因（可选）").pack(side="left")
        self.reason = tk.StringVar(value="")
        ttk.Combobox(
            edit,
            textvariable=self.reason,
            width=19,
            values=["尖峰", "接触不良", "仪器异常", "其他"],
        ).pack(side="left", padx=6)
        ttk.Button(edit, text="标记为坏点", command=self.mark).pack(side="left", padx=4)
        ttk.Button(
            edit, text="恢复所选点", command=lambda: self.mark(restore=True)
        ).pack(side="left", padx=4)
        self.undo_button = ttk.Button(edit, text="撤销", command=self.undo)
        self.undo_button.pack(side="left", padx=(16, 4))
        self.redo_button = ttk.Button(edit, text="重做", command=self.redo)
        self.redo_button.pack(side="left", padx=4)
        ttk.Button(edit, text="取消选点", command=self.clear_selection).pack(
            side="right"
        )

        precise = ttk.Frame(frame)
        precise.pack(fill="x", pady=(0, 6))
        ttk.Label(precise, text="按原始数据行号选择").pack(side="left")
        self.row_text = tk.StringVar()
        entry = ttk.Entry(precise, textvariable=self.row_text, width=24)
        entry.pack(side="left", padx=6)
        entry.bind("<Return>", lambda *_: self.select_rows())
        ttk.Button(precise, text="选择", command=self.select_rows).pack(side="left")
        ttk.Label(precise, text="例如 1501,1505-1510；行号不含文件头和列名").pack(
            side="left", padx=8
        )
        self.table_mode = tk.StringVar(value="所选点")
        box = ttk.Combobox(
            precise,
            textvariable=self.table_mode,
            state="readonly",
            width=16,
            values=["所选点", "本区已剔除点"],
        )
        box.pack(side="right")
        box.bind("<<ComboboxSelected>>", lambda *_: self.refresh_table())
        table_frame = ttk.Frame(frame)
        table_frame.pack(fill="x")
        names = ("row", "temperature", "field", "ch1", "ch2", "state", "reason")
        self.table = ttk.Treeview(
            table_frame, columns=names, show="headings", height=6, selectmode="extended"
        )
        for name, title, width in zip(
            names,
            (
                "原始数据行",
                "温度 (K)",
                "Field (Oe)",
                "当前通道" if thermal else "Moment (emu)" if magnetic else "Ch1 (Ω)",
                "" if magnetic else "Ch2 (Ω)",
                "剔除通道",
                "原因",
            ),
            (90, 110, 120, 140, 140, 110, 200),
        ):
            self.table.heading(name, text=title)
            self.table.column(name, width=width, minwidth=65)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side="left", fill="x", expand=True)
        scroll.pack(side="right", fill="y")
        self.table.bind("<<TreeviewSelect>>", self.table_selection)
        self.table.bind("<Delete>", lambda *_: self.mark())
        if magnetic or thermal:
            self.table.configure(
                displaycolumns=("row", "temperature", "field", "ch1", "state", "reason")
            )

        bottom = ttk.Frame(frame)
        bottom.pack(fill="x", pady=(10, 0))
        ttk.Button(bottom, text="载入剔除记录…", command=self.load_record).pack(
            side="left"
        )
        ttk.Button(bottom, text="导出剔除记录…", command=self.save_record).pack(
            side="left", padx=8
        )
        if not magnetic and not thermal:
            ttk.Button(bottom, text="坏点标记另存为…", command=self.save_marked).pack(
                side="left", padx=4
            )
        ttk.Button(bottom, text="取消", command=self.cancel).pack(side="right")
        ttk.Button(bottom, text="应用并返回", command=self.apply).pack(
            side="right", padx=8
        )
        self.summary = tk.StringVar()
        ttk.Label(frame, textvariable=self.summary, wraplength=1150).pack(
            anchor="w", pady=(7, 0)
        )
        from .shortcuts import CleaningShortcuts

        self.shortcuts = CleaningShortcuts(
            self.window,
            {
                "选点 / 框选": lambda: self.mode.set("选点 / 框选"),
                "框选放大": lambda: self.mode.set("框选放大"),
                "拖动平移": lambda: self.mode.set("拖动平移"),
                "标记为坏点": self.mark,
                "恢复所选点": lambda: self.mark(restore=True),
                "撤销": self.undo,
            },
        )
        self.change_file()

    @property
    def channel(self):
        return self.channels[self.channel_box.current()]

    @property
    def scope(self):
        return self.regions[self.region_box.current()]

    def change_file(self, *_):
        if (
            self.thermal
            and hasattr(self, "regions")
            and self.file_box.current() != self.source
        ):
            if not self.save_thermal_scope():
                self.file_box.current(self.source)
                return
        self.source = self.file_box.current()
        item = self.data[self.source]
        if self.magnetic:
            axes = ["原始数据行号"]
            if "Magnetic Field (Oe)" in item.headers:
                axes.append("磁场 (T)")
            if "Temperature (K)" in item.headers:
                axes.append("温度 (K)")
            self.axis_box.configure(values=axes)
        self.regions = [(0, len(item.rows), "All")]
        labels = [f"全部数据 · {len(item.rows)} 行"]
        if self.thermal:
            from .thermal import thermal_name

            if self.channel_box.get():
                self.thermal_channels[self.thermal_main] = self.channel_box.get()
            name = thermal_name(item.path)
            self.thermal_main = not name["raw"]
            temperature_label = "PPMS (K)" if name["heater"] else "温度 (K)"
            self.table.heading("temperature", text=temperature_label)
            self.axis_box.configure(values=["原始数据行号", "磁场 (T)", temperature_label])
            if name["heater"]:
                labels[0] = f"样品 {item.temperature:.1f} K · {labels[0]}"
        for segment in sorted(
            self.segments,
            key=lambda s: (s.kind != "Field", s.temperature or 0, s.start),
        ):
            if segment.source == self.source:
                label = (
                    f"{segment.temperature:g} K 扫场"
                    if segment.kind == "Field"
                    else segment.kind
                )
                labels.append(f"{label} · 行 {segment.start + 1}–{segment.stop}")
                self.regions.append((segment.start, segment.stop, segment.kind))
        if not self.magnetic and len(labels) > 1:
            # Open one temperature/segment at a time; the full-file view remains
            # available explicitly for unassigned rows and audit operations.
            self.regions = self.regions[1:] + self.regions[:1]
            labels = labels[1:] + labels[:1]
        self.region_box.configure(values=labels)
        self.region_box.current(0)
        if self.thermal:
            relevant = (
                ("dT", "dV mean", "dN mean", "Power")
                if self.thermal_main
                else ("dT mean", "dV mean", "dN mean", "Current")
            )
            self.channels = tuple(c for c in relevant if c in item.headers)
            self.channel_box.configure(values=self.channels)
            previous = self.thermal_channels.get(self.thermal_main)
            self.channel_box.current(
                self.channels.index(previous) if previous in self.channels else 0
            )
        elif self.magnetic:
            self.channel_box.configure(values=["Moment"])
            self.channel_box.current(0)
        else:
            present = tuple(c for c in CleaningPlan.channels if c in item.headers)
            self.channels = present or CleaningPlan.channels
            self.channel_box.configure(
                values=[c.removesuffix(" (Ohms)") for c in self.channels]
            )
            self.channel_box.current(
                self.channels.index(self.preferred_channel)
                if self.preferred_channel in self.channels
                else 0
            )
            if len(self.channels) < 2:
                self.target.set("仅当前通道")
        if self.thermal:
            limits = self.thermal_ranges.get(item.temperature)
            self.range_start.set("" if limits is None else plain_number(limits[0]))
            self.range_end.set("" if limits is None else plain_number(limits[1]))
            self.temperature_disabled.set(item.temperature in self.thermal_disabled)
        self.change_region()

    def step_region(self, direction):
        if self.thermal:
            from .thermal import thermal_name

            temperatures = sorted({d.temperature for d in self.data})
            index = temperatures.index(self.data[self.source].temperature) + direction
            if 0 <= index < len(temperatures):
                current = thermal_name(self.data[self.source].path)

                def priority(i):
                    name = thermal_name(self.data[i].path)
                    return (
                        name["raw"] != current["raw"],
                        self.channel not in self.data[i].headers,
                        name["a"].startswith("n") != current["a"].startswith("n"),
                        (name["a"], name["b"]) != (current["a"], current["b"]),
                    )

                candidates = (
                    i
                    for i, d in enumerate(self.data)
                    if d.temperature == temperatures[index]
                )
                target = min(candidates, key=priority)
                self.file_box.current(target)
                self.change_file()
            return
        index = self.region_box.current() + direction
        if 0 <= index < len(self.regions):
            self.region_box.current(index)
            self.change_region()

    def change_region(self, *_):
        kind = self.scope[2]
        self.axis.set(
            "温度 (K)"
            if kind == "RT"
            else "磁场 (T)"
            if kind == "Field"
            else "原始数据行号"
        )
        if self.magnetic:
            from .batch import measurement_kind

            self.axis.set(
                "温度 (K)"
                if measurement_kind(self.data[self.source].path) == "MT"
                else "磁场 (T)"
            )
        if self.thermal:
            self.axis.set("磁场 (T)")
            self.value_unit = (
                "K"
                if self.channel.startswith("dT")
                else "W"
                if self.channel == "Power"
                else "A"
                if self.channel == "Current"
                else "V"
                if self.channel == "Source V"
                else "μV"
            )
        self.selected_rows.clear()
        self.refresh_points()

    def change_sweep(self):
        self.selected_rows.clear()
        self.refresh_points()

    def refresh_points(self):
        item = self.data[self.source]
        start, stop, _ = self.scope
        column = None
        if self.axis.get() in ("温度 (K)", "PPMS (K)"):
            column = item.headers.index("Temperature (K)")
        elif self.axis.get() == "磁场 (T)":
            column = field_column(item)
        allowed = None
        if self.scope[2] == "Field" or (
            self.magnetic and self.axis.get() == "磁场 (T)"
        ):
            from .hall import split_branches

            try:
                fields = [
                    float(item.rows[row][field_column(item)])
                    for row in range(start, stop)
                ]
                down, up = split_branches(fields, list(range(start, stop)))
                choices = (
                    ["全部"]
                    + (["下降扫场"] if down[0] else [])
                    + (["上升扫场"] if up[0] else [])
                )
                self.sweep_box.configure(values=choices, state="readonly")
                if self.sweep.get() not in choices:
                    self.sweep.set("全部")
                if self.sweep.get() != "全部":
                    allowed = set((down if self.sweep.get() == "下降扫场" else up)[1])
            except ValueError:
                self.sweep.set("全部")
                self.sweep_box.configure(state="disabled")
        else:
            self.sweep.set("全部")
            self.sweep_box.configure(state="disabled")
        self.points = []
        for row in range(start, stop):
            if (
                self.thermal
                and self.thermal_main
                and item.temperature in self.thermal_ranges
            ):
                low, high = self.thermal_ranges[item.temperature]
                if (
                    not low * 10000
                    <= float(item.rows[row][field_column(item)])
                    <= high * 10000
                ):
                    continue
            if allowed is not None and row not in allowed:
                continue
            y = finite_resistance(item, row, self.channel)
            if y is None:
                continue
            try:
                x = (
                    row + 1
                    if self.axis.get() == "原始数据行号"
                    else float(item.rows[row][column])
                )
            except ValueError:
                continue
            if self.axis.get() == "磁场 (T)":
                x /= 10000
            if math.isfinite(x):
                self.points.append((row, x, y))
        self.reset_view()
        self.refresh_table()
        self.update_summary()

    def reset_view(self):
        if self.points:
            xs = [p[1] for p in self.points]
            ys = [p[2] for p in self.points]
            xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
            dx = max((xmax - xmin) * 0.04, abs(xmax) * 1e-6, 1e-9)
            dy = max((ymax - ymin) * 0.07, abs(ymax) * 1e-6, 1e-12)
            self.view = (xmin - dx, xmax + dx, ymin - dy, ymax + dy)
        else:
            self.view = None
        self.draw()

    def bounds(self):
        return 105, 32, self.canvas.winfo_width() - 24, self.canvas.winfo_height() - 48

    def to_data(self, px, py):
        left, top, right, bottom = self.bounds()
        xmin, xmax, ymin, ymax = self.view
        return (
            xmin + (px - left) / (right - left) * (xmax - xmin),
            ymax - (py - top) / (bottom - top) * (ymax - ymin),
        )

    def draw(self):
        c = self.canvas
        c.delete("all")
        self.screen_points = []
        left, top, right, bottom = self.bounds()
        if right <= left or bottom <= top:
            return
        if self.view is None:
            c.create_text(
                (left + right) / 2,
                (top + bottom) / 2,
                text=f"本区没有此通道的有效{self.value_name}点，请切换通道或数据段。",
                fill="#667085",
            )
            return
        xmin, xmax, ymin, ymax = self.view
        for i in range(5):
            px, py = left + (right - left) * i / 4, bottom - (bottom - top) * i / 4
            c.create_line(left, py, right, py, fill="#edf0f4")
            c.create_text(
                left - 8,
                py,
                anchor="e",
                text=plain_number(ymin + (ymax - ymin) * i / 4, 6),
            )
            c.create_text(
                px, bottom + 16, text=plain_number(xmin + (xmax - xmin) * i / 4, 6)
            )
        c.create_rectangle(left, top, right, bottom, outline="#8c98a8")
        c.create_text(
            left, 14, anchor="w", text=f"{self.channel_box.get()} ({self.value_unit})"
        )
        c.create_text((left + right) / 2, bottom + 37, text=self.axis.get())
        occupied = set()
        overlays = []
        for row, x, y in self.points:
            if not (xmin <= x <= xmax and ymin <= y <= ymax):
                continue
            excluded = (self.source, row, self.channel) in self.editor.excluded
            if excluded and not self.show_excluded.get():
                continue
            px = left + (x - xmin) / (xmax - xmin) * (right - left)
            py = bottom - (y - ymin) / (ymax - ymin) * (bottom - top)
            self.screen_points.append((row, px, py))
            if row in self.selected_rows:
                overlays.append((px, py))
            token = (int(px), int(py), excluded)
            if token in occupied:
                continue
            occupied.add(token)
            if excluded:
                c.create_line(px - 3, py - 3, px + 3, py + 3, fill="#929bab")
                c.create_line(px - 3, py + 3, px + 3, py - 3, fill="#929bab")
            else:
                c.create_oval(
                    px - 2, py - 2, px + 2, py + 2, fill="#2563eb", outline=""
                )
        for px, py in overlays:
            c.create_oval(px - 4, py - 4, px + 4, py + 4, outline="#e57914", width=2)

    def inside(self, event):
        left, top, right, bottom = self.bounds()
        return (
            self.view is not None
            and left <= event.x <= right
            and top <= event.y <= bottom
        )

    def press(self, event):
        if not self.inside(event):
            return
        self.canvas.focus_set()
        self.drag = (event.x, event.y, self.view)

    def motion(self, event):
        if self.drag is None:
            return
        x0, y0, initial = self.drag
        if self.mode.get() == "拖动平移":
            left, top, right, bottom = self.bounds()
            xmin, xmax, ymin, ymax = initial
            dx = (event.x - x0) / (right - left) * (xmax - xmin)
            dy = (event.y - y0) / (bottom - top) * (ymax - ymin)
            self.view = (xmin - dx, xmax - dx, ymin + dy, ymax + dy)
            self.draw()
        else:
            if self.rectangle:
                self.canvas.delete(self.rectangle)
            self.rectangle = self.canvas.create_rectangle(
                x0, y0, event.x, event.y, outline="#e57914", dash=(4, 3)
            )

    def release(self, event):
        if self.drag is None:
            return
        x0, y0, _ = self.drag
        self.drag = None
        if self.rectangle:
            self.canvas.delete(self.rectangle)
            self.rectangle = None
        if self.mode.get() == "拖动平移":
            return
        if self.mode.get() == "框选放大":
            if abs(event.x - x0) > 8 and abs(event.y - y0) > 8:
                a, b = self.to_data(x0, y0), self.to_data(event.x, event.y)
                self.view = (
                    min(a[0], b[0]),
                    max(a[0], b[0]),
                    min(a[1], b[1]),
                    max(a[1], b[1]),
                )
                self.draw()
            return
        if math.hypot(event.x - x0, event.y - y0) < 6:
            nearest = self.nearest(event.x, event.y)
            rows = {nearest[0]} if nearest else set()
            self.selected_rows = self.selected_rows ^ rows if event.state & 4 else rows
        else:
            rows = {
                row
                for row, x, y in self.screen_points
                if min(x0, event.x) <= x <= max(x0, event.x)
                and min(y0, event.y) <= y <= max(y0, event.y)
            }
            self.selected_rows = self.selected_rows | rows if event.state & 4 else rows
        self.changed_selection()

    def nearest(self, x, y):
        if not self.screen_points:
            return None
        point = min(self.screen_points, key=lambda p: (p[1] - x) ** 2 + (p[2] - y) ** 2)
        return point if (point[1] - x) ** 2 + (point[2] - y) ** 2 <= 100 else None

    def hover(self, event):
        if self.drag is not None:
            return
        nearest = self.nearest(event.x, event.y)
        if nearest:
            row = nearest[0]
            item = self.data[self.source]
            value = item.rows[row][item.headers.index(self.channel)]
            status = (
                "已剔除"
                if (self.source, row, self.channel) in self.editor.excluded
                else "保留"
            )
            self.hover_text.set(
                f"原始数据行 {row + 1} · {self.channel_box.get()} = {plain_number(value)} {self.value_unit} · {status}"
            )

    def zoom(self, event):
        if not self.inside(event) or not event.delta:
            return
        x, y = self.to_data(event.x, event.y)
        factor = 0.8 if event.delta > 0 else 1.25
        xmin, xmax, ymin, ymax = self.view
        self.view = (
            x + (xmin - x) * factor,
            x + (xmax - x) * factor,
            y + (ymin - y) * factor,
            y + (ymax - y) * factor,
        )
        self.draw()

    def changed_selection(self):
        self.table_mode.set("所选点")
        self.draw()
        self.refresh_table()
        self.update_summary()

    def clear_selection(self):
        self.selected_rows.clear()
        self.changed_selection()

    def select_rows(self):
        try:
            rows = parse_row_selection(
                self.row_text.get(), len(self.data[self.source].rows)
            )
            start, stop, _ = self.scope
            if any(not start <= row < stop for row in rows):
                raise ValueError("行号不在当前数据段内；请切换到“全部数据”或更正行号。")
            if self.sweep.get() != "全部" and not rows.issubset(
                {p[0] for p in self.points}
            ):
                raise ValueError(
                    "行号包含当前扫描方向以外的数据，请切换扫描方向或选择“全部”。"
                )
            self.selected_rows = rows
            self.changed_selection()
        except ValueError as exc:
            messagebox.showerror("行号选择", str(exc), parent=self.window)

    def refresh_table(self):
        self.table_rebuilding = True
        self.table.delete(*self.table.get_children())
        start, stop, _ = self.scope
        rows = (
            self.selected_rows
            if self.table_mode.get() == "所选点"
            else {
                row
                for source, row, _ in self.editor.excluded
                if source == self.source and start <= row < stop
            }
        )
        item = self.data[self.source]
        tcol = item.headers.index("Temperature (K)") if "Temperature (K)" in item.headers else None
        hcol = None if self.magnetic and "Magnetic Field (Oe)" not in item.headers else field_column(item)
        if self.sweep.get() != "全部":
            rows = rows & {p[0] for p in self.points}
        table_channels = (
            CleaningPlan.channels
            if not self.magnetic and not self.thermal
            else self.channels
        )
        for row in sorted(rows):
            states = [
                channel if self.thermal else "Moment" if self.magnetic else f"Ch{i + 1}"
                for i, channel in enumerate(table_channels)
                if (self.source, row, channel) in self.editor.excluded
            ]
            reasons = [
                self.editor.excluded[(self.source, row, channel)]
                for channel in table_channels
                if (self.source, row, channel) in self.editor.excluded
            ]
            resistance = [
                item.rows[row][item.headers.index(channel)]
                if channel in item.headers
                else ""
                for channel in table_channels
            ]
            if self.magnetic:
                resistance.append("")
            if self.thermal:
                resistance = [item.rows[row][item.headers.index(self.channel)], ""]
            self.table.insert(
                "",
                "end",
                iid=str(row),
                values=(
                    row + 1,
                    plain_number(item.rows[row][tcol]) if tcol is not None else "",
                    plain_number(item.rows[row][hcol]) if hcol is not None else "",
                    *(plain_number(v) for v in resistance),
                    ", ".join(states),
                    "; ".join(dict.fromkeys(reasons)),
                ),
            )
        self.table.selection_set(
            *(str(row) for row in self.selected_rows if row in rows)
        )
        self.window.after_idle(self.finish_table_refresh)

    def finish_table_refresh(self):
        self.table_rebuilding = False

    def table_selection(self, *_):
        if not self.table_rebuilding:
            self.selected_rows = {int(row) for row in self.table.selection()}
            self.draw()
            self.update_summary()

    def mark(self, *, restore=False):
        if not self.selected_rows:
            self.summary.set("请先在图中点击 / 框选，或输入原始数据行号。")
            return
        channels = (
            self.channels if self.target.get() == "两个电阻通道" else (self.channel,)
        )
        changed = self.editor.mark(
            self.source,
            self.selected_rows,
            channels,
            self.reason.get(),
            restore=restore,
        )
        self.update_all()
        if not changed:
            self.summary.set(
                f"没有需要变更的有效{self.value_name}点；空值不会被标记为坏点。"
            )

    def undo(self):
        self.editor.undo()
        self.update_all()

    def redo(self):
        self.editor.redo()
        self.update_all()

    def update_summary(self):
        start, stop, _ = self.scope
        local = sum(
            source == self.source and start <= row < stop and channel == self.channel
            for source, row, channel in self.editor.excluded
        )
        self.summary.set(
            f"当前通道有效点 {len(self.points)}，其中剔除 {local}；已选 {len(self.selected_rows)} 行。"
            f"全部文件共剔除 {len(self.editor.excluded)} 个{self.value_name}值。应用后仅对应通道留空，再进行计算。"
        )
        self.undo_button.configure(
            state="normal" if self.editor.undo_stack else "disabled"
        )
        self.redo_button.configure(
            state="normal" if self.editor.redo_stack else "disabled"
        )

    def update_all(self):
        self.draw()
        self.refresh_table()
        self.update_summary()

    def save_marked(self):
        from .exporting import save_export
        from .marked_dat import save_marked_dat

        item = self.data[self.source]
        path = save_export(
            self.window,
            lambda destination: save_marked_dat(
                self.data, self.editor.plan(), self.source, destination
            ),
            title=f"坏点标记另存为：{item.path.name}（当前文件全部温度）",
            initialfile=item.path.stem + "_marked.dat",
            suffix=".dat",
            filetypes=[("带坏点标记的 DAT", "*.dat")],
        )
        if path:
            self.summary.set(f"已另存当前文件全部温度的坏点标记：{path}")

    def save_record(self):
        if self.thermal and not self.save_thermal_scope():
            return
        from .exporting import save_export

        document = json.dumps(
            self.current_plan().to_document(self.data), ensure_ascii=False, indent=2
        )
        path = save_export(
            self.window,
            lambda destination: destination.write_text(document, encoding="utf-8"),
            title="导出人工剔除记录",
            initialfile=self.data[self.source].path.stem + "_exclusions.json",
            suffix=".json",
            filetypes=[("剔除记录", "*.json")],
        )
        if path:
            self.summary.set(f"剔除记录已保存：{path}")

    def load_record(self):
        path = filedialog.askopenfilename(
            parent=self.window,
            title="载入人工剔除记录",
            filetypes=[("剔除记录", "*.json")],
        )
        if path:
            try:
                plan = self.plan_type.from_document(
                    json.loads(Path(path).read_text(encoding="utf-8")), self.data
                )
                self.editor.replace(plan.excluded)
                if self.thermal:
                    self.thermal_ranges = dict(plan.field_ranges)
                    self.thermal_disabled = set(plan.disabled_temperatures)
                    self.change_file()
                self.update_all()
            except Exception as exc:
                messagebox.showerror("载入失败", str(exc), parent=self.window)

    def save_thermal_scope(self):
        try:
            a, b = self.range_start.get().strip(), self.range_end.get().strip()
            temperature = self.data[self.source].temperature
            if not a and not b:
                self.thermal_ranges.pop(temperature, None)
            else:
                a, b = float(a), float(b)
                if not math.isfinite(a) or not math.isfinite(b) or a >= b:
                    raise ValueError("请输入有限的 aT、bT，且 a < b。")
                self.thermal_ranges[temperature] = (a, b)
            if self.temperature_disabled.get():
                self.thermal_disabled.add(temperature)
            else:
                self.thermal_disabled.discard(temperature)
            self.refresh_points()
            return True
        except ValueError as exc:
            messagebox.showerror("处理范围", str(exc), parent=self.window)
            return False

    def current_plan(self):
        plan = self.editor.plan()
        if self.thermal:
            plan.field_ranges = dict(self.thermal_ranges)
            plan.disabled_temperatures = set(self.thermal_disabled)
        return plan

    def apply(self):
        if self.thermal and not self.save_thermal_scope():
            return
        self.result = self.current_plan()
        self.window.destroy()

    def cancel(self):
        self.window.destroy()
