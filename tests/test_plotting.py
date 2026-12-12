from types import SimpleNamespace

import pytest

from auto_origin.plotting import (
    AXIS_TICKS_INWARD,
    PlotSettings,
    plot_type_code,
)


class _FakeAxis:
    def __init__(self):
        self.title = ""


class _FakePlot:
    def __init__(self):
        self.colormap = ""
        self.color = None
        self.colorinc = None
        self.commands = []

    def set_cmd(self, *commands):
        self.commands.append(commands)


class _FakeLayer:
    def __init__(self):
        self.plots = []
        self.plot_args = []
        self.int_props = {}
        self.group_calls = []
        self.scripts = []
        self.axes = {name: _FakeAxis() for name in ("x", "y")}

    def add_plot(self, *_args, **_kwargs):
        self.plot_args.append((_args, _kwargs))
        plot = _FakePlot()
        self.plots.append(plot)
        return plot

    def set_int(self, name, value):
        self.int_props[name] = value

    def set_float(self, name, value):
        pass

    def group(self, enabled=True, begin=-1, end=-1):
        self.group_calls.append((enabled, begin, end))

    def rescale(self):
        pass

    def lt_exec(self, script):
        self.scripts.append(script)

    def axis(self, name):
        return self.axes[name]

    def label(self, _name):
        return None


class _FakeGraph:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.layer = _FakeLayer()
        self.lname = ""
        self.name = "GraphTest"
        self.show = False
        self.destroyed = False
        self.activations = 0

    def __getitem__(self, index):
        assert index == 0
        return self.layer

    def set_int(self, *_args):
        pass

    def activate(self):
        assert self.show, "Do not activate a partially formatted graph"
        self.activations += 1

    def destroy(self):
        self.destroyed = True


def test_plot_settings_validate_and_normalize_width():
    settings = PlotSettings("point", "3")
    assert settings.plot_type == "point"
    assert settings.line_width == 3.0


@pytest.mark.parametrize("pointline", [False, True])
@pytest.mark.parametrize("count", [1, 3])
def test_thermal_curves_share_one_group_and_keep_colors(pointline, count):
    from auto_origin.thermal_origin import make_graph

    graph = _FakeGraph()
    op = SimpleNamespace(new_graph=lambda **kwargs: graph)
    entries = [(object(), 0, i + 1, str(i)) for i in range(count)]
    make_graph(op, "TScan" if pointline else "HScan", entries, "X", "Y", pointline)
    layer = graph.layer
    assert layer.group_calls == ([(True, 0, count - 1)] if count > 1 else [])
    assert len({p.color for p in layer.plots}) == count
    assert (("-gm 1",) in layer.plots[0].commands) == (count > 1)
    assert all(args["type"] == ("y" if pointline else "l") for _, args in layer.plot_args)


@pytest.mark.parametrize(
    ("plot_type", "code"),
    [("line", "l"), ("point", "s")],
)
def test_plot_type_codes(plot_type, code):
    assert plot_type_code(plot_type) == code


def test_plot_settings_reject_bad_values():
    with pytest.raises(ValueError, match="绘图类型"):
        PlotSettings("bar")
    with pytest.raises(ValueError, match="线宽"):
        PlotSettings(line_width=0)


def test_inward_tick_flag_contains_major_and_minor_inward():
    assert AXIS_TICKS_INWARD == 5


def test_plot_summary_applies_mh_system_colors_and_ticks(monkeypatch):
    from auto_origin.plotting import plot_summary

    graph = _FakeGraph()

    def new_graph(**kwargs):
        graph.kwargs = kwargs
        return graph

    monkeypatch.setitem(
        __import__("sys").modules,
        "originpro",
        SimpleNamespace(
            new_graph=new_graph, lt_int=lambda command: 0 if "LoadOC" in command else 1
        ),
    )
    result = plot_summary(
        object(), "MH", ["2K", "5K", "10K"], "Sm", PlotSettings(line_width=3)
    )

    assert result is graph
    assert graph.lname == "MHfigure"
    assert graph.kwargs["template"] == "line"
    assert graph.layer.group_calls == [(True, 0, 2)]
    assert [args[1]["coly"] for args in graph.layer.plot_args] == [5, 12, 19]
    assert graph.layer.plots[0].colormap == "System Color List"
    assert graph.layer.plots[0].colorinc == 1
    assert all(not plot.commands for plot in graph.layer.plots[1:])
    assert graph.layer.plots[0].commands == [("-wp 3", "-d 0")]
    assert graph.layer.scripts == [
        "layer.plot1.line.type=1;layer.plot2.line.type=1;layer.plot3.line.type=1;"
    ]
    assert graph.kwargs["hidden"] is True
    assert graph.show and graph.activations == 1
    assert graph.layer.int_props == {
        **{name: 5 for name in ("x.ticks", "x2.ticks", "y.ticks", "y2.ticks")},
    }


def test_plot_summary_uses_scatter_type_for_point_plot(monkeypatch):
    from auto_origin.plotting import plot_summary

    graph = _FakeGraph()

    def new_graph(**kwargs):
        graph.kwargs = kwargs
        return graph

    monkeypatch.setitem(
        __import__("sys").modules,
        "originpro",
        SimpleNamespace(
            new_graph=new_graph, lt_int=lambda command: 0 if "LoadOC" in command else 1
        ),
    )
    plot_summary(object(), "MT", ["ZFC-500Oe"], "Fe", PlotSettings("point", 1.5))

    assert graph.lname == "χTfigure"
    assert graph.kwargs["template"] == "scatter"
    assert graph.layer.group_calls == []
    assert graph.layer.plots[0].colormap == "Color4Line"
    assert graph.layer.plots[0].colorinc == 1
    assert graph.layer.plots[0].commands[0] == (
        "-wp 1.5",
        "-d 0",
    )


def test_mt_plot_uses_temperature_a_and_chi_e_for_each_block(monkeypatch):
    from auto_origin.plotting import plot_summary

    graph = _FakeGraph()

    monkeypatch.setitem(
        __import__("sys").modules,
        "originpro",
        SimpleNamespace(
            new_graph=lambda **kwargs: graph,
            lt_int=lambda command: 0 if "LoadOC" in command else 1,
        ),
    )
    plot_summary(graph, "MT", ["ZFC-500Oe", "FC-500Oe"], "Fe")

    assert graph.lname == "χTfigure"
    assert [args[1]["colx"] for args in graph.layer.plot_args] == [0, 9]
    assert [args[1]["coly"] for args in graph.layer.plot_args] == [4, 13]
    assert graph.layer.axis("x").title == "Temperature (K)"
    assert graph.layer.axis("y").title == "χ (emu/(mol(Fe) Oe))"


def test_failed_group_style_removes_hidden_partial_graph(monkeypatch):
    from auto_origin.plotting import plot_summary

    graph = _FakeGraph()
    commands = []

    def evaluate(command):
        commands.append(command)
        return 0  # Compilation succeeds but applying the style fails.

    monkeypatch.setitem(
        __import__("sys").modules,
        "originpro",
        SimpleNamespace(new_graph=lambda **kwargs: graph, lt_int=evaluate),
    )
    with pytest.raises(RuntimeError, match="色阶"):
        plot_summary(object(), "MH", ["2K", "5K"], "Sm")
    assert graph.destroyed
    assert not graph.show and graph.activations == 0
    assert '"GraphTest"' in commands[-1]
