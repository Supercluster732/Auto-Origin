"""Per-temperature Hall/MR controls and responsive native-Origin previews."""

import math
import tkinter as tk
from tkinter import ttk

from . import dialogs as messagebox
from .appearance import scrollable_body, size_dialog
from .field_coverage import EXTRAPOLATION_LIMIT_OE, reaches_extrapolation_limit
from .hall import HallSettings, prepare_hall
from .hall_origin import HallJob, start_preview
from .mr import MRSettings, prepare_mr
from .mr_origin import MRJob


class HallDialog:
    def __init__(
        self,
        parent,
        plan,
        previous=None,
        *,
        kind="Hall",
        geometry=None,
        ahe_enabled=None,
    ):
        self.kind = kind
        self.is_mr = kind == "MR"
        self.plan = plan
        self.items = (
            prepare_mr(plan, allow_invalid_single=True)
            if self.is_mr
            else prepare_hall(plan, allow_invalid_single=True)
        )
        if not self.items:
            raise ValueError("未识别到可处理的恒温扫场段。")
        include_single_initial = previous.include_single if previous else True
        self.result = None
        self.process = None
        self.current = next(
            (
                idx
                for idx, item in enumerate(self.items)
                if item.error is None and (include_single_initial or not item.single)
            ),
            0,
        )
        self.preview_data = None
        self.preview_cache = {}
        self._switching = False
        self.preview_result = None
        self.window = tk.Toplevel(parent)
        self.window.title(f"{kind} · 各温度预览与处理参数")
        scale = size_dialog(self.window, 1180, 900, 980, 680)
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.grab_set()
        self.spans = {i.key: "0.1" for i in self.items}
        self.loess_map = {i.key: True for i in self.items}
        self.slopes = {i.key: "" for i in self.items}
        initial = MRSettings() if self.is_mr else HallSettings()
        if previous:
            initial = next(iter(previous.settings.values()), initial)
            for key, s in previous.settings.items():
                if s.span is None:
                    self.loess_map[key] = False
                    self.spans[key] = "0.1"
                else:
                    self.loess_map[key] = True
                    self.spans[key] = str(s.span)
                if not self.is_mr:
                    self.slopes[key] = "" if s.slope is None else str(s.slope)
        if self.is_mr:
            self.ahe_enabled = False
        elif ahe_enabled is None:
            if previous and previous.settings:
                self.ahe_enabled = any(
                    getattr(s, "slope_mode", "manual") != "off"
                    for s in previous.settings.values()
                )
            else:
                self.ahe_enabled = getattr(initial, "slope_mode", "manual") != "off"
        else:
            self.ahe_enabled = bool(ahe_enabled)
        if geometry is not None:
            from dataclasses import replace

            mode, t, w, length = geometry
            changes = dict(
                geometry_mode=mode, thickness_mm=float(t or 0), width_mm=float(w or 0)
            )
            if self.is_mr:
                changes["length_mm"] = float(length or 0)
            initial = replace(initial, **changes)
        first_key = self.items[self.current].key
        self.loess_enabled = tk.BooleanVar(value=self.loess_map.get(first_key, True))
        self.span = tk.StringVar(value=self.spans[first_key])
        self.slope = tk.StringVar(value=self.slopes[first_key])
        self.points = tk.StringVar(value=str(initial.points))
        self.start = tk.StringVar(value=str(initial.start_oe))
        self.end = tk.StringVar(value=str(initial.end_oe))
        self.thickness = tk.StringVar(
            value=str(initial.thickness_mm) if initial.thickness_mm else ""
        )
        self.slope_mode = tk.StringVar(
            value="高场拟合"
            if getattr(initial, "slope_mode", "manual") == "fit"
            else "手动填写"
        )
        self._fit_defaults = (
            getattr(initial, "fit_min_t", 7.0),
            getattr(initial, "fit_max_t", 9.0),
        )
        self.fit_min = tk.StringVar(value=str(self._fit_defaults[0]))
        self.fit_max = tk.StringVar(value=str(self._fit_defaults[1]))
        self.width = tk.StringVar(
            value=str(initial.width_mm) if initial.width_mm else ""
        )
        self.length = tk.StringVar(
            value=str(initial.length_mm) if self.is_mr and initial.length_mm else ""
        )
        self.include_single = tk.BooleanVar(value=include_single_initial)
        frame = scrollable_body(self.window)
        left = ttk.Frame(frame, width=220)
        left.pack(side="left", fill="y", padx=(0, 12))
        ttk.Label(
            left, text="温度 / 扫描段", font=("Microsoft YaHei UI", 12, "bold")
        ).pack(anchor="w")
        self.listbox = tk.Listbox(left, width=29, exportselection=False)
        self.listbox.pack(fill="both", expand=True, pady=8)
        for item in self.items:
            self.listbox.insert(
                "end",
                f"{item.temperature:g} K · {'单向' if item.single else '双向'} · {item.key}",
            )
        self.listbox.selection_set(self.current)
        self.listbox.see(self.current)
        self.listbox.bind("<<ListboxSelect>>", self.select)
        ttk.Checkbutton(
            left,
            text="单向数据做单支对称化" if self.is_mr else "单向数据做单支反对称",
            variable=self.include_single,
        ).pack(anchor="w")
        ttk.Label(
            left,
            text=f"不勾选时单向扫描只保留切割数据。\n同温度多段依次写入 {kind}、{kind}_2…",
            wraplength=220,
        ).pack(anchor="w", pady=8)
        right = ttk.Frame(frame)
        right.pack(side="left", fill="both", expand=True)
        self.info = tk.StringVar()
        self.update_field_info()
        ttk.Label(right, textvariable=self.info, wraplength=850).pack(anchor="w")
        params = ttk.LabelFrame(
            right,
            text=(
                "当前温度平滑与普通 Hall 项"
                if (not self.is_mr and self.ahe_enabled)
                else "当前温度平滑"
            ),
            padding=8,
        )
        params.pack(fill="x", pady=8)
        self.loess_check = ttk.Checkbutton(
            params, text="启用 Loess 平滑", variable=self.loess_enabled
        )
        self.loess_check.grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.span_frame = ttk.Frame(params)
        self.span_frame.grid(row=0, column=1, columnspan=2, sticky="w")
        self.span_label, self.span_entry = self.entry(
            self.span_frame, "Loess span", self.span, 0, 0
        )
        self.loess_off_label = ttk.Label(
            params,
            text="当前温度已关闭 Loess，将直接插值原始扫场",
            foreground="#64748b",
        )
        self.loess_off_label.grid(
            row=0, column=1, columnspan=2, sticky="w", padx=6, pady=4
        )
        self.apply_span_button = ttk.Button(
            params, text="当前平滑设置应用全部温度", command=self.apply_span
        )
        self.apply_span_button.grid(row=0, column=3, columnspan=2, sticky="w", padx=8)
        self.slope_mode_box = None
        self.manual_slope_frame = None
        self.fit_range_frame = None
        self.slope_label = None
        self.slope_entry = None
        self.fit_min_label = None
        self.fit_min_entry = None
        self.fit_max_label = None
        self.fit_max_entry = None
        if not self.is_mr and self.ahe_enabled:
            ttk.Label(params, text="普通 Hall 扣除").grid(
                row=1, column=0, sticky="w", padx=4, pady=4
            )
            self.slope_mode_box = ttk.Combobox(
                params,
                textvariable=self.slope_mode,
                values=["手动填写", "高场拟合"],
                state="readonly",
                width=12,
            )
            self.slope_mode_box.grid(row=1, column=1, sticky="w", padx=4, pady=4)
            self.manual_slope_frame = ttk.Frame(params)
            self.manual_slope_frame.grid(row=1, column=2, columnspan=3, sticky="w")
            self.slope_label, self.slope_entry = self.entry(
                self.manual_slope_frame, "当前斜率 (µΩ cm/T)", self.slope, 0, 0
            )
            self.fit_range_frame = ttk.Frame(params)
            self.fit_range_frame.grid(row=2, column=0, columnspan=5, sticky="w")
            self.fit_min_label, self.fit_min_entry = self.entry(
                self.fit_range_frame, "分段拟合 |B| 下限 (T)", self.fit_min, 0, 0
            )
            self.fit_max_label, self.fit_max_entry = self.entry(
                self.fit_range_frame, "上限 (T)", self.fit_max, 0, 2
            )
        global_frame = ttk.LabelFrame(
            right,
            text=f"所有温度共用的插值网格（每侧外推须小于 {EXTRAPOLATION_LIMIT_OE} Oe）",
            padding=8,
        )
        global_frame.pack(fill="x")
        self.entry(global_frame, "点数", self.points, 0, 0)
        self.entry(global_frame, "起点 (Oe)", self.start, 0, 2)
        self.entry(global_frame, "终点 (Oe)", self.end, 0, 4)
        from .geometry_gui import geometry_ready

        self.geometry_mode = initial.geometry_mode
        self.geometry_confirmed = (
            geometry_ready(geometry, mr=self.is_mr, hall=not self.is_mr)
            if geometry is not None
            else previous is not None
        )
        self.geometry_summary = tk.StringVar()
        ttk.Label(
            global_frame, textvariable=self.geometry_summary, wraplength=760
        ).grid(row=2, column=0, columnspan=6, sticky="w")
        self.update_geometry_summary()
        actions = ttk.Frame(right)
        actions.pack(fill="x", pady=8)
        self.preview_button = ttk.Button(
            actions, text="更新当前温度预览", command=self.preview
        )
        self.preview_button.pack(side="left")
        self.save_button = ttk.Button(
            actions, text=f"保存 {kind} 设置", command=self.save
        )
        self.save_button.pack(side="right")
        self.view = tk.StringVar(value="原始 / Loess")
        view_values = (
            ["原始 / Loess", "插值 / 外推", "MR 电阻率", "MR (%)"]
            if self.is_mr
            else ["原始 / Loess", "插值 / 外推", "Hall 电阻率", "异常 Hall"]
            if self.ahe_enabled
            else ["原始 / Loess", "插值 / 外推", "Hall 电阻率"]
        )
        self.viewbox = ttk.Combobox(
            actions,
            textvariable=self.view,
            values=view_values,
            state="readonly",
            width=16,
        )
        self.viewbox.pack(side="left", padx=10)
        self.viewbox.bind("<<ComboboxSelected>>", lambda *_: self.reset_plot())
        navigation = ttk.Frame(right)
        navigation.pack(fill="x", pady=(0, 5))
        self.navigation_mode = tk.StringVar(value="框选放大")
        for name in ("框选放大", "拖动平移"):
            ttk.Radiobutton(
                navigation, text=name, value=name, variable=self.navigation_mode
            ).pack(side="left", padx=4)
        ttk.Button(navigation, text="显示全图", command=self.reset_plot).pack(
            side="left", padx=8
        )
        ttk.Label(navigation, text="滚轮缩放 · 双击恢复全图").pack(side="left")
        branchbar = ttk.Frame(right)
        branchbar.pack(fill="x", pady=5)
        ttk.Label(branchbar, text="显示扫描方向").pack(side="left")
        self.sweep = tk.StringVar(value="全部")
        ttk.Combobox(
            branchbar,
            textvariable=self.sweep,
            values=["全部", "下降扫场", "上升扫场"],
            state="readonly",
            width=16,
        ).pack(side="left", padx=8)
        self.sweep.trace_add("write", lambda *_: self.reset_plot())
        ttk.Label(branchbar, text="下降：高场→低场；上升：低场→高场").pack(side="left")
        self.plot_limits = None
        self.plot_drag = None
        self.canvas = tk.Canvas(
            right,
            background="white",
            highlightthickness=1,
            highlightbackground="#d8dce0",
        )
        self.canvas.configure(height=round(300 * scale))
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda *_: self.draw())
        from .preview_navigation import PreviewNavigation

        self.navigator = PreviewNavigation(self)
        self.status = tk.StringVar(
            value=(
                "可先不填写尺寸预览平滑和 MR%；可按温度关闭 Loess；尺寸在电学主页面统一设置。"
                if self.is_mr
                else "可先不填写尺寸预览平滑；AHE 已开启，请选择高场拟合或手动填写普通 Hall 斜率。"
                if self.ahe_enabled
                else "AHE 未开启：仅计算总 Hall 电阻率 ρxy，不扣除普通 Hall 斜率；可按温度关闭 Loess。"
            )
        )
        ttk.Label(right, textvariable=self.status, wraplength=850).pack(
            fill="x", pady=8
        )
        self.include_single.trace_add("write", self.on_include_single_toggle)
        self.loess_enabled.trace_add("write", self.on_loess_toggle)
        self.slope_mode.trace_add("write", self.on_slope_mode_change)
        for variable in (
            self.span,
            self.slope,
            self.points,
            self.start,
            self.end,
            self.thickness,
            self.fit_min,
            self.fit_max,
            self.width,
            self.length,
        ):
            variable.trace_add("write", self.invalidate)
        self.update_parameter_visibility()

    def update_geometry_summary(self):
        mode = "面内 B∥y" if self.geometry_mode == "in_plane" else "面外 B∥z"
        formula = (
            "ρxx = Rxx·w·t/Lxx"
            if self.is_mr
            else "ρH = RH·w（跨上下表面测压）"
            if self.geometry_mode == "in_plane"
            else "ρH = RH·t（跨宽度测压）"
        )
        self.geometry_summary.set(
            f"{mode}；{formula}；mm → μΩ·cm 乘 10⁵。\n"
            f"t={self.thickness.get() or '未填'} mm；w={self.width.get() or '未填'} mm"
            + (f"；Lxx={self.length.get() or '未填'} mm" if self.is_mr else "")
            + (
                "；已核对构型"
                if self.geometry_confirmed
                else "；请在电学主页面设置尺寸与构型"
            )
        )

    @staticmethod
    def entry(frame, label, variable, row, col):
        text = ttk.Label(frame, text=label)
        text.grid(row=row, column=col, sticky="w", padx=4, pady=4)
        field = ttk.Entry(frame, textvariable=variable, width=11)
        field.grid(row=row, column=col + 1, padx=4)
        return text, field

    def update_parameter_visibility(self):
        if self.loess_enabled.get():
            self.loess_off_label.grid_remove()
            self.span_frame.grid()
        else:
            self.span_frame.grid_remove()
            self.loess_off_label.grid()
        if not self.is_mr and self.ahe_enabled:
            if self.slope_mode.get() == "高场拟合":
                self.manual_slope_frame.grid_remove()
                self.fit_range_frame.grid()
            else:
                self.fit_range_frame.grid_remove()
                self.manual_slope_frame.grid()

    def on_loess_toggle(self, *_):
        if self._switching:
            return
        if self.loess_enabled.get():
            raw = self.span.get().strip()
            valid = False
            if raw:
                try:
                    value = float(raw)
                    valid = math.isfinite(value) and 0 < value <= 1
                except ValueError:
                    valid = False
            if not valid:
                self._switching = True
                self.span.set("0.1")
                self._switching = False
        self.update_parameter_visibility()
        self.invalidate()

    def on_include_single_toggle(self, *_):
        if self._switching:
            return
        if (
            not self.include_single.get()
            and self.items[self.current].single
            and not self.process
        ):
            target = next(
                (
                    idx
                    for idx, item in enumerate(self.items)
                    if not item.single and item.error is None
                ),
                None,
            )
            if target is not None:
                self.listbox.selection_clear(0, "end")
                self.listbox.selection_set(target)
                self.listbox.see(target)
                self.select()
                return
        self.update_field_info()

    def on_slope_mode_change(self, *_):
        if self._switching:
            return
        self.update_parameter_visibility()
        self.invalidate()

    def cache_key(self):
        return self.items[self.current].key, self.settings(self.items[self.current])

    def update_field_info(self):
        item = self.items[self.current]
        if item.error is not None:
            hint = (
                "已关闭单向处理，导出时跳过此段（仅保留原始切割）"
                if not self.include_single.get()
                else "取消勾选左侧单向开关可跳过此段"
            )
            self.info.set(f"{item.source} · {item.note} · {item.error}（{hint}）")
            return
        ranges = tuple(dict.fromkeys(item.field_support))
        text = (
            item.source
            + " · "
            + item.note
            + " · 实测支持 "
            + " / ".join(r.label for r in ranges)
        )
        try:
            bounds = (float(self.start.get()) / 10000, float(self.end.get()) / 10000)
        except ValueError:
            self.info.set(text)
            return
        extension = max(r.extension_oe(*bounds) for r in ranges)
        if any(r.outside(b) for r in ranges for b in bounds):
            text += f"，当前网格最大外推 {extension:.10g} Oe"
            if reaches_extrapolation_limit(extension):
                text += "，请缩小插值范围"
        self.info.set(text)

    def restore_cached(self):
        try:
            self.preview_data = self.preview_cache.get(self.cache_key())
        except ValueError:
            self.preview_data = None
        self.plot_limits = None
        if self.preview_data is not None:
            note = self.preview_data.get("note", "")
            self.status.set(
                "已恢复当前温度与参数的缓存预览" + (f" · {note}" if note else "")
            )
        elif not self.process:
            self.status.set("当前温度 / 参数尚无缓存，请更新预览。")
        self.draw()
        return self.preview_data is not None

    def invalidate(self, *_):
        if self._switching:
            return
        self.remember()
        self.update_field_info()
        self.restore_cached()

    def remember(self):
        key = self.items[self.current].key
        self.loess_map[key] = self.loess_enabled.get()
        self.spans[key], self.slopes[key] = self.span.get(), self.slope.get()

    def select(self, *_):
        selection = self.listbox.curselection()
        if not selection:
            return
        if self.process:
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(self.current)
            return
        self.remember()
        self.current = selection[0]
        item = self.items[self.current]
        self._switching = True
        self.loess_enabled.set(self.loess_map.get(item.key, True))
        self.span.set(self.spans.get(item.key, "0.1"))
        self.slope.set(self.slopes.get(item.key, ""))
        self._switching = False
        self.update_parameter_visibility()
        self.update_field_info()
        self.restore_cached()

    def apply_span(self):
        enabled = self.loess_enabled.get()
        value = self.span.get()
        for item in self.items:
            self.loess_map[item.key] = enabled
            if enabled:
                self.spans[item.key] = value
        self.status.set(
            "当前 Loess span 已应用到全部温度；更新预览后查看效果。"
            if enabled
            else "已对全部温度关闭 Loess 平滑；更新预览后查看效果。"
        )

    def settings(self, item):
        use_loess = self.loess_map.get(item.key, True)
        span = float(self.spans[item.key]) if use_loess else None
        if self.is_mr:
            return MRSettings(
                span=span,
                points=int(self.points.get()),
                start_oe=float(self.start.get()),
                end_oe=float(self.end.get()),
                thickness_mm=float(self.thickness.get() or 0),
                width_mm=float(self.width.get() or 0),
                length_mm=float(self.length.get() or 0),
                geometry_mode=self.geometry_mode,
            )
        if not self.ahe_enabled:
            return HallSettings(
                span=span,
                points=int(self.points.get()),
                start_oe=float(self.start.get()),
                end_oe=float(self.end.get()),
                thickness_mm=float(self.thickness.get() or 0),
                width_mm=float(self.width.get() or 0),
                geometry_mode=self.geometry_mode,
                slope_mode="off",
                slope=None,
                fit_min_t=self._fit_defaults[0],
                fit_max_t=self._fit_defaults[1],
            )
        if self.slope_mode.get() == "高场拟合":
            return HallSettings(
                span=span,
                points=int(self.points.get()),
                start_oe=float(self.start.get()),
                end_oe=float(self.end.get()),
                thickness_mm=float(self.thickness.get() or 0),
                width_mm=float(self.width.get() or 0),
                geometry_mode=self.geometry_mode,
                slope_mode="fit",
                slope=None,
                fit_min_t=float(self.fit_min.get()),
                fit_max_t=float(self.fit_max.get()),
            )
        return HallSettings(
            span=span,
            points=int(self.points.get()),
            start_oe=float(self.start.get()),
            end_oe=float(self.end.get()),
            thickness_mm=float(self.thickness.get() or 0),
            width_mm=float(self.width.get() or 0),
            geometry_mode=self.geometry_mode,
            slope_mode="manual",
            slope=float(self.slopes[item.key])
            if self.slopes[item.key].strip()
            else None,
            fit_min_t=self._fit_defaults[0],
            fit_max_t=self._fit_defaults[1],
        )

    def preview(self):
        if self.process:
            return
        try:
            self.remember()
            item = self.items[self.current]
            if item.single and not self.include_single.get():
                raise ValueError(
                    "已取消单向处理，单向扫场段仅保留原始切割数据；请选择双向温度段预览，或勾选单向开关。"
                )
            settings = self.settings(item)
            settings.validate(preview=True)
            item.validate_grid(settings)
            if self.restore_cached():
                return
            self.pending_settings = settings
            self.pending_key = (self.items[self.current].key, settings)
            self.process, self.events = start_preview(
                self.items[self.current], settings
            )
        except Exception as exc:
            messagebox.showerror(f"{self.kind} 预览", str(exc), parent=self.window)
            return
        self.preview_result = None
        self.preview_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        self.status.set(
            "正在独立后台 Origin 中计算插值（已关闭 Loess），请稍候…"
            if settings.span is None
            else "正在独立后台 Origin 中计算 Loess 与插值，请稍候…"
        )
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
        # Drain the last response after the worker exits.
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
            self.preview_cache[self.pending_key] = self.preview_result[1]
            self.remember()
            try:
                same = self.settings(self.items[self.current]) == self.pending_settings
            except ValueError:
                same = False
            if not same:
                self.status.set("计算期间参数已修改，请更新预览。")
                return
            self.preview_data = self.preview_result[1]
            loess_detail = (
                " · 已关闭 Loess" if self.pending_settings.span is None else ""
            )
            if self.is_mr:
                zero = self.preview_data["zero_resistance"][0]
                detail = f" · 零场电阻 {zero:.8g} Ω"
            elif not self.ahe_enabled:
                detail = " · 未开启 AHE，保留总 Hall 电阻率"
            else:
                slope = self.preview_data.get("slope")
                detail = (
                    f" · 普通 Hall 斜率 {slope:.8g} µΩ cm/T"
                    if slope is not None
                    else " · 未填写斜率，异常 Hall 待计算"
                )
            if (
                not self.is_mr
                and self.ahe_enabled
                and self.preview_data.get("branch_slopes")
            ):
                detail += (
                    " · 分段斜率（1−/1+；双支另含2−/2+） "
                    + " / ".join(f"{v:.8g}" for v in self.preview_data["branch_slopes"])
                    + "（等权平均，仅扣除 kB）"
                )
            self.status.set(
                "预览完成 · " + self.preview_data["note"] + loess_detail + detail
            )
            self.draw()
        else:
            self.status.set("预览失败")
            messagebox.showerror(
                f"{self.kind} 预览",
                str(self.preview_result[1])
                if self.preview_result
                else f"后台退出：{code}",
                parent=self.window,
            )

    def reset_plot(self):
        self.plot_limits = None
        self.draw()

    def draw(self):
        from .preview_navigation import curve_limits, draw_curve, finite_runs

        if not hasattr(self, "canvas"):
            return
        c = self.canvas
        c.delete("all")
        width, height = c.winfo_width(), c.winfo_height()
        if not self.preview_data:
            c.create_text(
                width / 2,
                height / 2,
                text=(
                    "当前温度已关闭 Loess，点击「更新当前温度预览」查看原始与插值结果"
                    if not self.loess_enabled.get()
                    else "选择温度、设置 span，然后更新预览"
                ),
                fill="#667085",
            )
            return
        if getattr(self, "plot_key", None) != self.view.get():
            self.plot_limits = None
            self.plot_key = self.view.get()
        columns = self.preview_data["columns"]
        loess_off = not self.loess_enabled.get()
        raw_specs = (
            [
                (0, 1, "原始下降", "#2563eb"),
                (2, 3, "原始上升", "#dc563c"),
            ]
            if loess_off
            else [
                (0, 1, "原始下降", "#b8c7db"),
                (2, 3, "原始上升", "#ecc3ba"),
                (4, 5, "Loess 下降", "#2563eb"),
                (6, 7, "Loess 上升", "#dc563c"),
            ]
        )
        options = {
            "原始 / Loess": (
                raw_specs,
                "Field (Oe)",
                "Rxy (Ohms)",
            ),
            "插值 / 外推": (
                [(8, 9, "下降", "#2563eb"), (10, 11, "上升", "#dc563c")],
                "Field (Oe)",
                "Rxy (Ohms)",
            ),
            "Hall 电阻率": (
                [(17, 19, "分支 1", "#2563eb"), (22, 24, "分支 2", "#dc563c")],
                "B (T)",
                "ρxy (µΩ cm)",
            ),
            "异常 Hall": (
                [(17, 20, "分支 1", "#2563eb"), (22, 25, "分支 2", "#dc563c")],
                "B (T)",
                "ρxy anomalous (µΩ cm)",
            ),
        }
        if self.is_mr:
            for key in ("原始 / Loess", "插值 / 外推"):
                specs, xlabel, _ = options[key]
                options[key] = specs, xlabel, "Rxx (Ohms)"
            options.update(
                {
                    "MR 电阻率": (
                        [(17, 19, "分支 1", "#2563eb"), (22, 24, "分支 2", "#dc563c")],
                        "B (T)",
                        "ρxx (µΩ cm)",
                    ),
                    "MR (%)": (
                        [(17, 20, "分支 1", "#2563eb"), (22, 25, "分支 2", "#dc563c")],
                        "B (T)",
                        "MR (%)",
                    ),
                }
            )
        specs, xlabel, ylabel = options[self.view.get()]
        direction = self.sweep.get()
        item = self.items[self.current]

        def branch_direction(xi):
            if xi in (0, 4, 8):
                return "下降扫场"
            if xi in (2, 6, 10):
                return "上升扫场"
            if item.single:
                return "下降扫场" if item.down[0] else "上升扫场"
            return "上升扫场" if xi == 17 else "下降扫场"

        specs = [
            spec
            for spec in specs
            if direction == "全部" or branch_direction(spec[0]) == direction
        ]
        curves = []
        for xi, yi, label, color in specs:
            runs = finite_runs(zip(columns[xi], columns[yi]))
            if runs:
                curves.append((runs, label, color))
        if not curves:
            empty_msg = (
                "请填写厚度、宽度和触点间距后更新预览。"
                if self.is_mr
                else "当前未开启 AHE，不计算异常 Hall。"
                if self.view.get() == "异常 Hall" and not self.ahe_enabled
                else "请先在电学主页面填写尺寸后更新预览。"
                if not self.ahe_enabled or self.view.get() == "Hall 电阻率"
                else "请填写厚度及普通 Hall 斜率/拟合范围后更新预览。"
            )
            c.create_text(width / 2, height / 2, text=empty_msg)
            return
        if self.plot_limits is None:
            xmin, xmax, ymin, ymax = curve_limits(curves)
            dy = max((ymax - ymin) * 0.08, abs(ymax) * 1e-5, 1e-12)
            dx = max((xmax - xmin) * 0.02, 1e-9)
            self.plot_limits = (xmin - dx, xmax + dx, ymin - dy, ymax + dy)
        xmin, xmax, ymin, ymax = self.plot_limits
        left, right, top, bottom = 100, width - 25, 45, height - 50
        if right <= left or bottom <= top:
            return

        def xy(x, y):
            return left + (x - xmin) / max(xmax - xmin, 1e-12) * (
                right - left
            ), bottom - (y - ymin) / (ymax - ymin) * (bottom - top)

        for i in range(5):
            x = xmin + (xmax - xmin) * i / 4
            y = ymin + (ymax - ymin) * i / 4
            px, _ = xy(x, ymin)
            _, py = xy(xmin, y)
            c.create_line(left, py, right, py, fill="#edf0f4")
            c.create_text(left - 8, py, text=f"{y:.4g}", anchor="e")
            c.create_text(px, bottom + 14, text=f"{x:.5g}")
        c.create_rectangle(left, top, right, bottom, outline="#8290a2")
        c.create_text((left + right) / 2, height - 12, text=xlabel)
        c.create_text(left, 15, text=ylabel, anchor="w")
        for j, (runs, label, color) in enumerate(curves):
            draw_curve(c, runs, self.plot_limits, xy, color)
            c.create_text(
                right - 4, top + 14 + j * 18, text=label, anchor="e", fill=color
            )

    def save(self):
        if self.process:
            return
        try:
            if not self.geometry_confirmed:
                raise ValueError("请先在电学处理主页面设置并核对共用尺寸与构型。")
            self.remember()
            configs = {
                i.key: self.settings(i)
                for i in self.items
                if self.include_single.get() or not i.single
            }
            job_type = MRJob if self.is_mr else HallJob
            job = job_type(self.plan.settings, configs, self.include_single.get())
            job.validate(self.plan)
        except Exception as exc:
            messagebox.showerror(f"{self.kind} 设置", str(exc), parent=self.window)
            return
        self.result = job
        self.preview_cache.clear()
        self.preview_data = None
        self.window.destroy()

    def close(self):
        if self.process:
            messagebox.showinfo(
                "预览运行中", "请等待后台预览结束再关闭。", parent=self.window
            )
            return
        self.preview_cache.clear()
        self.preview_data = None
        self.window.destroy()


class MRDialog(HallDialog):
    def __init__(self, parent, plan, previous=None, *, geometry=None):
        super().__init__(
            parent, plan, previous, kind="MR", geometry=geometry, ahe_enabled=False
        )
