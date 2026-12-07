"""Create configurable MH/MT summary graphs in Origin."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

AXIS_TICKS_INWARD = 1 + 4  # major and minor ticks point inward


@dataclass(frozen=True)
class PlotSettings:
    """User-selectable graph style shared by MH and MT plots."""

    plot_type: str = "line"
    line_width: float = 2.5

    def __post_init__(self):
        if self.plot_type not in {"line", "point"}:
            raise ValueError("绘图类型必须为 line 或 point。")
        try:
            width = float(self.line_width)
        except (TypeError, ValueError) as exc:
            raise ValueError("线宽必须是正数。") from exc
        if width <= 0:
            raise ValueError("线宽必须是正数。")
        object.__setattr__(self, "line_width", width)


def plot_type_code(plot_type: str) -> str:
    """Return the Origin plot code for the public plot type name."""

    try:
        return {"line": "l", "point": "s"}[plot_type]
    except KeyError as exc:
        raise ValueError("绘图类型必须为 line 或 point。") from exc


def _set_inward_ticks(layer):
    """Set major and minor ticks inward on all four 2-D axes."""

    for axis_name in ("x", "x2", "y", "y2"):
        layer.set_int(f"{axis_name}.ticks", AXIS_TICKS_INWARD)


def plot_summary(
    sheet,
    mode: str,
    labels: list[str],
    elements: str,
    settings: PlotSettings | None = None,
    progress=None,
):
    """Overlay summary blocks as one editable Origin plot group."""

    import originpro as op

    progress = progress or (lambda message: None)
    settings = settings or PlotSettings()
    figure_name = {"MH": "MHfigure", "MT": "χTfigure"}[mode]
    template = "scatter" if settings.plot_type == "point" else "line"
    # Build off-screen: group edits otherwise redraw every large curve on each
    # COM call. Show the page only after the complete group and axes are ready.
    graph = op.new_graph(lname=figure_name, template=template, hidden=True)
    if graph is None:
        raise RuntimeError(f"无法创建 {figure_name}。")
    try:
        return _populate_summary(
            graph, sheet, mode, labels, elements, settings, progress
        )
    except BaseException:
        # Do not leave an inaccessible, partially built graph in the project.
        graph.destroy()
        raise


def _populate_summary(graph, sheet, mode, labels, elements, settings, progress):
    import originpro as op

    width = {"MH": 6, "MT": 8}[mode]
    y_offset = {"MH": 5, "MT": 4}[mode]
    figure_name = {"MH": "MHfigure", "MT": "χTfigure"}[mode]
    graph.lname = figure_name
    graph.set_int("title", 1)
    layer = graph[0]
    plot_code = plot_type_code(settings.plot_type)
    plots = []
    for index in range(len(labels)):
        progress(f"{mode}：添加曲线 {index + 1}/{len(labels)}")
        start = index * (width + 1)
        plot = layer.add_plot(
            sheet,
            colx=start,
            coly=start + y_offset,
            type=plot_code,
        )
        if plot is None:
            raise RuntimeError(f"{figure_name} 第 {index + 1} 条曲线创建失败。")
        plots.append(plot)

    # Origin's group object is what makes the curves editable together in Plot
    # Details.  Add every curve first, then group the complete range at once.
    if plots:
        progress(f"{mode}：设置分组、实线及色阶")
        if len(plots) > 1:
            layer.group(True, 0, len(plots) - 1)
        group_plot = plots[0]
        group_plot.colormap = "System Color List" if mode == "MH" else "Color4Line"
        group_plot.colorinc = 1
        # -d is zero-based (0=solid). The plot type already selects line/scatter;
        # changing connection with -l can turn a scatter plot into line+symbol.
        commands = [f"-wp {settings.line_width:g}", "-d 0"]
        group_plot.set_cmd(*commands)
        if len(plots) == 1:
            # Origin does not create a GroupPlot for one curve.
            if mode == "MH":
                group_plot.color = (160, 0, 200)
        else:
            progress(f"{mode}：加载分组样式模块")
            source = str(Path(__file__).with_name("origin_group_style_v5.c").resolve())
            if op.lt_int(f'run.LoadOC("{source}", 16)') != 0:
                raise RuntimeError("Origin 分组样式模块编译失败。")
            progress(f"{mode}：应用分组色阶")
            # Pass the exact page; do not activate/show a half-built large graph.
            if (
                op.lt_int(
                    f'auto_origin_apply_group_style_v5("{graph.name}", '
                    f"{int(mode == 'MH')}, {int(settings.plot_type == 'point')})"
                )
                != 1
            ):
                raise RuntimeError("Origin 分组色阶倒序和插值设置失败。")
        # Group templates can leave dashed member styles behind even when the
        # head is solid. Apply them in one scoped call while the page is hidden.
        layer.lt_exec(
            ";".join(f"layer.plot{i + 1}.line.type=1" for i in range(len(plots))) + ";"
        )
    progress(f"{mode}：更新坐标轴和图例")
    _set_inward_ticks(layer)
    layer.rescale()
    layer.axis("x").title = "Magnetic Field (Oe)" if mode == "MH" else "Temperature (K)"
    layer.axis("y").title = (
        f"Moment (μB/atom({elements}))"
        if mode == "MH"
        else f"χ (emu/(mol({elements}) Oe))"
    )
    legend = layer.label("Legend")
    if legend is not None:
        legend.text = "\n".join(
            rf"\l({i + 1}) {label}" for i, label in enumerate(labels)
        )
    progress(f"{mode}：显示完成的图形")
    graph.show = True
    graph.activate()
    return graph
