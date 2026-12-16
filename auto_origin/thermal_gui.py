"""Thermal geometry, per-temperature smoothing/interpolation and curve previews."""

import math
import tkinter as tk
from dataclasses import replace
from tkinter import ttk

from . import dialogs as messagebox
from .appearance import scrollable_body, size_dialog, style_card
from .field_coverage import EXTRAPOLATION_LIMIT_OE
from .thermal import ThermalSettings
from .thermal_origin import ThermalJob, temperature_label


class ThermalPanel:
    def __init__(self, parent, app):
        self.app = app
        self.per_temperature = {}
        self.frame = ttk.LabelFrame(
            parent, text="01   热学处理配置", style="Card.TLabelframe", padding=20
        )
        selector = ttk.Frame(self.frame)
        selector.grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(0, 8))
        ttk.Label(selector, text="处理项目").pack(side="left")
        self.quantities = {}
        for kind, label, default in (
            ("S", "塞贝克 S", True),
            ("N", "能斯特 N", True),
            ("N1", "双线能斯特 N1", False),
            ("K", "热导率 K", True),
            ("K1", "偶对称热导率 K1", False),
        ):
            enabled = tk.BooleanVar(value=default)
            ttk.Checkbutton(
                selector, text=label, variable=enabled, command=self.show_parameters
            ).pack(side="left", padx=8)
            self.quantities[kind] = enabled
        self.values = {}
        self.parameter_widgets = {}
        for i, (key, label, default) in enumerate(
            (
                ("length_mm", "温差测点间距 L (mm)", "1.18"),
                ("width_mm", "样品宽度 W (mm)", "2.38"),
                ("thickness_mm", "厚度 t (mm)", "0.20"),
            )
        ):
            caption = ttk.Label(self.frame, text=label)
            caption.grid(row=1, column=i, sticky="w", padx=8)
            variable = tk.StringVar(value=default)
            self.values[key] = variable
            entry = ttk.Entry(self.frame, textvariable=variable, width=24)
            entry.grid(row=2, column=i, sticky="w", padx=8, pady=5)
            self.parameter_widgets[key] = (caption, entry)
        self.tscan = tk.StringVar(value="0, 0.1, 0.3, 0.5, 0.7, 1, 2, 3, 4")
        ttk.Label(self.frame, text="TScan 取点磁场 (T)，逗号分隔").grid(
            row=3, column=0, columnspan=3, sticky="w", padx=8, pady=(8, 0)
        )
        ttk.Entry(self.frame, textvariable=self.tscan, width=65).grid(
            row=4, column=0, columnspan=3, sticky="w", padx=8, pady=5
        )
        ttk.Button(
            self.frame, text="坏点 / 场区范围 / 停用温度", command=self.clean
        ).grid(row=5, column=0, sticky="w", padx=8, pady=8)
        ttk.Button(
            self.frame, text="各温度平滑、插值 / 预计算曲线", command=self.configure
        ).grid(row=5, column=1, columnspan=2, sticky="w", padx=8)
        self.info = tk.StringVar(value="未剔除坏点")
        ttk.Label(self.frame, textvariable=self.info, wraplength=850).grid(
            row=6, column=0, columnspan=3, sticky="w", padx=8
        )
        ttk.Label(
            self.frame,
            text="背景：每次扫场 raw data 的 Current 首个非零行 dT / dV / dN。\nK 取同场升降扫温差平均，K1 再取正负场温差平均。两者均使用上扫 Power。False 仅标记 Origin book，原文件保留。\n尺寸为模板默认值，请按样品修改；单线 N 为 μV/K，双线 N1 上、下扫分别计算 dN/dT 后取反对称分量并乘 L/横向间距，单位 μV/K。",
            wraplength=850,
        ).grid(row=7, column=0, columnspan=3, sticky="w", padx=8, pady=8)
        self.spacing = tk.StringVar()
        self.s_factor = tk.StringVar(value="-1")
        for i, (label, var) in enumerate(
            (
                ("横向触点间距 (mm，留空采用样品宽度)", self.spacing),
                ("S 有符号系数（乘以 ΔV/ΔT）", self.s_factor),
            )
        ):
            caption = ttk.Label(self.frame, text=label)
            caption.grid(row=8, column=i, sticky="w", padx=8)
            entry = ttk.Entry(self.frame, textvariable=var, width=24)
            entry.grid(row=9, column=i, sticky="w", padx=8)
            self.parameter_widgets["spacing" if var is self.spacing else "s_factor"] = (
                caption,
                entry,
            )
        self.spacing.trace_add("write", self.show_parameters)
        self.show_parameters()
        style_card(self.frame)

    def needs_nernst(self):
        return self.quantities["N"].get() or self.quantities["N1"].get()

    def needs_kappa(self):
        return self.quantities["K"].get() or self.quantities["K1"].get()

    def required_dimensions(self):
        if self.needs_kappa():
            return set(self.values)
        if self.needs_nernst():
            return (
                {"length_mm"}
                if self.spacing.get().strip()
                else {"length_mm", "width_mm"}
            )
        return set()

    def show_parameters(self, *_):
        visible = self.required_dimensions()
        if self.quantities["S"].get():
            visible.add("s_factor")
        if self.needs_nernst():
            visible.add("spacing")
        for name, widgets in self.parameter_widgets.items():
            for widget in widgets:
                widget.grid() if name in visible else widget.grid_remove()

    def reset(self):
        self.per_temperature = {}
        self.info.set(
            "未剔除坏点；默认 dT span=0.1，dV / dN 关闭（0），自动实测对称范围 / 50 Oe 间隔"
        )

    def job(self):
        fields = tuple(
            dict.fromkeys(
                float(v.strip())
                for v in self.tscan.get().replace("，", ",").split(",")
                if v.strip()
            )
        )
        quantities = tuple(
            "κ" if k == "K" else k for k, v in self.quantities.items() if v.get()
        )
        if not quantities:
            raise ValueError("请至少选择一项热学处理项目（S、N、N1、K、K1）。")
        spacing = self.spacing.get().strip() if self.needs_nernst() else ""
        required = self.required_dimensions()
        settings = ThermalSettings(
            quantities=quantities,
            **{k: float(self.values[k].get()) for k in required},
            tscan_fields=fields,
            seebeck_factor=float(self.s_factor.get())
            if "S" in quantities
            else ThermalSettings.seebeck_factor,
            transverse_spacing_mm=float(spacing) if spacing else None,
            span_dt=0.1,
            span_dv=0,
            span_dn=0,
        )
        settings.validate()
        configs = {
            t: replace(
                s,
                quantities=quantities,
                length_mm=settings.length_mm,
                width_mm=settings.width_mm,
                transverse_spacing_mm=settings.transverse_spacing_mm,
                seebeck_factor=settings.seebeck_factor,
                thickness_mm=settings.thickness_mm,
                tscan_fields=fields,
            )
            for t, s in self.per_temperature.items()
        }
        return ThermalJob(settings, self.app.cleaning, configs)

    def clean(self):
        if self.app.task is not None:
            return
        try:
            from .cleaning_gui import CleaningDialog

            dialog = CleaningDialog(
                self.app.root, self.app.data, previous=self.app.cleaning, thermal=True
            )
            self.app.root.wait_window(dialog.window)
            if dialog.result is not None:
                self.app.cleaning = dialog.result
                self.info.set(
                    f"剔除 {len(dialog.result.excluded)} 个值；{len(dialog.result.field_ranges)} 个温度设定场区；停用 {len(dialog.result.disabled_temperatures)} 个温度"
                )
        except Exception as exc:
            messagebox.showerror("热学坏点处理", str(exc), parent=self.app.root)

    def configure(self):
        if self.app.task is not None:
            return
        try:
            if not self.app.data:
                raise ValueError("请先选择热学文件。")
            dialog = ThermalPreviewDialog(self.app.root, self.app.data, self.job())
            self.app.root.wait_window(dialog.window)
            if dialog.result is not None:
                self.per_temperature = dialog.result
                self.info.set(f"已保存 {len(dialog.result)} 个温度的平滑 / 插值参数")
        except Exception as exc:
            messagebox.showerror("热学预计算", str(exc), parent=self.app.root)


class ThermalPreviewDialog:
    def __init__(self, parent, data, job):
        self.data = data
        self.job = job
        self.result = None
        self.process = None
        self.preview_data = None
        self.plot_limits = None
        self.cache = {}
        labels = {d.temperature: temperature_label(d) for d in data}
        self.temperatures = sorted(labels)
        self.current = 0
        self.configs = {
            t: job.per_temperature.get(t, job.settings) for t in self.temperatures
        }
        self.window = tk.Toplevel(parent)
        self.window.title("热学 · 各温度平滑插值与预计算")
        size_dialog(self.window, 1200, 900, 980, 680)
        self.window.transient(parent)
        self.window.grab_set()
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        frame = scrollable_body(self.window)
        nav = ttk.Frame(frame)
        nav.pack(fill="x")
        self.temperature = ttk.Combobox(
            nav,
            state="readonly",
            values=[f"{labels[t]} K" for t in self.temperatures],
            width=15,
        )
        self.temperature.current(0)
        self.temperature.pack(side="left")
        self.temperature.bind("<<ComboboxSelected>>", self.select)
        ttk.Button(nav, text="上一温度", command=lambda: self.step(-1)).pack(
            side="left", padx=5
        )
        ttk.Button(nav, text="下一温度", command=lambda: self.step(1)).pack(
            side="left", padx=5
        )
        params = ttk.LabelFrame(
            frame, text="当前温度参数（起止场留空：自动实测对称范围）", padding=8
        )
        params.pack(fill="x", pady=10)
        span_fields = [("span_dt", "dT Loess span (0=关闭，0–1)")]
        if "S" in job.settings.quantities:
            span_fields.append(("span_dv", "dV Loess span (0=关闭，0–1)"))
        if "N" in job.settings.quantities or "N1" in job.settings.quantities:
            span_fields.append(("span_dn", "dN Loess span (0=关闭，0–1)"))
        grid_fields = (
            ("start_t", "插值起点 (T)"),
            ("end_t", "插值终点 (T)"),
            ("points", "插值点数"),
            ("step_oe", "自动网格间隔 (Oe)"),
        )
        self.variables = {}
        for row_group, field_group in enumerate((span_fields, grid_fields)):
            for col, (key, label) in enumerate(field_group):
                var = tk.StringVar()
                self.variables[key] = var
                ttk.Label(params, text=label).grid(
                    row=row_group * 2, column=col, sticky="w", padx=8
                )
                ttk.Entry(params, textvariable=var, width=20).grid(
                    row=row_group * 2 + 1, column=col, sticky="w", padx=8, pady=5
                )
        next_row = 4
        column_span = max(len(span_fields), len(grid_fields))
        self.extrapolate = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            params,
            text=f"允许选定处理场区内的线性外推（每侧小于 {EXTRAPOLATION_LIMIT_OE} Oe）",
            variable=self.extrapolate,
        ).grid(row=next_row, column=0, columnspan=column_span, sticky="w", padx=8)
        ttk.Button(
            params, text="当前平滑 / 插值参数应用全部温度", command=self.apply_all
        ).grid(
            row=next_row + 1,
            column=0,
            columnspan=column_span,
            sticky="w",
            padx=8,
            pady=6,
        )
        actions = ttk.Frame(frame)
        actions.pack(fill="x")
        self.preview_button = ttk.Button(
            actions, text="预计算 / 更新当前温度", command=self.preview
        )
        self.preview_button.pack(side="left")
        self.save_button = ttk.Button(actions, text="保存参数并返回", command=self.save)
        self.save_button.pack(side="right")
        kinds = tuple("K" if k == "κ" else k for k in job.settings.quantities)
        self.kind = tk.StringVar(value=kinds[0])
        self.view = tk.StringVar(value="最终结果")
        kind_box = ttk.Combobox(
            actions,
            textvariable=self.kind,
            values=kinds,
            state="readonly",
            width=20,
        )
        kind_box.pack(side="left", padx=5)
        self.view_box = ttk.Combobox(
            actions, textvariable=self.view, state="readonly", width=20
        )
        self.view_box.pack(side="left", padx=5)
        self.update_views()
        kind_box.bind("<<ComboboxSelected>>", lambda *_: self.update_views())
        self.view_box.bind("<<ComboboxSelected>>", lambda *_: self.reset_plot())
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", pady=6)
        self.navigation_mode = tk.StringVar(value="框选放大")
        for name in ("框选放大", "拖动平移"):
            ttk.Radiobutton(
                toolbar, text=name, value=name, variable=self.navigation_mode
            ).pack(side="left")
        ttk.Button(toolbar, text="显示全图", command=self.reset_plot).pack(
            side="left", padx=8
        )
        ttk.Label(toolbar, text="滚轮缩放 · 双击恢复").pack(side="left")
        self.canvas = tk.Canvas(frame, height=360, background="white")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda *_: self.draw())
        from .preview_navigation import PreviewNavigation

        self.navigation = PreviewNavigation(self)
        self.status = tk.StringVar(
            value="预计算与最终导出使用同一算法；参数修改后需更新预览。"
        )
        ttk.Label(frame, textvariable=self.status, wraplength=1000).pack(
            fill="x", pady=8
        )
        self.load_current()

    def update_views(self):
        views = [
            "原始 / 平滑 dT",
            "原始 / 平滑 电压",
            "插值 dT",
            "插值 电压",
            "最终结果",
        ]
        if self.kind.get() in ("K", "K1"):
            views = ["插值 dT", "最终结果"]
        self.view_box.configure(values=views)
        if self.view.get() not in views:
            self.view.set("最终结果")
        if hasattr(self, "canvas"):
            self.reset_plot()

    def load_current(self):
        config = self.configs[self.temperatures[self.current]]
        for key, var in self.variables.items():
            var.set("" if getattr(config, key) is None else str(getattr(config, key)))
        self.extrapolate.set(config.extrapolate)
        self.preview_data = None
        self.reset_plot()

    def remember(self):
        values = {}
        for key, var in self.variables.items():
            text = var.get().strip()
            if key in ("start_t", "end_t") and not text:
                values[key] = None
            elif key == "points":
                values[key] = int(text)
            else:
                value = float(text)
                if key in ("span_dt", "span_dv", "span_dn") and (
                    not math.isfinite(value) or not 0 <= value <= 1
                ):
                    raise ValueError("Loess span 必须在 0–1 之间；0 表示关闭。")
                values[key] = value
        config = replace(
            self.configs[self.temperatures[self.current]],
            **values,
            extrapolate=self.extrapolate.get(),
        )
        config.validate()
        self.configs[self.temperatures[self.current]] = config
        return config

    def select(self, *_):
        if self.process:
            self.temperature.current(self.current)
            return
        try:
            self.remember()
        except ValueError as exc:
            self.temperature.current(self.current)
            messagebox.showerror("参数", str(exc), parent=self.window)
            return
        self.current = self.temperature.current()
        self.load_current()

    def step(self, direction):
        index = self.current + direction
        if 0 <= index < len(self.temperatures):
            self.temperature.current(index)
            self.select()

    def apply_all(self):
        try:
            config = self.remember()
            self.configs = {t: config for t in self.temperatures}
            self.status.set("当前参数已应用全部温度，保存后生效。")
        except ValueError as exc:
            messagebox.showerror("参数", str(exc), parent=self.window)

    def preview(self):
        if self.process:
            return
        try:
            config = self.remember()
            temperature = self.temperatures[self.current]
            self.pending = (temperature, config)
            if self.pending in self.cache:
                self.show_preview(self.cache[self.pending])
                return
            from .thermal_preview import start_thermal_preview

            job = ThermalJob(self.job.settings, self.job.cleaning, dict(self.configs))
            self.process, self.events = start_thermal_preview(
                self.data, job, temperature
            )
        except Exception as exc:
            messagebox.showerror("热学预计算", str(exc), parent=self.window)
            return
        self.preview_result = None
        self.preview_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        self.status.set("独立后台 Origin 正在计算，请稍候…")
        self.window.after(100, self.poll)

    def poll(self):
        try:
            while self.events.poll():
                self.preview_result = self.events.recv()
        except (EOFError, BrokenPipeError):
            pass
        if self.process.is_alive():
            self.window.after(100, self.poll)
            return
        try:
            while self.events.poll():
                self.preview_result = self.events.recv()
        except (EOFError, BrokenPipeError):
            pass
        self.process.join(timeout=0)
        code = self.process.exitcode
        self.process.close()
        self.process = None
        self.events.close()
        self.preview_button.configure(state="normal")
        self.save_button.configure(state="normal")
        if self.preview_result and self.preview_result[0] == "done" and code == 0:
            self.cache[self.pending] = self.preview_result[1]
            try:
                same = self.remember() == self.pending[1]
            except ValueError:
                same = False
            if not same:
                self.status.set("计算期间参数已修改，请重新预计算。")
                return
            self.show_preview(self.preview_result[1])
        else:
            self.status.set("预计算失败")
            messagebox.showerror(
                "热学预计算",
                str(self.preview_result[1])
                if self.preview_result
                else f"后台退出 {code}",
                parent=self.window,
            )

    def show_preview(self, curve):
        self.preview_data = curve
        grid = curve.field_t
        self.status.set(
            " · ".join(
                f"{kind} {support.comment(support.count_outside(grid), len(grid))}"
                for kind, support in curve.field_support.items()
            )
        )
        self.reset_plot()

    def reset_plot(self):
        self.plot_limits = None
        self.draw()

    def draw(self):
        from .cleaning_gui import plain_number
        from .preview_navigation import curve_limits, draw_curve, finite_runs

        c = self.canvas
        c.delete("all")
        width, height = c.winfo_width(), c.winfo_height()
        if self.preview_data is None:
            c.create_text(width / 2, height / 2, text="选择温度与参数，然后点击预计算")
            return
        result = self.preview_data
        kind = self.kind.get()
        view = self.view.get()
        curves = []
        if kind == "N1" and view == "最终结果":
            for ys, label, color in (
                (result.nernst_up, "N1 上扫", "#2563eb"),
                (result.nernst_down, "N1 下扫", "#dc563c"),
            ):
                runs = finite_runs(zip(result.field_t, ys))
                if runs:
                    curves.append((runs, label, color))
        else:
            cols = result.stages["κ" if kind == "K" else kind]
            if kind in ("K", "κ", "K1"):
                if view == "最终结果":
                    specs = [(0, 9, kind, "#2563eb")]
                elif kind == "K1":
                    specs = [
                        (0, 3, "平均 dT(B)", "#2563eb"),
                        (0, 5, "平均 dT(-B)", "#dc563c"),
                        (0, 6, "偶对称 dT", "#15803d"),
                    ]
                else:
                    specs = [
                        (0, 3, "上扫 dT", "#2563eb"),
                        (0, 5, "下扫 dT", "#dc563c"),
                        (0, 6, "平均 dT", "#15803d"),
                    ]
            elif view == "最终结果":
                specs = [(25, 29 if kind == "S" else 30, kind, "#2563eb")]
            elif view == "插值 dT":
                specs = [(14, 15, "dT 上扫", "#2563eb"), (18, 19, "dT 下扫", "#dc563c")]
            elif view == "插值 电压":
                specs = [
                    (16, 17, "电压 上扫", "#2563eb"),
                    (20, 21, "电压 下扫", "#dc563c"),
                ]
            elif view == "原始 / 平滑 dT":
                specs = [
                    (0, 1, "原始上扫", "#adc3df"),
                    (3, 4, "原始下扫", "#e9c0b5"),
                    (6, 7, "插值输入（上扫）", "#2563eb"),
                    (10, 11, "插值输入（下扫）", "#dc563c"),
                ]
            else:
                specs = [
                    (0, 2, "原始上扫", "#adc3df"),
                    (3, 5, "原始下扫", "#e9c0b5"),
                    (8, 9, "插值输入（上扫）", "#2563eb"),
                    (12, 13, "插值输入（下扫）", "#dc563c"),
                ]
            for xi, yi, label, color in specs:
                runs = finite_runs((x / 10000, y) for x, y in zip(cols[xi], cols[yi]))
                if runs:
                    curves.append((runs, label, color))
        if not curves:
            return
        if self.plot_limits is None:
            xmin, xmax, ymin, ymax = curve_limits(curves)
            dx = max((xmax - xmin) * 0.02, 1e-6)
            dy = max((ymax - ymin) * 0.08, abs(ymax) * 1e-5, 1e-9)
            self.plot_limits = (xmin - dx, xmax + dx, ymin - dy, ymax + dy)
        xmin, xmax, ymin, ymax = self.plot_limits
        left, top, right, bottom = self.navigation.bounds()
        if right <= left or bottom <= top:
            return

        def xy(x, y):
            return left + (x - xmin) / (xmax - xmin) * (right - left), bottom - (
                y - ymin
            ) / (ymax - ymin) * (bottom - top)

        for i in range(5):
            x = xmin + (xmax - xmin) * i / 4
            y = ymin + (ymax - ymin) * i / 4
            px, py = xy(x, y)
            c.create_line(left, py, right, py, fill="#edf0f4")
            c.create_text(left - 8, py, text=plain_number(y, 6), anchor="e")
            c.create_text(px, bottom + 16, text=plain_number(x, 6))
        c.create_rectangle(left, top, right, bottom, outline="#8290a2")
        c.create_text((left + right) / 2, height - 12, text="B (T)")
        c.create_text(left, 15, text=f"{kind} · {view}", anchor="w")
        for j, (runs, label, color) in enumerate(curves):
            draw_curve(c, runs, self.plot_limits, xy, color)
            c.create_text(
                right - 5, top + 15 + j * 18, text=label, anchor="e", fill=color
            )

    def save(self):
        if self.process:
            return
        try:
            self.remember()
        except ValueError as exc:
            messagebox.showerror("参数", str(exc), parent=self.window)
            return
        self.result = dict(self.configs)
        self.window.destroy()

    def close(self):
        if self.process:
            messagebox.showinfo(
                "预计算运行中", "请等待预计算结束后关闭。", parent=self.window
            )
            return
        self.window.destroy()
