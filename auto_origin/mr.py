"""MR symmetrization and sample-geometry conversion from the reference OPJU."""

import math
from dataclasses import dataclass

from .hall import HallSettings, prepare_sweeps


@dataclass(frozen=True)
class MRSettings:
    span: float | None = 0.1
    points: int = 3601
    start_oe: float = -90000.0
    end_oe: float = 90000.0
    thickness_mm: float = 0.0
    width_mm: float = 0.0
    length_mm: float = 0.0  # separation of longitudinal voltage contacts
    geometry_mode: str = "out_of_plane"

    @property
    def geometry_factor(self):
        if self.thickness_mm and self.width_mm and self.length_mm:
            return self.thickness_mm / 10 * self.width_mm / self.length_mm * 1e6
        return None

    def validate(self, *, preview=False):
        # Share Hall's smoothing/grid limits, without its thickness/slope rules.
        HallSettings(
            span=self.span,
            points=self.points,
            start_oe=self.start_oe,
            end_oe=self.end_oe,
            geometry_mode=self.geometry_mode,
        ).validate(preview=True)
        for label, value in (
            ("厚度", self.thickness_mm),
            ("宽度", self.width_mm),
            ("电压触点间距", self.length_mm),
        ):
            if not math.isfinite(value) or value < 0 or (not preview and value == 0):
                raise ValueError(f"请填写有限正数的样品{label}（mm）。")
        factor = self.geometry_factor
        if factor is not None and (not math.isfinite(factor) or factor <= 0):
            raise ValueError("样品尺寸换算超出有效范围，请检查厚度、宽度和触点间距。")


def prepare_mr(
    plan, *, include_single: bool = True, allow_invalid_single: bool = False
):
    return prepare_sweeps(
        plan,
        "MR",
        "Resistance Ch1 (Ohms)",
        include_single=include_single,
        allow_invalid_single=allow_invalid_single,
    )


def zero_reference(grid, values):
    """Return R(0) and its adjacent grid rows, even for an even point count."""
    for i, x in enumerate(grid):
        if x == 0:
            value, rows = values[i], (i, i, 0.0)
            break
        if i and grid[i - 1] < 0 < x:
            weight = -grid[i - 1] / (x - grid[i - 1])
            value = values[i - 1] * (1 - weight) + values[i] * weight
            rows = (i - 1, i, weight)
            break
    else:
        raise ValueError("MR 插值范围必须包含零场。")
    if not math.isfinite(value) or value == 0:
        raise ValueError("零场电阻为零或缺失，无法计算 MR 百分比。")
    return value, rows


def zero_formula(column, rows):
    first, last, weight = rows
    if first == last:
        return f"col({column})[{first + 1}]"
    return (
        f"(col({column})[{first + 1}]*{1 - weight:.17g}"
        f"+col({column})[{last + 1}]*{weight:.17g})"
    )


def physical_columns(columns, settings, single):
    grid = columns[8]
    b = [v / 10000 for v in grid]
    if single:
        s = [(a + c) / 2 for a, c in zip(columns[9], columns[13])]
        x = []
    else:
        s = [(a + c) / 2 for a, c in zip(columns[11], columns[13])]
        x = [(a + c) / 2 for a, c in zip(columns[9], columns[15])]
    factor = settings.geometry_factor
    t = [v * factor for v in s] if factor else [math.nan] * len(s)
    y = [v * factor for v in x] if factor else []
    reference, rows = zero_reference(grid, s)
    u = [(v - reference) * 100 / reference for v in s]
    if x:
        reference2, _ = zero_reference(grid, x)
        z = [(v - reference2) * 100 / reference2 for v in x]
    else:
        reference2, z = None, []
    columns[17:26] = [b, s, t, u, [], b if x else [], x, y, z]
    return {"zero_rows": rows, "zero_resistance": [reference, reference2]}
