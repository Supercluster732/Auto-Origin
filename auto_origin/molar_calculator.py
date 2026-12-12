# -*- coding: utf-8 -*-
"""摩尔质量计算器（H 至 Bi）。

支持：
- 小数下标：C0.5H1.5、Ba0.5Sr0.5TiO3
- 括号：Ca(OH)2、Fe2(SO4)3、(NH4)0.5H2PO4
- 方括号：K4[Fe(CN)6]
- 结晶水/加合物：CuSO4*5H2O、CuSO4·5H2O

说明：
- 英文句点 . 用于小数下标；结晶水建议使用 *，例如 CuSO4*5H2O。
- 元素符号必须严格按照大小写输入，例如 CO 表示一氧化碳，Co 表示钴。
- 元素表使用 mass.txt 中按周期表顺序记录的 H 到 Bi 精确原子量。
"""

import tkinter as tk
from collections import defaultdict
from math import isfinite
from tkinter import ttk

from periodictable import elements

from . import dialogs as messagebox
from .atomic_masses import atomic_masses

ATOMIC_MASS = {
    elements[number].symbol: float(mass) for number, mass in atomic_masses().items()
}

OPEN_BRACKETS = "(["
CLOSE_BRACKETS = ")]"
BRACKET_PAIRS = {")": "(", "]": "["}
FORMULA_SEPARATORS = ("·", "*")


def read_number(text, index):
    """读取整数或小数；没有数字时默认是 1。"""
    start = index
    has_decimal_point = False

    while index < len(text):
        char = text[index]
        if char.isdigit():
            index += 1
        elif char == "." and not has_decimal_point:
            has_decimal_point = True
            index += 1
        else:
            break

    if start == index:
        return 1.0, index

    number_text = text[start:index]
    if number_text in (".", ""):
        raise ValueError("小数格式错误")

    value = float(number_text)
    if not isfinite(value) or value <= 0:
        raise ValueError("元素个数或系数必须大于 0")

    return value, index


def merge_counts(target, source, multiplier=1.0):
    for element, count in source.items():
        target[element] += count * multiplier


def parse_formula_part(formula):
    """解析没有结晶水分隔符的一段分子式。"""
    if not formula:
        raise ValueError("分子式片段不能为空")

    stack = [(None, defaultdict(float))]
    index = 0

    while index < len(formula):
        char = formula[index]

        if char in OPEN_BRACKETS:
            stack.append((char, defaultdict(float)))
            index += 1
        elif char in CLOSE_BRACKETS:
            if len(stack) == 1:
                raise ValueError(f"右括号多余: {char}")

            open_bracket, group = stack.pop()
            if BRACKET_PAIRS[char] != open_bracket:
                raise ValueError(f"括号不匹配: {open_bracket}{char}")

            if not group:
                raise ValueError("括号中缺少元素")
            multiplier, index = read_number(formula, index + 1)
            merge_counts(stack[-1][1], group, multiplier)
        elif char.isupper():
            start = index
            index += 1
            while index < len(formula) and formula[index].islower():
                index += 1

            element = formula[start:index]
            if element not in ATOMIC_MASS:
                raise ValueError(f"不在 H 至 Bi 质量表中的元素: {element}")

            count, index = read_number(formula, index)
            stack[-1][1][element] += count
        elif char.isspace():
            index += 1
        else:
            raise ValueError(f"无法识别的字符: {char}")

    if len(stack) != 1:
        raise ValueError("左括号未闭合")

    return dict(stack[0][1])


def split_formula(formula):
    """按结晶水/加合物分隔符切分，例如 CuSO4*5H2O。"""
    parts = []
    start = 0
    for index, char in enumerate(formula):
        if char in FORMULA_SEPARATORS:
            parts.append(formula[start:index])
            start = index + 1
    parts.append(formula[start:])
    return parts


def parse_formula(formula):
    formula = formula.strip()
    if not formula:
        raise ValueError("分子式不能为空")

    total_counts = defaultdict(float)
    for part in split_formula(formula):
        part = part.strip()
        coefficient, index = read_number(part, 0)
        counts = parse_formula_part(part[index:])
        merge_counts(total_counts, counts, coefficient)

    return dict(total_counts)


def format_count(value):
    if value.is_integer():
        return str(int(value))
    return f"{value:.8f}".rstrip("0").rstrip(".")


def calculate_masses_from_counts(element_counts, total_mass):
    molecular_mass = sum(
        ATOMIC_MASS[element] * count for element, count in element_counts.items()
    )

    if not isfinite(molecular_mass) or molecular_mass <= 0:
        raise ValueError("化学式质量超出计算范围")
    if not isfinite(total_mass) or total_mass < 0:
        raise ValueError("总重量必须是有限的非负数")

    result = []
    for element in element_counts:
        count = element_counts[element]
        atomic_mass = ATOMIC_MASS[element]
        element_relative_mass = atomic_mass * count
        mass_fraction = element_relative_mass / molecular_mass
        result.append(
            {
                "element": element,
                "count": count,
                "atomic_mass": atomic_mass,
                "relative_mass": element_relative_mass,
                "mass_fraction": mass_fraction,
                "needed_mass": total_mass * mass_fraction,
            }
        )

    return molecular_mass, result


def calculate_element_masses(formula, total_mass):
    element_counts = parse_formula(formula)
    return calculate_masses_from_counts(element_counts, total_mass)


def calculate_masses_from_known_element(formula, known_element, known_element_mass):
    element_counts = parse_formula(formula)
    if not known_element:
        raise ValueError("请选择已知质量的元素")
    if not isfinite(known_element_mass) or known_element_mass < 0:
        raise ValueError("元素质量必须是有限的非负数")

    if known_element not in element_counts:
        raise ValueError(f"分子式中不包含元素: {known_element}")

    molecular_mass = sum(
        ATOMIC_MASS[element] * count for element, count in element_counts.items()
    )
    known_relative_mass = ATOMIC_MASS[known_element] * element_counts[known_element]
    known_fraction = known_relative_mass / molecular_mass
    total_mass = known_element_mass / known_fraction
    _, rows = calculate_masses_from_counts(element_counts, total_mass)

    return total_mass, molecular_mass, rows


class MolecularMassApp:
    def __init__(self, root):
        self.root = root
        self.root.title("摩尔质量计算器（H 至 Bi）")
        self.root.geometry("980x640")
        self.root.minsize(
            min(900, root.winfo_screenwidth()), min(560, root.winfo_screenheight())
        )

        self.formula_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="total")
        self.total_mass_var = tk.StringVar()
        self.known_element_var = tk.StringVar()
        self.known_mass_var = tk.StringVar()
        self.summary_var = tk.StringVar(
            value="请输入分子式，选择计算模式，然后点击计算。"
        )

        self.build_layout()

    def build_layout(self):
        main = ttk.Frame(self.root, padding=18)
        main.pack(fill=tk.BOTH, expand=True)

        title = ttk.Label(main, text="摩尔质量计算器（H 至 Bi）", style="Title.TLabel")
        title.pack(anchor=tk.W)

        hint = ttk.Label(
            main,
            text="支持小数下标、括号、方括号和结晶水。元素符号必须严格区分大小写，例如 CO 是一氧化碳，Co 是钴。",
            style="Muted.TLabel",
        )
        hint.pack(anchor=tk.W, pady=(4, 16))

        form = ttk.Frame(main)
        form.pack(fill=tk.X)
        form.columnconfigure(1, weight=1)
        form.columnconfigure(5, weight=1)

        ttk.Label(form, text="分子式").grid(row=0, column=0, sticky=tk.W, padx=(0, 8))
        formula_entry = ttk.Entry(
            form, textvariable=self.formula_var, font=("Consolas", 12)
        )
        formula_entry.grid(row=0, column=1, columnspan=4, sticky=tk.EW, padx=(0, 8))
        formula_entry.bind("<Return>", lambda _event: self.calculate())
        formula_entry.bind(
            "<FocusOut>", lambda _event: self.refresh_element_options(show_error=False)
        )
        ttk.Button(form, text="读取元素", command=self.refresh_element_options).grid(
            row=0, column=5, sticky=tk.E
        )

        ttk.Label(form, text="计算模式").grid(
            row=1, column=0, sticky=tk.W, padx=(0, 8), pady=(10, 0)
        )
        ttk.Radiobutton(
            form,
            text="按总重量计算",
            variable=self.mode_var,
            value="total",
            command=self.update_mode_controls,
        ).grid(row=1, column=1, sticky=tk.W, pady=(10, 0))
        ttk.Radiobutton(
            form,
            text="按已知元素质量计算",
            variable=self.mode_var,
            value="element",
            command=self.update_mode_controls,
        ).grid(row=1, column=2, columnspan=2, sticky=tk.W, pady=(10, 0))

        ttk.Label(form, text="总重量/g").grid(
            row=2, column=0, sticky=tk.W, padx=(0, 8), pady=(8, 0)
        )
        self.total_mass_entry = ttk.Entry(
            form, textvariable=self.total_mass_var, font=("Consolas", 12)
        )
        self.total_mass_entry.grid(
            row=2, column=1, sticky=tk.EW, padx=(0, 18), pady=(8, 0)
        )
        self.total_mass_entry.bind("<Return>", lambda _event: self.calculate())

        ttk.Label(form, text="已知元素").grid(
            row=2, column=2, sticky=tk.W, padx=(0, 8), pady=(8, 0)
        )
        self.known_element_combo = ttk.Combobox(
            form,
            textvariable=self.known_element_var,
            state="readonly",
            width=10,
            values=(),
        )
        self.known_element_combo.grid(
            row=2, column=3, sticky=tk.W, padx=(0, 18), pady=(8, 0)
        )

        ttk.Label(form, text="元素质量/g").grid(
            row=2, column=4, sticky=tk.W, padx=(0, 8), pady=(8, 0)
        )
        self.known_mass_entry = ttk.Entry(
            form, textvariable=self.known_mass_var, font=("Consolas", 12)
        )
        self.known_mass_entry.grid(row=2, column=5, sticky=tk.EW, pady=(8, 0))
        self.known_mass_entry.bind("<Return>", lambda _event: self.calculate())

        examples = ttk.Frame(main)
        examples.pack(fill=tk.X, pady=(12, 8))
        ttk.Label(examples, text="示例").pack(side=tk.LEFT, padx=(0, 8))
        for formula in (
            "H2O",
            "C0.5H1.5",
            "Ba0.5Sr0.5TiO3",
            "Ca(OH)2",
            "Fe2(SO4)3",
            "CuSO4*5H2O",
        ):
            ttk.Button(
                examples,
                text=formula,
                command=lambda value=formula: self.use_example(value),
            ).pack(side=tk.LEFT, padx=(0, 6))

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(8, 14))
        ttk.Button(actions, text="计算", command=self.calculate).pack(side=tk.LEFT)
        ttk.Button(actions, text="清空", command=self.clear).pack(
            side=tk.LEFT, padx=(8, 0)
        )
        ttk.Button(actions, text="复制结果", command=self.copy_result).pack(
            side=tk.LEFT, padx=(8, 0)
        )

        summary = ttk.Label(main, textvariable=self.summary_var, style="Muted.TLabel")
        summary.pack(anchor=tk.W, pady=(0, 8))

        table_frame = ttk.Frame(main)
        table_frame.pack(fill=tk.BOTH, expand=True)

        columns = (
            "element",
            "count",
            "atomic_mass",
            "relative_mass",
            "fraction",
            "needed_mass",
        )
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings")
        self.table.heading("element", text="元素")
        self.table.heading("count", text="个数")
        self.table.heading("atomic_mass", text="相对原子质量")
        self.table.heading("relative_mass", text="元素相对质量")
        self.table.heading("fraction", text="质量分数")
        self.table.heading("needed_mass", text="所需质量/g")

        self.table.column("element", width=80, anchor=tk.CENTER)
        self.table.column("count", width=110, anchor=tk.E)
        self.table.column("atomic_mass", width=150, anchor=tk.E)
        self.table.column("relative_mass", width=150, anchor=tk.E)
        self.table.column("fraction", width=120, anchor=tk.E)
        self.table.column("needed_mass", width=150, anchor=tk.E)

        scrollbar = ttk.Scrollbar(
            table_frame, orient=tk.VERTICAL, command=self.table.yview
        )
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.update_mode_controls()
        formula_entry.focus_set()

    def update_mode_controls(self):
        if self.mode_var.get() == "total":
            self.total_mass_entry.configure(state=tk.NORMAL)
            self.known_element_combo.configure(state=tk.DISABLED)
            self.known_mass_entry.configure(state=tk.DISABLED)
        else:
            self.total_mass_entry.configure(state=tk.DISABLED)
            self.known_element_combo.configure(state="readonly")
            self.known_mass_entry.configure(state=tk.NORMAL)
            self.refresh_element_options(show_error=False)

    def refresh_element_options(self, show_error=True):
        formula = self.formula_var.get().strip()
        try:
            element_counts = parse_formula(formula)
        except ValueError as error:
            self.known_element_combo.configure(values=())
            self.known_element_var.set("")
            if show_error:
                messagebox.showerror("输入错误", str(error), parent=self.root)
                self.summary_var.set(f"输入错误: {error}")
            return False

        elements = tuple(element_counts.keys())
        self.known_element_combo.configure(values=elements)
        if self.known_element_var.get() not in elements:
            self.known_element_var.set(elements[0])
        self.summary_var.set(f"已读取元素: {'、'.join(elements)}")
        return True

    def use_example(self, formula):
        self.formula_var.set(formula)
        self.refresh_element_options(show_error=False)
        if self.mode_var.get() == "total" and self.total_mass_var.get().strip():
            self.calculate()
        elif self.mode_var.get() == "element" and self.known_mass_var.get().strip():
            self.calculate()

    def clear(self):
        self.formula_var.set("")
        self.total_mass_var.set("")
        self.known_element_var.set("")
        self.known_mass_var.set("")
        self.known_element_combo.configure(values=())
        self.summary_var.set("已清空。")
        self.clear_table()

    def clear_table(self):
        for item in self.table.get_children():
            self.table.delete(item)

    def show_input_error(self, error):
        messagebox.showerror("输入错误", str(error), parent=self.root)
        self.summary_var.set(f"输入错误: {error}")

    def calculate(self):
        if self.mode_var.get() == "element":
            self.calculate_from_known_element()
        else:
            self.calculate_from_total_mass()

    def calculate_from_total_mass(self):
        formula = self.formula_var.get().strip()
        total_mass_text = self.total_mass_var.get().strip()

        try:
            total_mass = float(total_mass_text)
        except ValueError:
            self.show_input_error("总重量必须是数字")
            return

        try:
            if total_mass < 0:
                raise ValueError("总重量不能为负数")

            molecular_mass, rows = calculate_element_masses(formula, total_mass)
        except ValueError as error:
            self.show_input_error(error)
            return

        self.refresh_element_options(show_error=False)
        self.show_result_rows(molecular_mass, rows)
        self.summary_var.set(
            f"分子式: {formula}    输入总重量: {total_mass:.8f} g    摩尔质量: {molecular_mass:.8f} g/mol"
        )

    def calculate_from_known_element(self):
        formula = self.formula_var.get().strip()
        known_element = self.known_element_var.get().strip()
        known_mass_text = self.known_mass_var.get().strip()

        try:
            known_mass = float(known_mass_text)
        except ValueError:
            self.show_input_error("元素质量必须是数字")
            return

        if not known_element:
            self.refresh_element_options(show_error=False)
            known_element = self.known_element_var.get().strip()

        try:
            total_mass, molecular_mass, rows = calculate_masses_from_known_element(
                formula,
                known_element,
                known_mass,
            )
        except ValueError as error:
            self.show_input_error(error)
            return

        self.refresh_element_options(show_error=False)
        self.show_result_rows(molecular_mass, rows)
        self.summary_var.set(
            f"分子式: {formula}    已知 {known_element}: {known_mass:.8f} g    "
            f"推算总重量: {total_mass:.8f} g    摩尔质量: {molecular_mass:.8f} g/mol"
        )

    def show_result_rows(self, molecular_mass, rows):
        self.clear_table()
        total_needed_mass = 0.0
        for row in rows:
            total_needed_mass += row["needed_mass"]
            self.table.insert(
                "",
                tk.END,
                values=(
                    row["element"],
                    format_count(row["count"]),
                    f"{row['atomic_mass']:.8f}",
                    f"{row['relative_mass']:.8f}",
                    f"{row['mass_fraction'] * 100:.8f}%",
                    f"{row['needed_mass']:.8f}",
                ),
            )

        self.table.insert(
            "",
            tk.END,
            values=(
                "合计",
                "",
                "",
                f"{molecular_mass:.8f}",
                "100.00000000%",
                f"{total_needed_mass:.8f}",
            ),
        )

    def copy_result(self):
        rows = []
        for item in self.table.get_children():
            values = self.table.item(item, "values")
            element = values[0]
            needed_mass = values[5]
            if element != "合计":
                rows.append(f"{element}：{needed_mass}g")

        if not rows:
            messagebox.showinfo(
                "复制结果", "当前没有可复制的计算结果。", parent=self.root
            )
            return

        text = "\n".join(rows)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.summary_var.set("结果已复制到剪贴板。")
