from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .batch import group_measurements
from .cleaning import apply_cleaning
from .core import Measurement, Sample
from .labels import summary_labels
from .magnetism import (
    MagneticSelection,
    calculate_columns,
    select_magnetic,
    validate_temperatures,
)
from .mt import calculate_mt_columns, mt_info, sort_mt
from .plotting import PlotSettings, plot_summary
from .session import attach_origin, release_origin_after_task


@dataclass
class ImportResult:
    folder: str
    raw_books: list[str]
    summary_book: str
    figure: str


def column_letter(index: int) -> str:
    result = ""
    index += 1
    while index:
        index, digit = divmod(index - 1, 26)
        result = chr(65 + digit) + result
    return result


@release_origin_after_task
def import_measurements(
    data: list[Measurement],
    sample: Sample | None = None,
    magnetic: MagneticSelection | None = None,
    mode: str = "MH",
    folder: str | None = None,
    plot_settings: PlotSettings | None = None,
    progress=None,
    calculation_data=None,
) -> ImportResult:
    """Run on the automation process main thread, with preflight before writes."""
    progress = progress or (lambda message: None)
    plot_settings = plot_settings or PlotSettings()
    if mode not in ("MH", "MT"):
        raise ValueError("模式必须为 MH 或 MT。")
    if not data:
        raise ValueError("请先选择并检查数据。")
    if sample is None:
        raise ValueError(f"生成 {mode} 计算表需要填写化学式和质量。")
    magnetic = select_magnetic(sample, ",".join(magnetic.elements) if magnetic else "")
    if mode == "MH":
        if any(re.match(r"^(ZFC|FC)[_\s-]", item.path.stem, re.I) for item in data):
            raise ValueError("检测到 FC/ZFC 数据，请切换至 MT 模式。")
        validate_temperatures(data)
        data = sorted(data, key=lambda item: item.temperature)
        blocks = [
            calculate_columns(
                (calculation_data or {}).get(item.path, item), sample, magnetic
            )
            for item in data
        ]
    else:
        data = sort_mt(data)
        blocks = [
            calculate_mt_columns(
                (calculation_data or {}).get(item.path, item), sample, magnetic
            )
            for item in data
        ]
    import originpro as op

    attach_origin(op)
    op.set_show(True)
    if folder is None:
        op.pe.cd(op.pe.root_folder().path)
        folder = op.pe.mkdir(f"{mode}_{datetime.now():%Y%m%d_%H%M%S}")
    if not folder:
        raise RuntimeError("Origin 创建文件夹失败。")
    op.pe.cd(folder)
    raw_books = []

    def new_book(label):
        book = op.new_book("w", lname=label)
        if book is None:
            raise RuntimeError("Origin 无法创建工作簿。")
        book.lname = label
        book.set_int("title", 1)
        book[0].name = "Data"
        return book

    try:
        for item in data:
            progress(f"{mode}：导入 {item.path.name}")
            book = new_book(
                f"M-H-{item.temperature:g}K"
                if mode == "MH"
                else mt_info(item.path).name
            )
            sheet = book[0]
            sheet.cols = len(item.headers)
            for col, header in enumerate(item.headers):
                match = re.fullmatch(r"(.*?)\s*\(([^()]*)\)", header)
                label, units = match.groups() if match else (header, "")
                axis = (
                    "X"
                    if header
                    == ("Magnetic Field (Oe)" if mode == "MH" else "Temperature (K)")
                    else "Y"
                    if header == "Moment (emu)"
                    else "N"
                )
                sheet.from_list(
                    col, item.column(col), lname=label.strip(), units=units, axis=axis
                )
                sheet.set_label(col, "", "C")
            raw_books.append(book.name)

        progress(f"{mode}：生成计算表")
        summary = new_book(mode)
        sheet = summary[0]
        sheet.name = mode
        width = 6 if mode == "MH" else 8
        sheet.cols = len(data) * (width + 1) - 1
        elements = "+".join(magnetic.elements)
        for index, (item, values) in enumerate(zip(data, blocks)):
            start = index * (width + 1)
            info = mt_info(item.path) if mode == "MT" else None
            labels, units, comments = summary_labels(
                mode,
                item.temperature,
                info.protocol if info else None,
                info.field_oe if info else None,
                elements,
                sample=sample,
            )
            for offset, column in enumerate(values):
                col = start + offset
                sheet.from_list(
                    col,
                    column,
                    lname=labels[offset],
                    units=units[offset],
                    axis="X" if offset < (2 if mode == "MH" else 1) else "Y",
                )
                sheet.set_label(col, comments[offset], "C")
            a, _, c, d, e, _ = [column_letter(start + j) for j in range(6)]
            formulas = [
                (1, f"col({a})/10000"),
                (3, f"col({c})/{sample.moles:.17g}"),
                (4, f"col({d})/{magnetic.count:.17g}"),
                (5, f"col({e})/5585"),
            ]
            if mode == "MT":
                a, b, c, d, e, _, _, _ = [column_letter(start + j) for j in range(8)]
                formulas = [
                    (2, f"col({b})/{sample.moles:.17g}"),
                    (3, f"col({c})/{magnetic.count:.17g}"),
                    (4, f"col({d})/{mt_info(item.path).field_oe:.17g}"),
                    (5, f"1/col({e})"),
                    (6, f"col({d})/5585"),
                    (7, f"col({e})*col({a})"),
                ]
            for offset, formula in formulas:
                sheet.set_formula(start + offset, formula)
            if index < len(data) - 1:
                sheet.from_list(start + width, [], axis="N")
                for kind in ("L", "U", "C"):
                    sheet.set_label(start + width, "", kind)
        progress(f"{mode}：创建分组图形")
        graph = plot_summary(
            sheet,
            mode,
            [
                f"{item.temperature:g}K" if mode == "MH" else mt_info(item.path).name
                for item in data
            ],
            elements,
            settings=plot_settings,
            progress=progress,
        )
        progress(f"{mode}：绘图完成")
        return ImportResult(folder, raw_books, summary.name, graph.name)
    except Exception as exc:
        raise RuntimeError(
            f"导入失败；文件夹 {folder} 已完成 {len(raw_books)}/{len(data)} 个原始数据工作簿。部分结果已保留，请检查后重试。原因：{exc}"
        ) from exc


@release_origin_after_task
def import_batch(
    data: list[Measurement],
    sample: Sample,
    magnetic: MagneticSelection,
    plot_settings: PlotSettings | None = None,
    progress=None,
    cleaning=None,
) -> dict[str, ImportResult]:
    progress = progress or (lambda message: None)
    progress("校验全部 MH / MT 数据")
    plot_settings = plot_settings or PlotSettings()
    groups = group_measurements(data)
    if cleaning is not None:
        from .magnetic_cleaning import MagneticCleaningPlan

        if not isinstance(cleaning, MagneticCleaningPlan):
            raise ValueError("磁学处理需要磁学人工剔除记录。")
    cleaned = {item.path: item for item in apply_cleaning(data, cleaning)}
    if not groups:
        raise ValueError("请先选择数据。")
    magnetic = select_magnetic(sample, ",".join(magnetic.elements))
    # Validate ALL calculations before creating anything, including mixed batches.
    for kind, items in groups.items():
        calculate = calculate_columns if kind == "MH" else calculate_mt_columns
        for item in items:
            calculate(cleaned[item.path], sample, magnetic)
    import originpro as op

    progress("连接 Origin")
    attach_origin(op)
    op.set_show(True)
    op.pe.cd(op.pe.root_folder().path)
    folder = op.pe.mkdir(f"Magnetism_{datetime.now():%Y%m%d_%H%M%S}")
    if not folder:
        raise RuntimeError("Origin 创建文件夹失败。")
    if cleaning and cleaning.excluded:
        progress(f"保存 {len(cleaning.excluded)} 个磁矩值的人工剔除记录")
        op.pe.cd(folder)
        audit = op.new_sheet("w", lname="磁学人工剔除记录")
        records = cleaning.to_document(data)["excluded"]
        for col, (label, values) in enumerate(
            [
                ("原始文件", [str(data[r["source"] - 1].path) for r in records]),
                ("原始数据行", [r["data_row"] for r in records]),
                ("原始磁矩 (emu)", [r["original_value"] for r in records]),
                ("人工原因", [r["reason"] for r in records]),
            ]
        ):
            audit.from_list(col, values, lname=label)
    results = {}
    try:
        for kind, items in groups.items():
            results[kind] = import_measurements(
                items,
                sample,
                magnetic,
                mode=kind,
                folder=folder,
                plot_settings=plot_settings,
                progress=progress,
                calculation_data=cleaned,
            )
    except Exception as exc:
        raise RuntimeError(
            f"批次未完成，已完成汇总表：{', '.join(results) or '无'}；文件夹：{folder}。{exc}"
        ) from exc
    progress("全部绘图完成，正在释放 Origin 连接")
    return results
