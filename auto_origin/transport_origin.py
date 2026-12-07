"""Conductivity sheets and field-dependent transport summary graphs."""

import colorsys
import math
from typing import NamedTuple

from .field_coverage import FieldRange, field_legend


class TransportCurve(NamedTuple):
    label: str
    source: object
    xcol: int
    ycol: int
    unit: str
    support: FieldRange | None = None


def conductivity(rxx, ryx, anomalous=None):
    """Reference convention: rho_yx -> sigma_xy; xx in S/m, xy in S/cm.

    Uses the reference's equal-diagonal approximation. The anomalous output
    uses the total-resistivity denominator, not an independent tensor inverse.
    """
    if len(rxx) != len(ryx) or (anomalous is not None and len(anomalous) != len(rxx)):
        raise ValueError("电导率输入长度不一致。")
    result = [[], [], []]
    for i, (xx, xy) in enumerate(zip(rxx, ryx)):
        if not all(math.isfinite(v) for v in (xx, xy)):
            raise ValueError("电导率输入含缺失值。")
        denominator = xx * xx + xy * xy
        if denominator <= 0 or not math.isfinite(denominator):
            raise ValueError("电导率分母为零或无效。")
        result[0].append(1e8 * xx / denominator)
        result[1].append(1e6 * xy / denominator)
        if anomalous is not None:
            if not math.isfinite(anomalous[i]):
                raise ValueError("反常 Hall 电阻率缺失。")
            result[2].append(1e6 * anomalous[i] / denominator)
    return result


def write_sigma(
    book,
    hall,
    mr,
    *,
    single=False,
    number=1,
    geometry_mode="out_of_plane",
    include_ahe=True,
):
    if geometry_mode not in ("out_of_plane", "in_plane"):
        raise ValueError("电导率构型无效。")
    transverse = "z" if geometry_mode == "in_plane" else "y"
    grid = hall.to_list(17)
    mr_grid = mr.to_list(17)
    if len(grid) != len(mr_grid) or any(
        abs(a - b) > 1e-9 for a, b in zip(grid, mr_grid)
    ):
        raise ValueError("计算 sigma 需要同一数据段的 Hall 与 MR 插值网格一致。")
    columns = [[] for _ in range(15)]
    columns[0] = grid
    formulas = {}
    for branch in range(1 if single else 2):
        source = 19 + branch * 5
        xx, xy, ah = (
            mr.to_list(source),
            hall.to_list(source),
            (hall.to_list(source + 1) if include_ahe else None),
        )
        values = conductivity(xx, xy, ah)
        columns[1 + branch], columns[3 + branch], columns[5 + branch] = xx, xy, ah or []
        dest = 8 + branch * 4
        columns[dest : dest + 3] = values
        x, y, a = ("B", "D", "F") if branch == 0 else ("C", "E", "G")
        for i, factor, numerator in [
            (dest, "1e8", x),
            (dest + 1, "1e6", y),
            (dest + 2, "1e6", a),
        ]:
            if i == dest + 2 and not include_ahe:
                continue
            formulas[i] = f"{factor}*col({numerator})/(col({x})^2+col({y})^2)"
    sheet = book.add_sheet("sigma" if number == 1 else f"sigma_{number}")
    sheet.cols = 15
    labels = [
        "B",
        "rho_xx",
        "rho_xx_2",
        f"rho_{transverse}x",
        f"rho_{transverse}x_2",
        f"rho_{transverse}x anomalous",
        f"rho_{transverse}x anomalous_2",
        "",
        "sigma_xx",
        f"sigma_x{transverse}",
        f"sigma_x{transverse} anomalous",
        "",
        "sigma_xx_2",
        f"sigma_x{transverse}_2",
        f"sigma_x{transverse} anomalous_2",
    ]
    if not include_ahe:
        for i in (5, 6, 10, 14):
            labels[i] = ""
    for i, values in enumerate(columns):
        unit = (
            "T"
            if i == 0
            else "µΩ cm"
            if i < 7
            else "S/m"
            if i in (8, 12)
            else "S/cm"
            if values
            else ""
        )
        sheet.from_list(
            i,
            values,
            lname=labels[i],
            units=unit,
            axis="X" if i == 0 else "Y" if values else "N",
        )
        sheet.set_label(i, "", "C")
    for col, formula in formulas.items():
        sheet.set_formula(col, formula)
    assumption = (
        f"{geometry_mode}: equal-diagonal approximation rho_{transverse}{transverse} = rho_xx; "
        f"not a measured rho_{transverse}{transverse}. sigma_xx in S/m, sigma_x{transverse} in S/cm. "
        f"Hall sign follows measured rho_{transverse}x."
    )
    for branch in range(1 if single else 2):
        for col in (8, 9, 10) if include_ahe else (8, 9):
            sheet.set_label(
                col + branch * 4,
                assumption
                + (
                    f" Anomalous numerator uses total denominator rho_xx^2 + rho_{transverse}x total^2."
                    if col == 10
                    else ""
                ),
                "C",
            )
    return sheet


def align_summary_curves(datasets):
    """Align exact measured/interpolated coordinates; never invent new Y values."""
    for xs, ys in datasets:
        if not xs or len(xs) != len(ys) or not all(math.isfinite(x) for x in xs):
            raise ValueError("汇总曲线的磁场与数据长度不一致或磁场无效。")
        if len(set(xs)) != len(xs):
            raise ValueError("汇总曲线含重复磁场坐标，请检查插值网格。")
    grid = sorted({x for xs, _ in datasets for x in xs})
    aligned = []
    for xs, ys in datasets:
        mapping = dict(zip(xs, ys))
        aligned.append([mapping.get(x, math.nan) for x in grid])
    return grid, aligned


def plot_transport(name, curves, ylabel):
    """Reference layout: one common field column followed by temperature curves."""
    import originpro as op

    if not curves:
        return None
    curves = sorted(
        (TransportCurve(*c) for c in curves),
        key=lambda c: float(c.label.split("K", 1)[0]),
    )
    book = op.new_book("w", lname=name)
    book.lname = name
    book.set_int("title", 1)
    sheet = book[0]
    sheet.cols = 1 + len(curves)
    datasets = [(c.source.to_list(c.xcol), c.source.to_list(c.ycol)) for c in curves]
    grid, aligned = align_summary_curves(datasets)
    sheet.from_list(0, grid, lname="B", units="T", axis="X")
    graph = op.new_graph(lname=name + "Graph", template="line")
    if graph is None:
        raise RuntimeError(f"无法创建 {name} 图页。")
    graph.lname = name + "Graph"
    graph.set_int("title", 1)
    graph.set_int("legendtranslationmode", 4)  # Long Name, never the source comment.
    graph.set_int("legendupdatemode", 2)  # Keep one legend entry per temperature.
    layer = graph[0]
    layer.set_float("width", 62)
    group_labels = list(
        dict.fromkeys(
            curve[0].split(" · ")[0].removesuffix(" branch2") for curve in curves
        )
    )
    source_records = []
    legend_entries = []
    seen = set()
    name_counts = {}
    plot_styles = []
    for i, (label, source, xcol, ycol, unit, support) in enumerate(curves):
        xs, ys = datasets[i]
        if len(xs) != len(ys) or not xs:
            raise ValueError(f"{name} / {label} 的 X/Y 不匹配。")
        group = label.split(" · ")[0].removesuffix(" branch2")
        occurrence = name_counts.get(group, 0)
        name_counts[group] = occurrence + 1
        display_name = group + (str(occurrence) if occurrence else "")
        sheet.from_list(i + 1, aligned[i], lname=display_name, units=unit, axis="Y")
        comment = source.get_label(ycol, "C") if name.startswith("sigma") else ""
        outside = support.count_outside(xs) if support else None
        if support:
            comment = " · ".join(
                filter(None, (comment, support.comment(outside, len(xs))))
            )
        sheet.set_label(i + 1, comment, "C")
        source_records.append(
            (
                i + 2,
                label,
                source.get_book().name,
                source.name,
                xcol + 1,
                ycol + 1,
                support.low if support else math.nan,
                support.high if support else math.nan,
                outside if support else math.nan,
                len(xs),
            )
        )
        plot = layer.add_plot(sheet, colx=0, coly=i + 1, type="l")
        if plot is None:
            raise RuntimeError(f"{name} 曲线 {label} 创建失败。")
        fraction = group_labels.index(group) / max(1, len(group_labels) - 1)
        color = tuple(
            round(v * 255)
            for v in colorsys.hsv_to_rgb(0.72 * (1 - fraction), 0.85, 0.8)
        )
        plot.color = color
        plot.set_cmd("-wp 1.8", "-d 0")
        plot_styles.append((plot, color))
        legend_key = (group, support if outside else None)
        if legend_key not in seen:
            seen.add(legend_key)
            legend_entries.append((rf"\l({i + 1}) {group}", legend_key[1]))
    if len(plot_styles) > 1:
        # One Object Manager group controls visibility of all data, not axes.
        layer.group(True, 0, len(plot_styles) - 1)
        # Keep per-temperature colors instead of group auto-increment styles.
        plot_styles[0][0].set_cmd("-gm 1")
        for plot, color in plot_styles:
            plot.color = color
            plot.set_cmd("-wp 1.8", "-d 0")
    index = book.add_sheet("Source_Index")
    for col, title in enumerate(
        (
            "Summary Y column",
            "Curve",
            "Source book",
            "Source sheet",
            "Source X column",
            "Source Y column",
            "Measured support min (T)",
            "Measured support max (T)",
            "Extrapolated grid points",
            "Grid points",
        )
    ):
        index.from_list(col, [r[col] for r in source_records], lname=title, axis="N")
    layer.axis("x").title = "B (T)"
    layer.axis("y").title = ylabel
    legend = layer.label("Legend")
    if legend is not None:
        legend.text = field_legend(legend_entries)
        legend.set_int("fsize", 12)
    layer.rescale()
    if legend is not None:
        xmin, xmax = layer.axis("x").sfrom, layer.axis("x").sto
        ymin, ymax = layer.axis("y").sfrom, layer.axis("y").sto
        legend.set_float("x", xmax + (xmax - xmin) * 0.19)
        legend.set_float("y", (ymin + ymax) / 2)
    return graph.name
