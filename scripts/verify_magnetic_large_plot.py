"""Manual Origin stress check using synthetic data; deletes only its own pages."""

import argparse
import gc
import math
import time

import originpro as op

from auto_origin.plotting import PlotSettings, plot_summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--points", type=int, default=50000)
    parser.add_argument("--curves", type=int, default=13)
    args = parser.parse_args()
    op.attach()
    op.set_show(True)
    try:
        for mode, width, offset in (("MH", 6, 5), ("MT", 8, 4)):
            book = op.new_book("w", lname="Synthetic plot stress check", hidden=True)
            graph = None
            try:
                sheet = book[0]
                sheet.cols = args.curves * (width + 1) - 1
                xs = [i / max(1, args.points - 1) for i in range(args.points)]
                for i in range(args.curves):
                    sheet.from_list((width + 1) * i, xs, axis="X")
                    sheet.from_list(
                        (width + 1) * i + offset,
                        [math.tanh(10 * (x - 0.5)) / (i + 1) for x in xs],
                        axis="Y",
                    )
                started = time.monotonic()
                graph = plot_summary(
                    sheet,
                    mode,
                    [f"{i + 2}K" for i in range(args.curves)],
                    "Sm",
                    PlotSettings(),
                    progress=lambda msg: print(msg, flush=True),
                )
                plots = graph[0].plot_list()
                assert len(plots) == args.curves
                assert [plot.group for plot in plots] == (
                    [1] + [2] * (args.curves - 1) if args.curves > 1 else [0]
                )
                assert len(sheet.to_list(offset)) == args.points
                for i, plot in enumerate(plots):
                    op.lt_exec(
                        f"range stressplot={plot.lt_range()}; "
                        "get stressplot -d stressdash; get stressplot -w stresswidth;"
                    )
                    assert op.lt_int("stressdash") == 0, (
                        i,
                        op.lt_int("stressdash"),
                        graph[0].get_int(f"plot{i + 1}.line.type"),
                    )
                    assert op.lt_float("stresswidth") == 1250
                if mode == "MH" and args.curves > 1:
                    colors = [plot.color for plot in plots]
                    assert colors[0][2] > colors[0][1]  # purple end
                    assert colors[-1][0] > colors[-1][2]  # red end
                    assert any(g > r and g > b for r, g, b in colors)
                print(
                    f"PASS {mode}: {args.curves} x {args.points} points, "
                    f"{time.monotonic() - started:.3f}s",
                    flush=True,
                )
                del plots
            finally:
                if graph is not None:
                    graph.destroy()
                book.destroy()
                del graph, book, sheet
    finally:
        gc.collect()
        op.detach()


if __name__ == "__main__":
    main()
