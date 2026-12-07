"""The reference OPJU's AHE book: a summary of anomalous Hall resistivity."""

from dataclasses import dataclass

from .field_coverage import FieldRange, field_legend


@dataclass(frozen=True)
class ANECurve:
    key: str
    temperature: float
    field_t: list[float]
    first: list[float]
    second: list[float]
    hall_sheet: str
    field_support: tuple[FieldRange, ...] = ()


def from_hall_sheet(sheet, item, points):
    """Copy calculated Hall R/U and W/Z; single scans have no W/Z branch."""
    field = sheet.to_list(17)[:points]
    first = sheet.to_list(20)[:points]
    second = sheet.to_list(25)[:points] if not item.single else []
    if (
        len(field) != points
        or len(first) != points
        or (not item.single and len(second) != points)
    ):
        raise RuntimeError(f"{item.key} 的 Hall 异常电阻率不完整，无法生成 AHE 汇总。")
    return ANECurve(
        item.key,
        item.temperature,
        field,
        first,
        second,
        sheet.name,
        getattr(item, "field_support", ()),
    )


def write_ane(book, curves):
    """Write one shared B column and paired temperature curves, as in OPJU."""
    if not curves:
        raise ValueError("没有可汇总的双向 Hall 扫场段。")
    grid = curves[0].field_t
    for curve in curves[1:]:
        if len(curve.field_t) != len(grid) or any(
            abs(a - b) > 1e-9 for a, b in zip(curve.field_t, grid)
        ):
            raise ValueError("AHE 汇总要求所有温度使用相同的插值点数与磁场范围。")
    sheet = book[0]
    sheet.cols = 1 + sum(1 + bool(c.second) for c in curves)
    sheet.from_list(0, grid, lname="B", units="T", axis="X")
    sheet.set_label(0, "", "C")
    records = []
    counts = {}
    col = 1
    for curve in curves:
        temperature = f"{curve.temperature:g}K"
        counts[temperature] = counts.get(temperature, 0) + 1
        label = (
            temperature
            if counts[temperature] == 1
            else f"{temperature}_{counts[temperature]}"
        )
        for branch, (suffix, values) in enumerate(
            (("", curve.first), ("1", curve.second))
        ):
            if not values:
                continue
            name = label + suffix
            sheet.from_list(col, values, lname=name, units="µΩ cm", axis="Y")
            support = curve.field_support[branch] if curve.field_support else None
            comment = (
                support.comment(support.count_outside(grid), len(grid))
                if support
                else ""
            )
            sheet.set_label(col, comment, "C")
            records.append(
                (curve.key, curve.temperature, curve.hall_sheet, name, col + 1)
            )
            col += 1
    return records


def plot_ane(sheet, records, supports=()):
    """Plot every anomalous Hall branch against the common field column."""
    import originpro as op

    graph = op.new_graph(lname="AHEGraph", template="line")
    if graph is None:
        raise RuntimeError("Origin 无法创建 AHEGraph。")
    graph.lname = "AHEGraph"
    graph.set_int("title", 1)
    layer = graph[0]
    for _, _, _, _, col in records:
        if layer.add_plot(sheet, colx=0, coly=col - 1, type="l") is None:
            raise RuntimeError(f"AHEGraph 第 {col - 1} 条曲线创建失败。")
    if len(records) > 1:
        layer.group(True, 0, len(records) - 1)
    layer.axis("x").title = "B (T)"
    layer.axis("y").title = "Anomalous Hall resistivity (µΩ cm)"
    legend = layer.label("Legend")
    if legend is not None:
        grid = sheet.to_list(0) if supports else []
        entries = []
        for i, (*_, name, _col) in enumerate(records):
            support = supports[i] if supports else None
            uses_extrapolation = support and (
                support.outside(grid[0]) or support.outside(grid[-1])
            )
            entries.append(
                (rf"\l({i + 1}) {name}", support if uses_extrapolation else None)
            )
        legend.text = field_legend(entries)
    layer.rescale()
    return graph
