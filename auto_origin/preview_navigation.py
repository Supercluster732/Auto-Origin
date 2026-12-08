"""Canvas preview navigation and line clipping, independent of calculation settings."""

import math


def finite_runs(points):
    """Keep consecutive samples together, with missing x or y breaking the line."""
    runs = []
    current = []
    for x, y in points:
        if math.isfinite(x) and math.isfinite(y):
            if not current:
                runs.append(current)
            current.append((x, y))
        else:
            current = []
    return runs


def curve_limits(curves):
    xmin = ymin = math.inf
    xmax = ymax = -math.inf
    for runs, _, _ in curves:
        for run in runs:
            xs, ys = zip(*run)
            xmin, xmax = min(xmin, min(xs)), max(xmax, max(xs))
            ymin, ymax = min(ymin, min(ys)), max(ymax, max(ys))
    return xmin, xmax, ymin, ymax


def draw_curve(canvas, runs, limits, xy, color):
    xmin, xmax, ymin, ymax = limits
    for run in runs:
        if len(run) == 1:
            x, y = run[0]
            if xmin <= x <= xmax and ymin <= y <= ymax:
                px, py = xy(x, y)
                canvas.create_oval(px - 2, py - 2, px + 2, py + 2, fill=color, outline="")
        else:
            for a, b in clipped_segments(run, limits):
                canvas.create_line(*xy(*a), *xy(*b), fill=color, width=1.5)


def clipped_segments(points, limits):
    xmin, xmax, ymin, ymax = limits
    for a, b in zip(points, points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        lo, hi = 0.0, 1.0
        for p, q in (
            (-dx, a[0] - xmin),
            (dx, xmax - a[0]),
            (-dy, a[1] - ymin),
            (dy, ymax - a[1]),
        ):
            if p == 0:
                if q < 0:
                    break
            elif p < 0:
                lo = max(lo, q / p)
            else:
                hi = min(hi, q / p)
            if lo > hi:
                break
        else:
            yield ((a[0] + lo * dx, a[1] + lo * dy), (a[0] + hi * dx, a[1] + hi * dy))


class PreviewNavigation:
    def __init__(self, owner):
        self.owner = owner
        self.drag = None
        c = owner.canvas
        c.bind("<MouseWheel>", self.zoom)
        c.bind("<ButtonPress-1>", self.press)
        c.bind("<B1-Motion>", self.motion)
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<Double-Button-1>", lambda *_: owner.reset_plot())

    def bounds(self):
        c = self.owner.canvas
        return 100, 45, c.winfo_width() - 25, c.winfo_height() - 50

    def inside(self, event):
        left, t, r, b = self.bounds()
        return (
            self.owner.preview_data is not None
            and self.owner.plot_limits is not None
            and left <= event.x <= r
            and t <= event.y <= b
        )

    def data(self, x, y):
        left, t, r, b = self.bounds()
        xmin, xmax, ymin, ymax = self.owner.plot_limits
        x, y = min(r, max(left, x)), min(b, max(t, y))
        return xmin + (x - left) / (r - left) * (xmax - xmin), ymax - (y - t) / (
            b - t
        ) * (ymax - ymin)

    def zoom(self, event):
        if not self.inside(event) or not event.delta:
            return
        x, y = self.data(event.x, event.y)
        a, b, c, d = self.owner.plot_limits
        f = 0.8 if event.delta > 0 else 1.25
        self.owner.plot_limits = (
            x + (a - x) * f,
            x + (b - x) * f,
            y + (c - y) * f,
            y + (d - y) * f,
        )
        self.owner.draw()

    def press(self, event):
        if self.inside(event):
            self.drag = (event.x, event.y, self.owner.plot_limits)

    def motion(self, event):
        if self.drag is None:
            return
        x, y, limits = self.drag
        if self.owner.navigation_mode.get() == "拖动平移":
            left, t, r, b = self.bounds()
            a, z, c, d = limits
            dx, dy = (
                (event.x - x) / (r - left) * (z - a),
                (event.y - y) / (b - t) * (d - c),
            )
            self.owner.plot_limits = a - dx, z - dx, c + dy, d + dy
            self.owner.draw()
        else:
            self.owner.canvas.delete("zoom_box")
            left, t, r, b = self.bounds()
            self.owner.canvas.create_rectangle(
                x,
                y,
                min(r, max(left, event.x)),
                min(b, max(t, event.y)),
                outline="#e57914",
                dash=(4, 3),
                tags="zoom_box",
            )

    def release(self, event):
        if self.drag is None:
            return
        x, y, _ = self.drag
        self.drag = None
        self.owner.canvas.delete("zoom_box")
        if (
            self.owner.navigation_mode.get() == "框选放大"
            and abs(event.x - x) > 8
            and abs(event.y - y) > 8
        ):
            a, b = self.data(x, y), self.data(event.x, event.y)
            self.owner.plot_limits = (
                min(a[0], b[0]),
                max(a[0], b[0]),
                min(a[1], b[1]),
                max(a[1], b[1]),
            )
            self.owner.draw()
