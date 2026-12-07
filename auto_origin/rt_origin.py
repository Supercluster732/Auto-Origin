"""Plot independent RT scans without sorting or joining separate acquisitions."""

import math


def resistivity_factor(dimensions):
    if dimensions is None or len(dimensions) != 3:
        raise ValueError(
            "RT 电阻率需要在电学主页面填写共用厚度 t、宽度 w、测压间距 Lxx（mm）。"
        )
    t, w, length = map(float, dimensions)
    if not all(math.isfinite(v) and v > 0 for v in (t, w, length)):
        raise ValueError("RT 尺寸必须为有限正数（mm）。")
    factor = 1e5 * t * w / length
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("RT 尺寸换算超出有效范围。")
    return factor


def plot_rt(curves, dimensions):
    import originpro as op

    factor = resistivity_factor(dimensions)
    book = curves[0][0].get_book()
    summary = book.add_sheet("Summary")
    summary.cols = 2 * len(curves)
    for i, (source, label) in enumerate(curves):
        source.cols = 3
        source.from_list(
            2,
            [v * factor for v in source.to_list(1)],
            lname="rho_xx",
            units="µΩ cm",
            axis="Y",
        )
        source.set_formula(2, f"col(B)*({factor:.17g})")
        for offset, title, unit in ((0, "Temperature", "K"), (1, label, "µΩ cm")):
            summary.from_list(
                2 * i + offset,
                source.to_list(0 if offset == 0 else 2),
                lname=title,
                units=unit,
                axis="X" if offset == 0 else "Y",
            )
            summary.set_label(2 * i + offset, "", "C")
    config = book.add_sheet("RT_Settings")
    config.from_list(
        0,
        ["thickness_mm", "width_mm", "length_mm", "Ohm_to_microOhm_cm"],
        lname="Parameter",
        axis="N",
    )
    config.from_list(1, [*map(float, dimensions), factor], lname="Value", axis="N")
    index = book.add_sheet("Source_Index")
    for col, title in enumerate(
        ("Summary X column", "Summary Y column", "Source sheet", "Scan")
    ):
        values = [
            (2 * i + 1, 2 * i + 2, source.name, label)[col]
            for i, (source, label) in enumerate(curves)
        ]
        index.from_list(col, values, lname=title, axis="N")
    graph = op.new_graph(lname="RTGraph", template="line")
    if graph is None:
        raise RuntimeError("Origin 无法创建 RTGraph。")
    graph.lname = "RTGraph"
    graph.set_int("title", 1)
    graph.set_int("legendupdatemode", 2)
    layer = graph[0]
    for i, _ in enumerate(curves):
        if layer.add_plot(summary, colx=2 * i, coly=2 * i + 1, type="l") is None:
            raise RuntimeError("RTGraph 曲线创建失败。")
    if len(curves) > 1:
        layer.group(True, 0, len(curves) - 1)
    layer.axis("x").title = "Temperature (K)"
    layer.axis("y").title = "Longitudinal resistivity rho_xx (µΩ cm)"
    legend = layer.label("Legend")
    if legend is not None:
        legend.text = "\n".join(
            rf"\l({i}) {label}" for i, (_, label) in enumerate(curves, 1)
        )
    layer.rescale()
    return graph
