"""Read back and export the synthetic graphs from the last mixed check."""

from pathlib import Path

import originpro as op

op.attach()
out = Path("artifacts/plot-check")
out.mkdir(parents=True, exist_ok=True)
graphs = {graph.lname: graph for graph in op.pe.active_folder().pages("g")}
for name in ["MHfigure", "χTfigure"]:
    graph = graphs[name]
    assert graph.lname == name
    plots = graph[0].plot_list()
    assert len(plots) == 2
    for plot in plots:
        op.lt_exec(
            f"range checkplot={plot.lt_range()}; get checkplot -w plotcheckwidth;"
        )
        width = op.lt_float("plotcheckwidth")
        print(name, "line width in 1/500 pt:", width)
        assert width == 1250
    result = graph.save_fig(str((out / f"{name}.png").resolve()), width=1000)
    assert result
    print(result)
op.detach()
