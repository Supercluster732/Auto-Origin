import time
import tkinter as tk
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

from . import dialogs as messagebox
from .appearance import (
    configure_appearance,
    enable_high_dpi,
    scrollable_body,
    style_card,
)
from .batch import discover_all, load_all, measurement_kind
from .cleaning import apply_cleaning
from .core import calculate_sample
from .diagnostics import export_report
from .electrical import ElectricalSettings, load_electrical, preprocess
from .electrical_origin import ElectricalJob
from .exporting import save_export
from .magnetism import candidates, select_magnetic
from .mt import mt_info
from .plotting import PlotSettings
from .selection import require_review
from .worker import start_import


class App:
    def __init__(self, root):
        self.root = root
        root.report_callback_exception = self.callback_error
        configure_appearance(root)
        self.data = []
        self.task = None
        self.task_result = None
        self.hall_job = None
        self.mr_job = None
        self.cleaning = None
        self.magnetic_cleaning = None
        self.magnetic_paths = []
        self.magnetic_marks = {}
        self.selection = None
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.title("Auto Origin · 磁学处理 / 电学数据处理 / 热学数据处理")
        scale = root.winfo_fpixels("1i") / 96
        width = min(round(1180 * scale), root.winfo_screenwidth() - 80)
        height = min(round(900 * scale), root.winfo_screenheight() - 100)
        root.geometry(f"{width}x{height}")
        root.minsize(min(850, width), min(610, height))
        self.mode = tk.StringVar(value="磁学 MH / MT")
        sidebar = ttk.Frame(root, style="Nav.TFrame", padding=(24, 30))
        sidebar.pack(side="left", fill="y")
        ttk.Label(sidebar, text="AO /", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(sidebar, text="AUTO ORIGIN", style="Nav.TLabel").pack(
            anchor="w", pady=(6, 40)
        )
        ttk.Label(sidebar, text="数据工作台", style="Nav.TLabel").pack(
            anchor="w", pady=(0, 12)
        )
        for label, value in [
            ("磁学分析   →", "磁学 MH / MT"),
            ("电学分析   →", "电学数据处理"),
            ("热学分析   →", "热学数据处理"),
        ]:
            ttk.Radiobutton(
                sidebar,
                text=label,
                value=value,
                variable=self.mode,
                style="Nav.TRadiobutton",
                command=self.change_mode,
            ).pack(fill="x", pady=4)
        self.calculator = None
        ttk.Button(sidebar, text="摩尔质量计算器", command=self.open_calculator).pack(
            fill="x", pady=(20, 4)
        )
        ttk.Button(sidebar, text="导出报错日志", command=self.export_errors).pack(
            fill="x", pady=4
        )
        ttk.Label(
            sidebar,
            text="Origin 自动化\n\n原始数据独立保留\n计算与绘图有序完成",
            style="Nav.TLabel",
            justify="left",
        ).pack(side="bottom", anchor="w", pady=12)
        workspace = ttk.Frame(root)
        workspace.pack(side="left", fill="both", expand=True)
        frame = scrollable_body(workspace)
        ttk.Label(frame, text="WORKSPACE  /  数据处理", style="Eyebrow.TLabel").pack(
            anchor="w", pady=(0, 8)
        )
        self.page_title = tk.StringVar(value="磁学分析")
        ttk.Label(frame, textvariable=self.page_title, style="Title.TLabel").pack(
            anchor="w"
        )
        ttk.Label(
            frame,
            text="从原始测量到计算与绘图，让每一步清晰有序。",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(6, 20))
        # Retain the existing mode control contract for background-task locking.
        self.mode_box = ttk.Combobox(frame, textvariable=self.mode, state="readonly")
        sample = ttk.LabelFrame(
            frame, text="01   样品定义", style="Card.TLabelframe", padding=20
        )
        self.sample_frame = sample
        sample.pack(fill="x")
        self.formula, self.mass, self.unit = (
            tk.StringVar(),
            tk.StringVar(),
            tk.StringVar(value="mg"),
        )
        ttk.Label(sample, text="化学式").grid(row=0, column=0, padx=5)
        ttk.Entry(sample, textvariable=self.formula, width=28).grid(row=0, column=1)
        ttk.Label(sample, text="质量").grid(row=0, column=2, padx=(20, 5))
        ttk.Entry(sample, textvariable=self.mass, width=14).grid(row=0, column=3)
        ttk.Combobox(
            sample,
            textvariable=self.unit,
            values=["mg", "g"],
            width=5,
            state="readonly",
        ).grid(row=0, column=4, padx=5)
        ttk.Button(sample, text="计算 mol", command=self.calculate).grid(
            row=0, column=5, padx=10
        )
        self.sample_info = tk.StringVar(
            value="n = m / M；支持括号、小数计量数和下标数字。含逗号的配比请先明确。"
        )
        ttk.Label(sample, textvariable=self.sample_info).grid(
            row=1, column=0, columnspan=6, sticky="w", pady=(10, 0)
        )
        self.magnetic = tk.StringVar()
        ttk.Label(sample, text="磁性元素").grid(row=2, column=0, pady=8)
        self.magnetic_box = ttk.Combobox(sample, textvariable=self.magnetic, width=26)
        self.magnetic_box.grid(row=2, column=1, sticky="w")
        ttk.Label(sample, text="多个元素用逗号分隔；原子数按化学式自动计算").grid(
            row=2, column=2, columnspan=4, sticky="w"
        )
        self.magnetic_info = tk.StringVar(
            value="先计算 mol 查看候选元素；候选不等同于已确定的磁性离子。"
        )
        ttk.Label(sample, textvariable=self.magnetic_info, wraplength=890).grid(
            row=3, column=0, columnspan=6, sticky="w"
        )
        self.formula.trace_add("write", self.reset_magnetic)
        self.magnetic.trace_add("write", self.show_magnetic)
        selector = ttk.Frame(sample)
        selector.grid(row=4, column=0, columnspan=6, sticky="w", pady=(8, 0))
        ttk.Label(selector, text="处理项目").pack(side="left")
        self.magnetic_kinds = {}
        self.magnetic_options = []
        for kind, label in (("MH", "MH 磁场扫描"), ("MT", "MT 温度扫描（FC / ZFC）")):
            enabled = tk.BooleanVar(value=True)
            self.magnetic_kinds[kind] = enabled
            option = ttk.Checkbutton(selector, text=label, variable=enabled)
            option.pack(side="left", padx=8)
            self.magnetic_options.append(option)
            enabled.trace_add("write", self.change_magnetic_selection)
        plot_frame = ttk.LabelFrame(
            frame, text="02   预览与绘图", style="Card.TLabelframe", padding=20
        )
        self.plot_frame = plot_frame
        plot_frame.pack(fill="x", pady=(12, 0))
        self.plot_type = tk.StringVar(value="线图")
        self.line_width = tk.StringVar(value="2.5")
        ttk.Label(plot_frame, text="图片类型").grid(row=0, column=0, padx=(2, 6))
        ttk.Combobox(
            plot_frame,
            textvariable=self.plot_type,
            values=["线图", "点图"],
            width=10,
            state="readonly",
        ).grid(row=0, column=1, padx=(0, 20))
        ttk.Label(plot_frame, text="线宽").grid(row=0, column=2, padx=(2, 6))
        ttk.Combobox(
            plot_frame,
            textvariable=self.line_width,
            values=["1", "1.5", "2", "2.5", "3", "4", "5"],
            width=8,
            state="readonly",
        ).grid(row=0, column=3, padx=(0, 20))
        ttk.Label(
            plot_frame,
            text="MH：System Color List，温度从 2 K 的紫色端递增到高温红色端；坐标轴主/次刻度向内",
            style="Muted.TLabel",
            wraplength=850,
        ).grid(row=2, column=0, columnspan=5, sticky="w", pady=(10, 0))
        ttk.Button(
            plot_frame,
            text="人工去除坏点 / MH・MT 预览",
            command=self.configure_magnetic_cleaning,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.magnetic_cleaning_info = tk.StringVar(value="未人工剔除；原始数据完整保留")
        ttk.Label(plot_frame, textvariable=self.magnetic_cleaning_info).grid(
            row=1, column=3, columnspan=2, sticky="w", pady=(10, 0)
        )
        self.electrical_frame = ttk.LabelFrame(
            frame, text="01   电学处理引导", style="Card.TLabelframe", padding=20
        )
        self.electrical_frame.columnconfigure(0, weight=1)
        self._rt_segments_cache = None

        step1 = ttk.Frame(self.electrical_frame, style="Card.TFrame")
        step1.pack(fill="x")
        step1_head = ttk.Frame(step1, style="Card.TFrame")
        step1_head.pack(fill="x", pady=(0, 8))
        ttk.Label(
            step1_head, text="步骤 1 · 数据预处理与分段", style="Section.TLabel"
        ).pack(side="left")
        ttk.Label(
            step1_head,
            text="先在下方「数据工作区」导入 .dat 文件，再按需调整分段容差、审核支线或剔除坏点",
            style="Muted.TLabel",
        ).pack(side="left", padx=(12, 0))
        tol_row = ttk.Frame(step1, style="Card.TFrame")
        tol_row.pack(fill="x", pady=(0, 6))
        self.zero_field = tk.StringVar(value="5")
        self.temp_tolerance = tk.StringVar(value="0.1")
        ttk.Label(tol_row, text="零场 |H| ≤ (Oe)").pack(side="left")
        ttk.Entry(tol_row, textvariable=self.zero_field, width=10).pack(
            side="left", padx=(6, 16)
        )
        ttk.Label(tol_row, text="温度半宽 (K)").pack(side="left")
        ttk.Entry(tol_row, textvariable=self.temp_tolerance, width=10).pack(
            side="left", padx=(6, 16)
        )
        ttk.Label(
            tol_row,
            text="扫场跨度 ≥20 Oe；RT 温差 ≥0.5 K；每段至少 5 点",
            style="Muted.TLabel",
        ).pack(side="left")
        prep_row = ttk.Frame(step1, style="Card.TFrame")
        prep_row.pack(fill="x", pady=(2, 0))
        ttk.Button(
            prep_row,
            text="多文件 / 重复段 / 扫场支线审核",
            command=self.configure_selection,
        ).pack(side="left")
        ttk.Button(
            prep_row,
            text="人工去除坏点 / 原始数据预览",
            command=self.configure_cleaning,
        ).pack(side="left", padx=(10, 14))
        self.cleaning_info = tk.StringVar(value="未剔除坏点；RT 输出温度＋Ch1")
        ttk.Label(prep_row, textvariable=self.cleaning_info, wraplength=440).pack(
            side="left"
        )

        ttk.Separator(self.electrical_frame, orient="horizontal").pack(
            fill="x", pady=14
        )

        step2 = ttk.Frame(self.electrical_frame, style="Card.TFrame")
        step2.pack(fill="x")
        step2_head = ttk.Frame(step2, style="Card.TFrame")
        step2_head.pack(fill="x", pady=(0, 8))
        ttk.Label(
            step2_head, text="步骤 2 · 选择要执行的分析操作", style="Section.TLabel"
        ).pack(side="left")
        ttk.Label(
            step2_head,
            text="未勾选项目不做强制要求；可单独勾选 RT / Hall / MR，全不勾选则仅导入原始表并按容差分段切割",
            style="Muted.TLabel",
        ).pack(side="left", padx=(12, 0))
        ops_row = ttk.Frame(step2, style="Card.TFrame")
        ops_row.pack(fill="x")
        self.rt_enabled = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            ops_row,
            text="处理 RT（Resistance Ch1）",
            variable=self.rt_enabled,
        ).pack(side="left", padx=(0, 24))
        self.hall_enabled = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            ops_row,
            text="处理 Hall（Resistance Ch2）",
            variable=self.hall_enabled,
        ).pack(side="left", padx=(0, 24))
        self.mr_enabled = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            ops_row,
            text="处理 MR（Resistance Ch1）",
            variable=self.mr_enabled,
        ).pack(side="left")
        self.ane_enabled = tk.BooleanVar(value=False)
        self.ahe_option_frame = ttk.Frame(step2, style="Card.TFrame")
        ttk.Checkbutton(
            self.ahe_option_frame,
            text="汇总反常霍尔（AHE）",
            variable=self.ane_enabled,
        ).pack(side="left")
        ttk.Label(
            self.ahe_option_frame,
            text="开启后在 Hall 参数窗口设置普通 Hall 斜率（高场拟合或手动填写）",
            style="Muted.TLabel",
        ).pack(side="left", padx=(12, 0))

        ttk.Separator(self.electrical_frame, orient="horizontal").pack(
            fill="x", pady=14
        )

        step3 = ttk.Frame(self.electrical_frame, style="Card.TFrame")
        step3.pack(fill="x")
        step3_head = ttk.Frame(step3, style="Card.TFrame")
        step3_head.pack(fill="x", pady=(0, 8))
        ttk.Label(
            step3_head, text="步骤 3 · 配置所选操作所需参数", style="Section.TLabel"
        ).pack(side="left")
        self.electrical_next_step = tk.StringVar(
            value="下一步：在下方「数据工作区」选择电学 DAT 文件"
        )
        self.next_step_badge = ttk.Label(
            step3_head,
            textvariable=self.electrical_next_step,
            style="Badge.TLabel",
        )
        self.next_step_badge.pack(side="right")

        self.no_extra_params_frame = ttk.Frame(step3, style="Card.TFrame")
        ttk.Label(
            self.no_extra_params_frame,
            text="当前仅执行基础导入与分段切割，无需填写构型尺寸或 RT / Hall / MR 参数；如需计算请在步骤 2 勾选。",
            style="Muted.TLabel",
            wraplength=860,
        ).pack(anchor="w")

        self.electrical_geometry = None
        self.geometry_info = tk.StringVar(value="共用尺寸未设置（RT / Hall / MR 共用）")
        self.geometry_need_info = tk.StringVar(value="")
        self.geometry_section = ttk.Frame(step3, style="Card.TFrame")
        geo_row = ttk.Frame(self.geometry_section, style="Card.TFrame")
        geo_row.pack(fill="x", pady=(0, 4))
        ttk.Button(
            geo_row,
            text="面内 / 面外构型与尺寸示意…",
            command=self.configure_geometry,
        ).pack(side="left")
        self.geometry_state = ttk.Label(geo_row)
        self.geometry_state.pack(side="left", padx=(12, 16))
        ttk.Label(geo_row, textvariable=self.geometry_info, wraplength=500).pack(
            side="left"
        )
        dimensions = ttk.Frame(self.geometry_section, style="Card.TFrame")
        dimensions.pack(fill="x", pady=(2, 4))
        self.dimension_states = []
        for name in ("厚度 t", "宽度 w", "间距 Lxx"):
            label = ttk.Label(dimensions, text=name)
            label.pack(side="left", padx=(0, 14))
            self.dimension_states.append(label)
        self.geometry_need_label = ttk.Label(
            dimensions,
            textvariable=self.geometry_need_info,
            style="Muted.TLabel",
            wraplength=560,
        )
        self.geometry_need_label.pack(side="left", padx=(8, 0))

        self.hall_section = ttk.Frame(step3, style="Card.TFrame")
        ttk.Button(
            self.hall_section,
            text="Hall 参数 / 各温度预览",
            command=self.configure_hall,
        ).pack(side="left")
        self.hall_state = ttk.Label(self.hall_section)
        self.hall_state.pack(side="left", padx=(12, 16))
        self.hall_mode_hint = tk.StringVar(value="")
        ttk.Label(
            self.hall_section,
            textvariable=self.hall_mode_hint,
            style="Muted.TLabel",
            wraplength=560,
        ).pack(side="left")

        self.mr_section = ttk.Frame(step3, style="Card.TFrame")
        ttk.Button(
            self.mr_section,
            text="MR 参数 / 各温度预览",
            command=self.configure_mr,
        ).pack(side="left")
        self.mr_state = ttk.Label(self.mr_section)
        self.mr_state.pack(side="left", padx=(12, 16))
        ttk.Label(
            self.mr_section,
            text="可按温度开启或关闭 Loess 平滑，并设置插值网格。",
            style="Muted.TLabel",
            wraplength=560,
        ).pack(side="left")

        self.sigma_hint_frame = ttk.Frame(step3, style="Card.TFrame")
        self.assume_equal_resistivity = tk.BooleanVar(value=False)
        self.sigma_option = ttk.Checkbutton(
            self.sigma_hint_frame,
            variable=self.assume_equal_resistivity,
        )
        self.sigma_option.pack(anchor="w")

        for card in (sample, plot_frame, self.electrical_frame):
            style_card(card)
        self.next_step_badge.configure(style="Badge.TLabel")
        from .thermal_gui import ThermalPanel

        self.thermal_panel = ThermalPanel(frame, self)
        self.data_card = ttk.Frame(frame, style="Card.TFrame", padding=20)
        self.data_card.pack(fill="both", expand=True, pady=(18, 0))
        data_heading = ttk.Frame(self.data_card, style="Card.TFrame")
        data_heading.pack(fill="x", pady=(0, 16))
        ttk.Label(data_heading, text="数据工作区", style="Section.TLabel").pack(
            side="left"
        )
        self.file_count = tk.StringVar(value="0 个文件")
        ttk.Label(
            data_heading, textvariable=self.file_count, style="Badge.TLabel"
        ).pack(side="right")
        toolbar = self.toolbar = ttk.Frame(self.data_card, style="Card.TFrame")
        toolbar.pack(fill="x", pady=(0, 16))
        ttk.Button(toolbar, text="选择数据文件夹", command=self.folder).pack(
            side="left"
        )
        ttk.Button(toolbar, text="选择数据文件", command=self.files).pack(
            side="left", padx=8
        )
        ttk.Button(toolbar, text="清空", command=lambda: self.load([])).pack(
            side="left"
        )
        self.import_button = ttk.Button(
            toolbar,
            text="导入并计算所选磁学数据",
            command=self.import_data,
            style="Accent.TButton",
            state="disabled",
        )
        self.import_button.pack(side="right")
        table_frame = ttk.Frame(self.data_card, style="Card.TFrame")
        table_frame.pack(fill="both", expand=True)
        self.table = ttk.Treeview(
            table_frame,
            columns=("file", "temp", "rows", "cols", "encoding"),
            show="headings",
            height=5,
        )
        for name, title, width in [
            ("file", "文件名", 390),
            ("temp", "类型 / 测试条件", 160),
            ("rows", "数据行", 100),
            ("cols", "列数", 70),
            ("encoding", "编码", 110),
        ]:
            self.table.heading(name, text=title)
            self.table.column(name, width=width)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.empty_state = ttk.Frame(table_frame, style="Card.TFrame", padding=16)
        ttk.Label(
            self.empty_state, text="从一组测量数据开始", style="Section.TLabel"
        ).pack(pady=(0, 8))
        ttk.Label(
            self.empty_state,
            text="选择数据文件夹或 .dat 文件，自动识别测试类型与数据列。",
            style="CardMuted.TLabel",
        ).pack()
        self.empty_state.place(relx=0.5, rely=0.58, anchor="center")
        self.table.tag_configure("alternate", background="#f5f8fa")
        self.status = tk.StringVar(
            value="一次选择 MH、FC、ZFC 数据，自动分类处理，忽略 .gph。"
        )
        ttk.Label(
            frame, textvariable=self.status, style="Muted.TLabel", wraplength=940
        ).pack(anchor="w", pady=(14, 6))
        self.formula_hint = tk.StringVar(
            value="MH：每组 6 列，空 1 列；MT：每组 8 列，空 1 列。共用样品信息，自动识别文件类型。\nMT：A=T；B=磁矩；C=B/n；D=C/磁性原子数；E=D/场(Oe)；F=1/E；G=D/5585；H=E*A。"
        )
        details = ttk.Frame(frame)
        details.pack(fill="x", pady=(6, 0))
        hint = ttk.Label(
            details,
            textvariable=self.formula_hint,
            style="Muted.TLabel",
            wraplength=940,
        )

        def toggle_details():
            if hint.winfo_manager():
                hint.pack_forget()
                details_button.configure(text="＋ 查看输出列与计算说明")
            else:
                hint.pack(anchor="w", pady=8)
                details_button.configure(text="－ 收起输出说明")

        details_button = ttk.Button(
            details, text="＋ 查看输出列与计算说明", command=toggle_details
        )
        details_button.pack(anchor="w")
        self.status.trace_add("write", lambda *_: self.refresh_readiness())
        self.rt_enabled.trace_add("write", self.on_rt_changed)
        self.hall_enabled.trace_add("write", self.on_hall_changed)
        self.mr_enabled.trace_add("write", self.on_mr_changed)
        self.ane_enabled.trace_add("write", self.on_ahe_changed)
        for variable in (
            self.zero_field,
            self.temp_tolerance,
        ):
            variable.trace_add("write", lambda *_: self.refresh_readiness())
        self.refresh_readiness()

    def open_calculator(self):
        from .molar_calculator import MolecularMassApp

        if self.calculator is None or not self.calculator.root.winfo_exists():
            self.calculator = MolecularMassApp(tk.Toplevel(self.root))
        self.calculator.root.deiconify()
        self.calculator.root.lift()
        return self.calculator

    def _active_electrical_kinds(self):
        from .electrical_origin import selected_kinds

        return selected_kinds(
            rt=self.rt_enabled.get(),
            hall=self.hall_enabled.get(),
            mr=self.mr_enabled.get(),
        )

    def _active_electrical_channels(self):
        from .cleaning import CHANNELS

        channels = []
        if self.rt_enabled.get() or self.mr_enabled.get():
            channels.append(CHANNELS[0])
        if self.hall_enabled.get():
            channels.append(CHANNELS[1])
        return tuple(channels) if channels else CHANNELS

    def _sync_field_job_keys(self):
        if not self.data or (self.hall_job is None and self.mr_job is None):
            return
        try:
            from .hall import prepare_hall
            from .mr import prepare_mr
            from .selection import select_plan

            working_data = apply_cleaning(self.data, self.cleaning)
            raw_plan = preprocess(working_data, self.get_electrical_settings())
            kinds = self._active_electrical_kinds()
            if "Field" not in kinds:
                return
            if self.selection is not None:
                self.selection.validate(self.data, raw_plan, kinds=kinds)
            target_plan = select_plan(raw_plan, self.selection, kinds=kinds)
            other_kinds = (
                frozenset(("Field",))
                if "RT" in kinds
                else frozenset(("RT", "Field"))
            )
            other_plan = select_plan(
                raw_plan,
                self.selection
                if self.selection is not None
                and {
                    (s.source, s.start, s.stop)
                    for s in raw_plan.segments
                    if s.kind in other_kinds
                }.issubset(self.selection.decisions)
                else None,
                kinds=other_kinds,
            )
            for name, prepare in (("hall_job", prepare_hall), ("mr_job", prepare_mr)):
                job = getattr(self, name)
                if job is None:
                    continue
                try:
                    target_items = [
                        i
                        for i in prepare(
                            target_plan, include_single=job.include_single
                        )
                        if job.include_single or not i.single
                    ]
                except ValueError:
                    continue
                if set(job.settings) == {i.key for i in target_items}:
                    continue
                try:
                    other_items = [
                        i
                        for i in prepare(
                            other_plan, include_single=job.include_single
                        )
                        if job.include_single or not i.single
                    ]
                except ValueError:
                    continue
                if (
                    len(other_items) == len(target_items)
                    and set(job.settings) == {i.key for i in other_items}
                    and [
                        (i.temperature, i.source) for i in other_items
                    ] == [(i.temperature, i.source) for i in target_items]
                ):
                    setattr(
                        self,
                        name,
                        replace(
                            job,
                            settings={
                                new.key: job.settings[old.key]
                                for old, new in zip(other_items, target_items)
                            },
                        ),
                    )
        except ValueError:
            return

    def _job_matches_active_plan(self, job):
        if not self.data:
            return True
        try:
            working_data = apply_cleaning(self.data, self.cleaning)
            raw_plan = preprocess(working_data, self.get_electrical_settings())
            plan = require_review(
                self.data, raw_plan, self.selection, kinds=self._active_electrical_kinds()
            )
            job.validate(plan)
            return True
        except ValueError:
            return False

    def _hall_job_matches_ahe(self, job):
        if job is None:
            return False
        if not job.settings:
            return not job.include_single and not self.ane_enabled.get()
        modes = {
            getattr(setting, "slope_mode", "manual")
            for setting in job.settings.values()
        }
        if self.ane_enabled.get():
            return "off" not in modes
        return modes == {"off"} and all(
            setting.slope is None for setting in job.settings.values()
        )

    def on_rt_changed(self, *_):
        self._sync_field_job_keys()
        self.refresh_readiness()

    def on_hall_changed(self, *_):
        if not self.hall_enabled.get():
            if self.assume_equal_resistivity.get():
                self.assume_equal_resistivity.set(False)
            if self.ane_enabled.get():
                self.ane_enabled.set(False)
                self._sync_field_job_keys()
                self.refresh_readiness()
                return
        self._sync_field_job_keys()
        self.refresh_readiness()

    def on_mr_changed(self, *_):
        if not self.mr_enabled.get() and self.assume_equal_resistivity.get():
            self.assume_equal_resistivity.set(False)
        self._sync_field_job_keys()
        self.refresh_readiness()

    def on_ahe_changed(self, *_):
        if self.hall_job is not None:
            if not self.ane_enabled.get():
                if not self._hall_job_matches_ahe(self.hall_job):
                    self.hall_job = replace(
                        self.hall_job,
                        settings={
                            key: replace(value, slope_mode="off", slope=None)
                            for key, value in self.hall_job.settings.items()
                        },
                    )
                    self.status.set(
                        "已关闭 AHE：Hall 已保存参数已同步为不扣除普通 Hall 斜率。"
                    )
            elif not self._hall_job_matches_ahe(self.hall_job):
                self.hall_job = None
                self.status.set(
                    "已开启 AHE：原 Hall 参数未配置普通 Hall 斜率/拟合范围，请重新打开 Hall 参数并保存。"
                )
        self.refresh_readiness()

    def refresh_readiness(self):
        import math

        from .geometry_gui import geometry_ready

        geometry = self.electrical_geometry
        rt_on = self.rt_enabled.get()
        hall_on = self.hall_enabled.get()
        mr_on = self.mr_enabled.get()
        ahe_on = self.ane_enabled.get()
        needs_geometry = rt_on or hall_on or mr_on
        geo_ready = geometry_ready(geometry, rt=rt_on, mr=mr_on, hall=hall_on)

        def paint(label, ready, text):
            label.configure(
                text="■ " + text, foreground="#16734b" if ready else "#b42318"
            )

        paint(
            self.geometry_state,
            geo_ready,
            "已核对构型"
            if geo_ready
            else "尺寸待补全"
            if geometry
            else "未设置构型与尺寸",
        )
        if mr_on or rt_on:
            shown_dims = {"厚度 t", "宽度 w", "间距 Lxx"}
        elif geometry is None:
            shown_dims = {"厚度 t", "宽度 w"}
        elif geometry[0] == "in_plane":
            shown_dims = {"宽度 w"}
        else:
            shown_dims = {"厚度 t"}
        for label in self.dimension_states:
            if label.winfo_manager():
                label.pack_forget()
        if self.geometry_need_label.winfo_manager():
            self.geometry_need_label.pack_forget()
        for label, name, value in zip(
            self.dimension_states,
            ("厚度 t", "宽度 w", "间距 Lxx"),
            geometry[1:] if geometry else ("", "", ""),
        ):
            try:
                ready = math.isfinite(float(value)) and float(value) > 0
            except ValueError:
                ready = False
            paint(label, ready, name + (" 已填" if ready else " 未填"))
            if name in shown_dims:
                label.pack(side="left", padx=(0, 14))
        self.geometry_need_label.pack(side="left", padx=(8, 0))

        hall_ready = False
        mr_ready = False
        for name, label, job, enabled in (
            ("Hall", self.hall_state, self.hall_job, self.hall_enabled),
            ("MR", self.mr_state, self.mr_job, self.mr_enabled),
        ):
            if not enabled.get():
                label.configure(text="■ 未启用", foreground="#64748b")
                continue
            this_geo_ready = geometry_ready(
                geometry, mr=(name == "MR"), hall=(name == "Hall")
            )
            try:
                ready = (
                    job is not None
                    and job.electrical == self.get_electrical_settings()
                    and this_geo_ready
                    and (name != "Hall" or self._hall_job_matches_ahe(job))
                    and self._job_matches_active_plan(job)
                )
            except ValueError:
                ready = False
            if name == "Hall":
                hall_ready = ready
            else:
                mr_ready = ready
            paint(label, ready, "参数已保存" if ready else "参数待填写")

        # Dynamic visibility: only display controls required by current selections.
        if hall_on:
            if not self.ahe_option_frame.winfo_manager():
                self.ahe_option_frame.pack(fill="x", pady=(8, 0), padx=(20, 0))
        elif self.ahe_option_frame.winfo_manager():
            self.ahe_option_frame.pack_forget()

        self.hall_mode_hint.set(
            "AHE 已开启：请在 Hall 窗口选择高场拟合或手动斜率以计算并汇总 AHE。"
            if ahe_on
            else "AHE 未开启：仅计算总 Hall 电阻率 ρxy，不扣除普通 Hall 斜率。"
        )
        if hall_on and mr_on:
            self.geometry_need_info.set(
                "RT / Hall / MR 共用样品尺寸" if rt_on else "Hall / MR 共用样品尺寸"
            )
            transverse = "ρzz" if geometry and geometry[0] == "in_plane" else "ρyy"
            self.sigma_option.configure(
                text=f"假设 ρxx = {transverse}，计算电导率 σ（Hall 与 MR 需使用相同插值网格）",
                state="normal" if geo_ready else "disabled",
            )
        elif mr_on and rt_on:
            self.geometry_need_info.set("MR 与 RT 电阻率需要 t、w、Lxx")
        elif mr_on:
            self.geometry_need_info.set("MR 电阻率需要 t、w、Lxx")
        elif hall_on and rt_on:
            self.geometry_need_info.set("Hall 需核对构型；RT 电阻率需要 t、w、Lxx")
        elif hall_on:
            self.geometry_need_info.set(
                "Hall 电阻率需核对构型与样品尺寸（面外用 t，面内用 w）"
            )
        elif rt_on:
            self.geometry_need_info.set("RT 电阻率需要 t、w、Lxx")
        else:
            self.geometry_need_info.set("")

        for widget in (
            self.no_extra_params_frame,
            self.geometry_section,
            self.hall_section,
            self.mr_section,
            self.sigma_hint_frame,
        ):
            if widget.winfo_manager():
                widget.pack_forget()

        if not needs_geometry:
            self.no_extra_params_frame.pack(fill="x", pady=(2, 0))
        else:
            self.geometry_section.pack(fill="x", pady=(2, 8))
            if hall_on:
                self.hall_section.pack(fill="x", pady=(4, 4))
            if mr_on:
                self.mr_section.pack(fill="x", pady=(4, 4))
            if hall_on and mr_on:
                self.sigma_hint_frame.pack(fill="x", pady=(4, 0))

        if not self.data:
            self.electrical_next_step.set("下一步：在下方选择电学 DAT 文件")
        elif needs_geometry and not geo_ready:
            self.electrical_next_step.set(
                "下一步：请补全共用构型与尺寸"
                if geometry
                else "下一步：请设置共用构型与尺寸"
            )
        elif hall_on and not hall_ready:
            self.electrical_next_step.set("下一步：请配置并保存 Hall 参数")
        elif mr_on and not mr_ready:
            self.electrical_next_step.set("下一步：请配置并保存 MR 参数")
        else:
            self.electrical_next_step.set("准备就绪：可点击下方「导入并处理电学数据」")

    def get_sample(self):
        if not self.formula.get().strip() and not self.mass.get().strip():
            raise ValueError("请填写化学式和质量，用于归一化计算。")
        result = calculate_sample(self.formula.get(), self.mass.get(), self.unit.get())
        self.sample_info.set(
            f"M = {result.molar_mass:.8g} g/mol    ·    m = {result.mass_g:.8g} g    ·    n = {result.moles:.8g} mol"
        )
        possible = candidates(result)
        self.magnetic_box.configure(values=list(possible))
        if not self.magnetic.get().strip() and len(possible) == 1:
            self.magnetic.set(next(iter(possible)))
        self.show_magnetic()
        return result

    def is_thermal(self):
        return self.mode.get() == "热学数据处理"

    def is_electrical(self):
        return self.mode.get() == "电学数据处理"

    def change_mode(self, *_):
        if self.task is not None:
            self.mode.set(
                "热学数据处理"
                if self.page_title.get() == "热学分析"
                else "电学数据处理"
                if self.page_title.get() == "电学分析"
                else "磁学 MH / MT"
            )
            return
        self.page_title.set(
            "热学分析"
            if self.is_thermal()
            else "电学分析"
            if self.is_electrical()
            else "磁学分析"
        )
        self.sample_frame.pack_forget()
        self.plot_frame.pack_forget()
        self.electrical_frame.pack_forget()
        self.thermal_panel.frame.pack_forget()
        if self.is_thermal():
            self.thermal_panel.frame.pack(fill="x", before=self.data_card)
            self.import_button.configure(text="导入并计算热学数据")
            self.formula_hint.set(
                "配对主文件与 raw data；先检查背景区间与坏点，再计算 Seebeck / Nernst / 热导率。"
            )
        elif self.is_electrical():
            self.electrical_frame.pack(fill="x", before=self.data_card)
            self.import_button.configure(text="导入并处理电学数据")
            self.formula_hint.set(
                "RT：温度＋Ch1；各温度扫场：Field＋Ch1＋Ch2。可先人工去除坏点，再设置 Hall / MR。\n同时启用 Hall 和 MR 后，可勾选相应构型的电阻率假设以计算电导率。"
            )
        else:
            self.sample_frame.pack(fill="x", before=self.data_card)
            self.plot_frame.pack(fill="x", pady=(12, 0), before=self.data_card)
            self.import_button.configure(text="导入并计算所选磁学数据")
            self.formula_hint.set("MH：每组 6 列，空 1 列；MT：每组 8 列，空 1 列。")
        self.load([])

    def get_electrical_settings(self):
        return ElectricalSettings(
            zero_field_oe=float(self.zero_field.get()),
            temperature_tolerance_k=float(self.temp_tolerance.get()),
        )

    def configure_geometry(self):
        if self.task is not None:
            return
        from .geometry_gui import GeometryDialog

        initial = self.electrical_geometry or ("out_of_plane", "", "", "")
        rt_on = self.rt_enabled.get()
        mr_on = self.mr_enabled.get()
        hall_on = self.hall_enabled.get()
        longitudinal = mr_on or rt_on
        dialog = GeometryDialog(
            self.root,
            *initial,
            is_mr=mr_on,
            is_rt=rt_on,
            shared=longitudinal and hall_on,
        )
        self.root.wait_window(dialog.window)
        if dialog.result is None:
            return
        if self.electrical_geometry is None or self.electrical_geometry[0] != dialog.result[0]:
            self.assume_equal_resistivity.set(False)
        self.electrical_geometry = dialog.result
        mode, t, w, length = dialog.result
        parts = ["面内" if mode == "in_plane" else "面外"]
        if str(t).strip():
            parts.append(f"t={t} mm")
        if str(w).strip():
            parts.append(f"w={w} mm")
        if str(length).strip():
            parts.append(f"Lxx={length} mm")
        self.geometry_info.set(" · ".join(parts))
        for name in ("hall_job", "mr_job"):
            job = getattr(self, name)
            if job is not None:
                changes = dict(
                    geometry_mode=mode,
                    thickness_mm=float(t or 0),
                    width_mm=float(w or 0),
                )
                if name == "mr_job":
                    changes["length_mm"] = float(length or 0)
                setattr(
                    self,
                    name,
                    replace(
                        job,
                        settings={
                            key: replace(value, **changes)
                            for key, value in job.settings.items()
                        },
                    ),
                )
        self.status.set(
            "共用尺寸已更新，Hall / MR 已保存参数同步使用新尺寸；重新预览可查看结果。"
        )

        self.refresh_readiness()

    def configure_hall(self):
        self.configure_electrical_analysis("Hall")

    def configure_mr(self):
        self.configure_electrical_analysis("MR")

    def configure_cleaning(self):
        if self.task is not None:
            return
        try:
            from .cleaning_gui import CleaningDialog

            require_review(
                self.data,
                preprocess(self.data, self.get_electrical_settings()),
                self.selection,
                kinds=self._active_electrical_kinds(),
            )

            dialog = CleaningDialog(
                self.root,
                self.data,
                self.get_electrical_settings(),
                self.cleaning,
                preferred_channel=self._active_electrical_channels()[0],
            )
            self.root.wait_window(dialog.window)
            if dialog.result is not None:
                before = self.cleaning.excluded if self.cleaning else {}
                changed = before != dialog.result.excluded
                self.cleaning = dialog.result
                count = len(dialog.result.excluded)
                self.cleaning_info.set(f"已人工剔除 {count} 个电阻值；原始数据保留")
                if changed:
                    self.hall_job = self.mr_job = None
                    self.status.set(
                        f"人工剔除已应用：{count} 个电阻值。请重新打开 Hall / MR 参数并保存，预览将使用清理后的数据。"
                    )
        except Exception as exc:
            messagebox.showerror("人工去除坏点", str(exc))

    def configure_selection(self):
        if self.task is not None:
            return
        try:
            from .cleaning import data_signatures
            from .selection import segment_key
            from .selection_gui import SelectionDialog

            plan = preprocess(self.data, self.get_electrical_settings())
            previous = self.selection
            if previous:
                all_keys = {
                    segment_key(s)
                    for s in plan.segments
                    if s.kind != "Unassigned"
                }
                if (
                    previous.signatures != data_signatures(self.data)
                    or previous.settings != plan.settings
                    or not set(previous.decisions).issubset(all_keys)
                ):
                    previous = None
            dialog = SelectionDialog(
                self.root,
                plan,
                previous,
                kinds=self._active_electrical_kinds(),
                channels=self._active_electrical_channels(),
            )
            self.root.wait_window(dialog.window)
            if dialog.result is not None and dialog.result != self.selection:
                self.selection = dialog.result
                self._rt_segments_cache = None
                self.hall_job = self.mr_job = None
                self.status.set(
                    "分段选择已保存；请重新检查并保存 Hall / MR 参数。原始数据仍完整保留。"
                )
        except Exception as exc:
            messagebox.showerror("多文件 / 重复段审核", str(exc))

    def configure_magnetic_cleaning(self):
        if self.task is not None:
            return
        try:
            from .cleaning_gui import CleaningDialog

            dialog = CleaningDialog(
                self.root, self.data, previous=self.magnetic_cleaning, magnetic=True
            )
            self.root.wait_window(dialog.window)
            if dialog.result is not None:
                self.magnetic_cleaning = (
                    dialog.result if dialog.result.excluded else None
                )
                count = len(dialog.result.excluded)
                self.magnetic_cleaning_info.set(
                    f"已人工剔除 {count} 个磁矩值；原始数据保留"
                )
                self.status.set(
                    "人工选点已应用，将用于 MH / MT 计算与绘图；可再次打开恢复。"
                )
        except Exception as exc:
            messagebox.showerror("磁学人工去除坏点", str(exc))

    def configure_electrical_analysis(self, kind):
        if self.task is not None:
            return
        try:
            from .electrical_origin import selected_kinds
            from .hall_gui import HallDialog, MRDialog

            kinds = selected_kinds(
                rt=self.rt_enabled.get(),
                hall=(kind == "Hall") or self.hall_enabled.get(),
                mr=(kind == "MR") or self.mr_enabled.get(),
            )
            plan = preprocess(
                apply_cleaning(self.data, self.cleaning), self.get_electrical_settings()
            )
            plan = require_review(self.data, plan, self.selection, kinds=kinds)
            job_attr = "mr_job" if kind == "MR" else "hall_job"
            enabled = self.mr_enabled if kind == "MR" else self.hall_enabled
            dialog_type = MRDialog if kind == "MR" else HallDialog
            dialog_kwargs = {"geometry": self.electrical_geometry}
            if kind == "Hall":
                dialog_kwargs["ahe_enabled"] = self.ane_enabled.get()
            dialog = dialog_type(
                self.root,
                plan,
                getattr(self, job_attr),
                **dialog_kwargs,
            )
            self.root.wait_window(dialog.window)
            if dialog.result:
                setattr(self, job_attr, dialog.result)
                enabled.set(True)
                self.status.set(f"{kind} 参数已保存；点击导入生成各温度 {kind} sheet。")
        except Exception as exc:
            messagebox.showerror(f"{kind} 设置", str(exc))

    def reset_magnetic(self, *_):
        self.magnetic.set("")
        self.magnetic_box.configure(values=[])
        self.sample_info.set("化学式已更改，请重新计算 mol。")

    def show_magnetic(self, *_):
        try:
            sample = calculate_sample(
                self.formula.get(), self.mass.get() or "1", self.unit.get()
            )
            possible = candidates(sample)
            text = "候选：" + (
                "；".join(f"{k} × {v:g}" for k, v in possible.items()) or "无"
            )
            if self.magnetic.get().strip():
                selection = select_magnetic(sample, self.magnetic.get())
                text += f"。当前每分子式磁性原子数 = {selection.count:g}"
            else:
                text += "。请选择实际磁性元素（依据样品价态/自旋态）。"
            self.magnetic_info.set(text)
        except ValueError as exc:
            self.magnetic_info.set(str(exc))

    def calculate(self):
        try:
            if self.get_sample() is None:
                raise ValueError("请填写化学式和质量。")
        except ValueError as exc:
            messagebox.showerror("样品信息", str(exc))

    def get_plot_settings(self):
        plot_type = {"线图": "line", "点图": "point"}.get(self.plot_type.get())
        if plot_type is None:
            raise ValueError("请选择线图或点图。")
        return PlotSettings(plot_type=plot_type, line_width=self.line_width.get())

    def folder(self):
        if self.task is not None:
            return
        folder = filedialog.askdirectory(title="选择数据文件夹")
        if folder:
            if self.is_thermal():
                from .thermal import thermal_folder_files

                self._load_thermal_selection(thermal_folder_files, folder)
                return
            paths = (
                sorted(
                    p
                    for p in Path(folder).iterdir()
                    if p.is_file() and p.suffix.lower() == ".dat"
                )
                if self.is_electrical()
                else discover_all(Path(folder))
            )
            if self.is_electrical():
                if not paths:
                    messagebox.showinfo(
                        "没有数据文件", "此文件夹中没有 .dat 文件。", parent=self.root
                    )
                    return
                from .file_picker import FolderFileDialog

                dialog = FolderFileDialog(self.root, Path(folder), paths)
                self.root.wait_window(dialog.window)
                if dialog.result is None:
                    return
                paths = dialog.result
            self.load(paths)

    def _load_thermal_selection(self, resolve, selection):
        try:
            paths = resolve(selection)
        except (ValueError, OSError) as exc:
            self.status.set(str(exc))
            messagebox.showerror("热学文件选择失败", str(exc), parent=self.root)
            return
        self.load(paths)

    def files(self):
        if self.is_thermal():
            paths = filedialog.askopenfilenames(
                title="选择热学主文件及 raw data", filetypes=[("所有文件", "*.*")]
            )
            if paths:
                from .thermal import selected_thermal_files

                self._load_thermal_selection(selected_thermal_files, paths)
            return
        paths = filedialog.askopenfilenames(
            title="选择 DAT 文件（可多选）",
            filetypes=[("DAT 数据", "*.dat"), ("所有文件", "*.*")],
        )
        if paths:
            self.load([Path(p) for p in paths if Path(p).suffix.lower() == ".dat"])

    def change_magnetic_selection(self, *_):
        if self.task is None and not (self.is_thermal() or self.is_electrical()):
            self.load(self.magnetic_paths, keep_magnetic_marks=True)

    def load(self, paths, *, keep_magnetic_marks=False):
        if self.task is not None:
            return
        if keep_magnetic_marks and self.magnetic_cleaning:
            plan = self.magnetic_cleaning
            for (source, row, channel), reason in plan.excluded.items():
                key = (self.data[source].path, plan.signatures[source])
                self.magnetic_marks.setdefault(key, {})[row, channel] = reason
        if not keep_magnetic_marks:
            self.magnetic_marks.clear()
        self.magnetic_paths = list(paths) if not (self.is_thermal() or self.is_electrical()) else []
        self.magnetic_cleaning = None
        self.magnetic_cleaning_info.set("未人工剔除；原始数据完整保留")
        self.assume_equal_resistivity.set(False)
        self.electrical_geometry = None
        self._rt_segments_cache = None
        self.geometry_info.set("共用尺寸未设置（RT / Hall / MR 共用）")
        self.data = []
        self.hall_job = None
        self.mr_job = None
        self.cleaning = None
        self.selection = None
        self.cleaning_info.set("未剔除坏点；RT 输出温度＋Ch1")
        self.table.delete(*self.table.get_children())
        self.file_count.set("0 个文件")
        self.empty_state.place(relx=0.5, rely=0.58, anchor="center")
        self.import_button.configure(state="disabled")
        try:
            from .thermal import load_thermal, thermal_name

            self.data = (
                load_thermal(paths)
                if self.is_thermal()
                else load_electrical(paths)
                if self.is_electrical()
                else load_all(self.magnetic_paths, self.selected_magnetic_kinds())
            )
            if self.is_electrical():
                from .marked_dat import marked_plan

                self.cleaning = marked_plan(self.data)
                self.cleaning_info.set(
                    f"已从 DAT 恢复 {len(self.cleaning.excluded)} 个坏点标记；原始数值保留"
                )
        except Exception as exc:
            self.status.set("检查失败，未导入任何文件。请修正后重新选择。")
            messagebox.showerror("数据检查失败", str(exc), parent=self.root)
            return
        self.file_count.set(f"{len(self.data)} 个文件")
        if self.data:
            self.empty_state.place_forget()
        for index, item in enumerate(self.data):
            if self.is_thermal():
                condition = (
                    f"样品 {item.temperature:.1f} K"
                    if thermal_name(item.path)["heater"]
                    else "热学原始数据"
                )
            elif self.is_electrical():
                condition = "电学原始数据"
            elif measurement_kind(item.path) == "MT":
                condition = mt_info(item.path).name
            else:
                condition = f"MH / {item.temperature:g}K"
            self.table.insert(
                "",
                "end",
                tags=("alternate",) if index % 2 else (),
                values=(
                    item.path.name,
                    condition,
                    len(item.rows),
                    len(item.headers),
                    item.encoding,
                ),
            )
        if self.is_thermal():
            self.thermal_panel.reset()
            self.status.set(
                f"已读取 {len(self.data) // 2} 组热学扫场，"
                f"共 {len({d.temperature for d in self.data})} 个温度点。请检查参数与坏点。"
            )
            if self.data:
                self.import_button.configure(state="normal")
            return
        if self.is_electrical():
            skipped = sum(item.skipped_timestamp_rows for item in self.data)
            note = f"，已跳过 {skipped} 行仅含时间戳的短记录" if skipped else ""
            self.status.set(
                f"已读取 {len(self.data)} 个电学文件，共 {sum(len(item.rows) for item in self.data)} 行"
                f"{note}。点击导入后按当前容差分段。"
            )
            if self.data:
                self.import_button.configure(state="normal")
            return
        mh_count = sum(measurement_kind(item.path) == "MH" for item in self.data)
        if self.magnetic_marks and self.data:
            from .cleaning import data_signatures
            from .magnetic_cleaning import MagneticCleaningPlan

            signatures = data_signatures(self.data)
            excluded = {}
            for i, item in enumerate(self.data):
                marks = self.magnetic_marks.pop((item.path, signatures[i]), {})
                excluded.update({(i, row, col): reason for (row, col), reason in marks.items()})
            if excluded:
                self.magnetic_cleaning = MagneticCleaningPlan(signatures, excluded)
                self.magnetic_cleaning_info.set(f"已人工剔除 {len(excluded)} 个磁矩值")
        if not self.selected_magnetic_kinds():
            self.status.set("请选择需要处理的 MH 或 MT。")
        elif self.data:
            self.status.set(f"本次处理 MH {mh_count} 个、MT {len(self.data) - mh_count} 个。")
        else:
            self.status.set("请选择与勾选项目相符的磁学文件。")
        if self.data:
            self.import_button.configure(state="normal")

    def selected_magnetic_kinds(self):
        return {kind for kind, enabled in self.magnetic_kinds.items() if enabled.get()}

    def close(self):
        if self.task is not None:
            messagebox.showinfo(
                "任务运行中", "正在处理数据，请等待任务结束后关闭。当前进度见窗口底部。"
            )
            return
        self.root.destroy()

    def import_data(self):
        if self.task is not None:
            return
        try:
            if self.is_thermal():
                settings = self.thermal_panel.job()
                from .thermal import process_thermal

                process_thermal(
                    self.data,
                    replace(settings.settings, span=0),
                    settings.cleaning,
                    per_temperature={
                        t: replace(s, span=0)
                        for t, s in settings.per_temperature.items()
                    },
                )
                sample = magnetic = None
            elif self.is_electrical():
                from .electrical_origin import (
                    _extract_rt_dimensions,
                    segment_output_columns,
                    validate_rt_plan,
                    validate_shared_geometry,
                )

                settings = self.get_electrical_settings()
                rt_on = self.rt_enabled.get()
                hall_on = self.hall_enabled.get()
                mr_on = self.mr_enabled.get()
                preprocess_only = not (rt_on or hall_on or mr_on)
                kinds = self._active_electrical_kinds()
                working_data = apply_cleaning(self.data, self.cleaning)
                raw_plan = preprocess(working_data, settings)
                plan = require_review(
                    self.data, raw_plan, self.selection, kinds=kinds
                )
                hall_include_single = (
                    self.hall_job.include_single
                    if self.hall_job is not None
                    else True
                )
                mr_include_single = (
                    self.mr_job.include_single
                    if self.mr_job is not None
                    else True
                )
                for seg in plan.segments:
                    segment_output_columns(
                        self.data[seg.source],
                        seg,
                        hall=hall_on,
                        mr=mr_on,
                        preprocess_only=preprocess_only,
                        hall_include_single=hall_include_single,
                        mr_include_single=mr_include_single,
                    )
                sample = magnetic = None
                self.status.set(
                    f"识别 {len(plan.temperatures)} 个扫场温度，待检查 {plan.unassigned_rows} 行。"
                )
                jobs = {}
                for kind, enabled, job in (
                    ("Hall", hall_on, self.hall_job),
                    ("MR", mr_on, self.mr_job),
                ):
                    if enabled:
                        if job is None or job.electrical != settings:
                            raise ValueError(
                                f"请先打开 {kind} 参数 / 各温度预览并保存设置；切割容差改变后需要重新保存。"
                            )
                        if kind == "Hall" and not self._hall_job_matches_ahe(job):
                            raise ValueError(
                                "AHE 开关状态已变更，请重新打开 Hall 参数 / 各温度预览并保存设置。"
                            )
                        job.validate(plan)
                        jobs[kind.lower()] = job
                if self.ane_enabled.get() and "hall" not in jobs:
                    raise ValueError("请先勾选并设置 Hall，再启用反常霍尔汇总 AHE。")
                if rt_on:
                    validate_rt_plan(working_data, plan)
                sigma_on = (
                    self.assume_equal_resistivity.get()
                    and "hall" in jobs
                    and "mr" in jobs
                )
                geometry = (
                    self.electrical_geometry
                    if (rt_on or hall_on or mr_on)
                    else None
                )
                validate_shared_geometry(
                    geometry,
                    rt_dimensions=(
                        _extract_rt_dimensions(geometry, jobs.get("mr")) if rt_on else None
                    ),
                    rt_active=rt_on,
                    has_rt_segments=any(seg.kind == "RT" for seg in plan.segments),
                    hall_job=jobs.get("hall"),
                    mr_job=jobs.get("mr"),
                    assume_equal_resistivity=sigma_on,
                )
                settings = ElectricalJob(
                    settings,
                    **jobs,
                    ane=self.ane_enabled.get() and "hall" in jobs,
                    assume_equal_resistivity=sigma_on,
                    geometry=geometry,
                    cleaning=self.cleaning,
                    selection=self.selection,
                    rt=rt_on,
                )
            else:
                if not self.data or not self.selected_magnetic_kinds():
                    raise ValueError("请选择要处理的磁学项目和对应文件。")
                sample = self.get_sample()
                magnetic = select_magnetic(sample, self.magnetic.get())
                from .magnetic_cleaning import MagneticJob

                if self.magnetic_cleaning:
                    self.magnetic_cleaning.validate(self.data)
                settings = MagneticJob(self.get_plot_settings(), self.magnetic_cleaning)
            self.task, self.events = start_import(
                list(self.data), sample, magnetic, settings
            )
        except Exception as exc:
            messagebox.showerror("启动失败", str(exc))
            return
        self.task_result = None
        self.last_progress = "后台任务已启动"
        for option in self.magnetic_options:
            option.state(["disabled"])
        self.progress_time = time.monotonic()
        self.import_button.configure(state="disabled")
        self.mode_box.configure(state="disabled")
        self.status.set(self.last_progress)
        self.root.after(100, self.poll_task)

    def callback_error(self, exc_type, exc, tb):
        from tkinter.messagebox import showerror

        from .diagnostics import record_error

        record_error("界面异常", str(exc), exc.with_traceback(tb))
        showerror("界面异常", f"{exc}\n\n可在左侧导出报错日志。", parent=self.root)

    def export_errors(self):
        destination = save_export(
            self.root, export_report, title="导出报错日志",
            initialfile=f"Auto-Origin-报错日志-{datetime.now():%Y%m%d-%H%M%S}.zip",
            suffix=".zip", filetypes=[("ZIP 压缩包", "*.zip")],
        )
        if destination:
            messagebox.showinfo("报错日志已导出", f"可将此文件发回排查：\n{destination}", parent=self.root)

    def poll_task(self):
        try:
            while self.events.poll():
                kind, payload = self.events.recv()
                if kind == "progress":
                    self.last_progress = payload
                    self.progress_time = time.monotonic()
                    self.status.set(payload)
                else:
                    self.task_result = (kind, payload)
        except (EOFError, BrokenPipeError):
            pass
        if self.task.is_alive():
            elapsed = int(time.monotonic() - self.progress_time)
            if elapsed >= 30:
                self.status.set(
                    f"{self.last_progress}（等待 {elapsed} 秒；请检查 Origin 是否有弹窗）"
                )
            self.root.after(100, self.poll_task)
            return
        # Drain any final event sent immediately before process exit.
        try:
            while self.events.poll():
                kind, payload = self.events.recv()
                if kind != "progress":
                    self.task_result = (kind, payload)
        except (EOFError, BrokenPipeError):
            pass
        exitcode = self.task.exitcode
        self.task.join(timeout=0)
        self.task.close()
        self.task = None
        self.events.close()
        self.import_button.configure(state="normal" if self.data else "disabled")
        if hasattr(self, "mode_box"):
            self.mode_box.configure(state="readonly")
        for option in getattr(self, "magnetic_options", ()):
            option.state(["!disabled"])
        result = self.task_result
        if result and result[0] == "done" and exitcode == 0:
            results = result[1]
            folder = next(iter(results.values())).folder
            electrical = results.get("电学数据处理")
            self.status.set(
                f"完成：{len(electrical.split_books)} 个分段 book、{len(electrical.hall_sheets)} 个 Hall sheet、{len(electrical.mr_sheets)} 个 MR sheet、{len(electrical.transport_graphs)} 张输运图{'、RT 图' if electrical.rt_graph else ''}{'、AHE 反常霍尔汇总与图页' if electrical.ane_book else ''}，人工剔除 {electrical.excluded_points} 个电阻值，待检查 {electrical.unassigned_rows} 行；位于 {folder}。Origin 连接已释放。"
                if electrical
                else f"完成：{'、'.join(results)} 计算表及图形位于 {folder}。Origin 连接已释放。"
            )
        else:
            self.status.set(f"任务未完成，最后阶段：{self.last_progress}")
            detail = str(result[1]) if result else f"后台进程退出（{exitcode}）。"
            messagebox.showerror(
                "导入失败",
                f"{detail}\n最后阶段：{self.last_progress}\n可在左侧点击“导出报错日志”。",
            )


def main():
    enable_high_dpi()
    root = tk.Tk()
    App(root)
    root.mainloop()
