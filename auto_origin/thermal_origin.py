"""Reference-layout thermal workbooks, native Origin Loess and HScan/TScan."""

import colorsys
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime

from .field_coverage import field_legend
from .session import attach_origin, release_origin_after_task
from .thermal import (
    ThermalCleaningPlan,
    ThermalSettings,
    origin_source_name,
    pair_thermal,
    process_thermal,
    temperature_scan,
    thermal_name,
    tscan_uses_extrapolation,
)


@dataclass
class ThermalJob:
    settings: ThermalSettings
    cleaning: ThermalCleaningPlan | None = None
    per_temperature: dict[float, ThermalSettings] = field(default_factory=dict)


@dataclass
class ThermalResult:
    folder: str
    temperatures: int
    graphs: list[str]
    excluded_points: int


def temperature_label(item):
    return format(item.temperature, ".1f" if thermal_name(item.path).get("heater") else "g")


def origin_smoother(sheet):
    def smooth(pair, channel, x, y, span):
        sheet.clear()
        sheet.cols = 4
        sheet.from_dict({0: x, 1: y})
        sheet.cols_axis("xyxy")
        sheet.lt_exec(
            f"smooth iy:=(1,2) method:=le prop:=1 span:={span:.17g} oy:=(3,4);"
        )
        sx, sy = sheet.to_list(2)[: len(x)], sheet.to_list(3)[: len(y)]
        if (
            len(sx) != len(x)
            or len(sy) != len(y)
            or not all(
                isinstance(v, (float, int)) and math.isfinite(v) for v in sx + sy
            )
        ):
            raise RuntimeError(
                f"{pair.temperature:g}K {channel}：Origin Loess 输出无效。"
            )
        return sx, sy

    return smooth


def write_stages(book, curve, settings, data, backgrounds_by_main):
    sheets = {}
    for kind, columns in curve.stages.items():
        sheet = book[0] if not sheets else book.add_sheet(kind)
        sheet.name = kind
        sheet.cols = len(columns)
        sheet.from_dict(dict(enumerate(columns)))
        if kind in ("S", "N"):
            stage = "Loess" if settings.span else "unsmoothed"
            signal = "dV" if kind == "S" else "dN"
            labels = [
                "Field up",
                "dT up - background",
                f"{signal} mean up - background",
                "Field down",
                "dT down - background",
                f"{signal} mean down - background",
                "Field up",
                f"dT {stage} up",
                "Field up",
                f"{signal} {stage} up",
                "Field down",
                f"dT {stage} down",
                "Field down",
                f"{signal} {stage} down",
                "Field",
                "dT interpolated up",
                "Field",
                f"{signal} interpolated up",
                "Field",
                "dT interpolated down",
                "Field",
                f"{signal} interpolated down",
                "Mean dT",
                f"Mean {signal}",
                "Ratio",
                "Field",
                "Ratio",
                "Field reversed",
                "Ratio reversed",
                "Seebeck" if kind == "S" else "N odd",
            ]
            if kind == "N":
                labels.append("Nernst")
            xcols = {0, 3, 6, 8, 10, 12, 14, 16, 18, 20, 25, 27}
            units = [
                "Oe"
                if c in xcols
                else "K"
                if c in (1, 4, 7, 11, 15, 19, 22)
                else "uV"
                if c in (2, 5, 9, 13, 17, 21, 23)
                else "uV/K"
                for c in range(len(columns))
            ]
            formulas = {
                22: "(col(P)+col(T))/2",
                23: "(col(R)+col(V))/2",
                24: f"iif(col(W)>0,{settings.seebeck_factor if kind == 'S' else 1:.17g}*col(X)/col(W),NANUM)",
                29: "(col(AA)" + ("+" if kind == "S" else "-") + "col(AC))/2",
            }
            if kind == "N":
                formulas[30] = (
                    f"col(AD)*{settings.length_mm:.17g}/{settings.nernst_spacing_mm:.17g}"
                )
            sheet.set_label(0, str(data[curve.sources[0]].path), "C")
            sheet.set_label(3, str(data[curve.sources[1]].path), "C")
            for source, offset in zip(curve.sources, (0, 3)):
                bg = backgrounds_by_main[source]
                sheet.set_label(
                    offset + 1, f"background={bg['dT']}; raw data row {bg['rows']}", "C"
                )
                sheet.set_label(
                    offset + 2,
                    f"background={bg[signal]}; raw data row {bg['rows']}",
                    "C",
                )
        else:
            labels = [
                "Field",
                "Mean interpolated dT",
                "Field",
                "dT",
                "Field reversed",
                "dT reversed",
                "Even dT",
                "A dT / L",
                "Power (original up sweep)",
                "Kappa",
            ]
            xcols = {0, 2, 4}
            units = ["Oe", "K", "Oe", "K", "Oe", "K", "K", "K m", "W", "W/(m K)"]
            formulas = {
                6: "(col(D)+col(F))/2",
                7: f"{settings.width_mm:.17g}*{settings.thickness_mm:.17g}*col(G)/{settings.length_mm:.17g}/1000",
                9: "iif(col(H)>0,col(I)/col(H),NANUM)",
            }
            sheet.set_label(8, f"{data[curve.sources[0]].path} | Power (W)", "C")
        sheet.set_labels(labels)
        sheet.set_labels(units, "U")
        sheet.cols_axis(
            "".join("x" if c in xcols else "y" for c in range(len(columns)))
        )
        for c, formula in formulas.items():
            sheet.set_formula(c, formula)
        sheets[kind] = sheet
    return sheets


def make_graph(op, name, entries, xlabel, ylabel, pointline=False):
    from .plotting import _set_inward_ticks

    graph = op.new_graph(lname=name, template="line")
    graph.set_int("title", 1)
    graph.set_int("legendtranslationmode", 4)
    graph.set_int("legendupdatemode", 2)
    layer = graph[0]
    layer.set_float("width", 62)
    legend_entries = []
    plots = []
    for i, (sheet, xcol, ycol, label) in enumerate(entries):
        plot = layer.add_plot(
            sheet, colx=xcol, coly=ycol, type="y" if pointline else "l"
        )
        if plot is None:
            raise RuntimeError(f"{name} 创建曲线失败。")
        plots.append(plot)
        legend_entries.append((i + 1, label))
    if len(plots) > 1:
        # Match electrical plots: one Object Manager group with independent styles.
        layer.group(True, 0, len(plots) - 1)
        plots[0].set_cmd("-gm 1")
    for i, plot in enumerate(plots):
        plot.color = tuple(
            round(v * 255)
            for v in colorsys.hsv_to_rgb(
                0.72 * (1 - i / max(1, len(entries) - 1)), 0.85, 0.8
            )
        )
        plot.set_cmd("-wp 1.8", "-d 0")
    layer.axis("x").title = xlabel
    layer.axis("y").title = ylabel
    layer.rescale()
    _set_inward_ticks(layer)
    legend = layer.label("Legend")
    if legend is not None:
        legend.text = field_legend(legend_entries)
        legend.set_int("fsize", 12)
        xmin, xmax = layer.axis("x").sfrom, layer.axis("x").sto
        ymin, ymax = layer.axis("y").sfrom, layer.axis("y").sto
        legend.set_float("x", xmax + (xmax - xmin) * 0.19)
        legend.set_float("y", (ymin + ymax) / 2)
    return graph.name


@release_origin_after_task
def import_thermal(data, job, progress=None):
    import originpro as op

    progress = progress or (lambda message: None)
    if not data:
        raise ValueError("请先选择热学文件。")
    job.settings.validate()
    if job.cleaning:
        job.cleaning.validate(data)
    progress(
        "按 Current 首个非零行扣背景，线性对齐磁场并计算 "
        + " / ".join(job.settings.quantities)
    )
    needs_smoother = any(s.span for s in (job.settings, *job.per_temperature.values()))
    if needs_smoother:
        attach_origin(op)
        scratch = op.new_book("w", lname="Thermal calculation temporary")
        try:
            result = process_thermal(
                data,
                job.settings,
                job.cleaning,
                origin_smoother(scratch[0]),
                job.per_temperature,
            )
        finally:
            scratch.destroy()
    else:
        result = process_thermal(
            data, job.settings, job.cleaning, per_temperature=job.per_temperature
        )
        attach_origin(op)
    op.set_show(True)
    op.pe.cd(op.pe.root_folder().path)
    folder = op.pe.mkdir(f"Thermal_{datetime.now():%Y%m%d_%H%M%S_%f}")
    if not folder:
        raise RuntimeError("无法创建热学文件夹。")
    op.pe.cd(folder)
    for i, item in enumerate(data):
        progress(
            f"每文件独立导入 {i + 1}/{len(data)}：{origin_source_name(item, job.cleaning)}"
        )
        book = op.new_book("w", lname=origin_source_name(item, job.cleaning))
        book.set_int("title", 1)
        sheet = book[0]
        sheet.name = "Raw"
        sheet.cols = len(item.headers)
        sheet.from_dict({c: item.column(c) for c in range(len(item.headers))})
        sheet.set_labels(item.headers)
        sheet.set_label(0, str(item.path), "C")
        if thermal_name(item.path)["heater"]:
            column = item.headers.index("Temperature (K)")
            sheet.set_label(column, "PPMS T (K)", "L")
            sheet.set_label(
                column, f"Sample: {item.temperature:.1f} K (main Hot/Cold mean)", "C"
            )
        sheet.cols_axis(
            "".join("x" if h == "Field (Oe)" else "y" for h in item.headers)
        )
    backgrounds_by_main = {
        p.main: result.backgrounds[p.raw]
        for p in pair_thermal(data)
        if p.raw in result.backgrounds
    }
    labels = {
        curve.temperature: temperature_label(data[curve.sources[0]]) + "K"
        for curve in result.curves
    }
    for curve in result.curves:
        book = op.new_book("w", lname=labels[curve.temperature])
        book.set_int("title", 1)
        write_stages(
            book,
            curve,
            job.per_temperature.get(curve.temperature, job.settings),
            data,
            backgrounds_by_main,
        )
    graphs = []
    if result.curves:
        hbook = op.new_book("w", lname="HScan")
        tbook = op.new_book("w", lname="TScan")
        quantities = {
            "S": ("seebeck", "uV/K"),
            "N": ("nernst", "uV/K"),
            "κ": ("kappa", "W/(m K)"),
        }
        for i, kind in enumerate(job.settings.quantities):
            quantity, unit = quantities[kind]
            hs = hbook[0] if i == 0 else hbook.add_sheet(kind)
            hs.name = kind
            hs.cols = 2 * len(result.curves)
            entries = []
            for j, curve in enumerate(result.curves):
                temperature = labels[curve.temperature]
                hs.from_list(j * 2, curve.field_t, lname="B", units="T", axis="X")
                hs.from_list(
                    j * 2 + 1,
                    getattr(curve, quantity),
                    lname=temperature,
                    units=unit,
                    axis="Y",
                )
                entries.append((hs, j * 2, j * 2 + 1, temperature))
                support = curve.field_support[kind]
                outside = support.count_outside(curve.field_t)
                hs.set_label(
                    j * 2 + 1, support.comment(outside, len(curve.field_t)), "Field coverage"
                )
                hs.set_label(j * 2 + 1, temperature, "C")
            graphs.append(
                make_graph(
                    op,
                    f"HScan {kind}",
                    entries,
                    "B (T)",
                    f"{kind} ({unit})",
                )
            )
            ts = tbook[0] if i == 0 else tbook.add_sheet(kind)
            ts.name = kind
            temps, values = temperature_scan(
                result.curves, job.settings.tscan_fields, quantity
            )
            ts.cols = len(values) + 1
            ts.from_list(0, temps, lname="Temperature", units="K", axis="X")
            entries = []
            ordered_curves = sorted(result.curves, key=lambda c: c.temperature)
            for j, (b, y) in enumerate(values.items(), 1):
                ts.from_list(j, y, lname=f"{b:g} T", units=unit, axis="Y")
                affected = [
                    f"{c.temperature:g} K"
                    for c, value in zip(ordered_curves, y)
                    if math.isfinite(value) and tscan_uses_extrapolation(c, b, kind)
                ]
                if affected:
                    ts.set_label(j, "使用外推的温度点：" + "、".join(affected), "Field coverage")
                ts.set_label(j, f"{b:g} T", "C")
                if any(math.isfinite(v) for v in y):
                    entries.append((ts, 0, j, f"{b:g} T"))
            if entries:
                graphs.append(
                    make_graph(
                        op,
                        f"TScan {kind}",
                        entries,
                        "Temperature (K)",
                        f"{kind} ({unit})",
                        True,
                    )
                )
    audit = op.new_book("w", lname="Thermal audit")
    sheet = audit[0]
    sheet.name = "Parameters"
    records = [
        ("Settings", json.dumps(asdict(job.settings), ensure_ascii=False)),
        (
            "Per temperature",
            json.dumps(
                {k: asdict(v) for k, v in job.per_temperature.items()},
                ensure_ascii=False,
            ),
        ),
        ("Background rule", "raw data: first Current != 0 row; dT/dV/dN"),
        ("Power", "Original main-file up-sweep Power; no background subtraction"),
        ("Skipped", "\n".join(result.skipped)),
        (
            "Selection and exclusions",
            json.dumps(
                job.cleaning.to_document(data) if job.cleaning else {},
                ensure_ascii=False,
            ),
        ),
    ]
    sheet.from_list(0, [r[0] for r in records], lname="Parameter", axis="N")
    sheet.from_list(1, [r[1] for r in records], lname="Value", axis="N")
    bg = audit.add_sheet("Background")
    signals = job.settings.background_columns
    records = [
        (str(data[i].path), v["rows"], *(v[name] for name in signals))
        for i, v in result.backgrounds.items()
    ]
    for c, label in enumerate(("Source", "First Current nonzero row", *signals)):
        bg.from_list(c, [r[c] for r in records], lname=label, axis="N")
    progress(
        f"完成：{len(data)} 个源文件 book，{len(result.curves)} 个温度计算 book，{len(graphs)} 张汇总图"
    )
    return {
        "热学数据处理": ThermalResult(
            str(folder),
            len(result.curves),
            graphs,
            len(job.cleaning.excluded) if job.cleaning else 0,
        )
    }
