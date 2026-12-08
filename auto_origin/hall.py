"""Hall branch preparation and physical formulas, independent of Origin/UI."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property

from .electrical import field_column
from .field_coverage import FieldRange


@dataclass(frozen=True)
class HallSettings:
    span: float | None = 0.1
    points: int = 3601
    start_oe: float = -90000.0
    end_oe: float = 90000.0
    thickness_mm: float = 0.0
    slope_mode: str = "manual"
    slope: float | None = None  # micro-ohm cm / tesla
    fit_min_t: float = 7.0
    fit_max_t: float = 9.0
    geometry_mode: str = "out_of_plane"
    width_mm: float = 0.0

    @property
    def hall_dimension_mm(self):
        return self.width_mm if self.geometry_mode == "in_plane" else self.thickness_mm

    def validate(self, *, preview=False):
        if self.geometry_mode not in ("out_of_plane", "in_plane"):
            raise ValueError("请选择面外或面内完整测量构型。")
        if self.span is not None and not (
            math.isfinite(self.span) and 0 < self.span <= 1
        ):
            raise ValueError("Loess span 必须在 (0, 1] 内。")
        if not isinstance(self.points, int) or not 3 <= self.points <= 100001:
            raise ValueError("插值点数必须为 3–100001 的整数。")
        if (
            not all(math.isfinite(x) for x in (self.start_oe, self.end_oe))
            or self.start_oe >= self.end_oe
        ):
            raise ValueError("插值起点必须小于终点，单位 Oe。")
        if not math.isclose(self.start_oe, -self.end_oe, abs_tol=1e-6):
            raise ValueError(
                "反对称计算要求起点和终点关于零场对称，例如 -90000 / 90000 Oe。"
            )
        if (
            not math.isfinite(self.thickness_mm)
            or self.thickness_mm < 0
            or (
                not preview
                and self.geometry_mode == "out_of_plane"
                and self.thickness_mm == 0
            )
        ):
            raise ValueError("请填写有限正数的样品厚度（mm）。")
        if (
            not math.isfinite(self.width_mm)
            or self.width_mm < 0
            or (not preview and self.geometry_mode == "in_plane" and self.width_mm == 0)
        ):
            raise ValueError(
                "面内构型、上下表面测压时，请填写有限正数的面内宽度 w（mm）。"
            )
        if self.slope_mode == "off":
            return
        if self.slope_mode not in ("manual", "fit"):
            raise ValueError("普通 Hall 斜率模式无效。")
        if self.slope_mode == "manual":
            if self.slope is None and not preview:
                raise ValueError("请填写每个温度的普通 Hall 斜率，或选择高场自动拟合。")
            if self.slope is not None and not math.isfinite(self.slope):
                raise ValueError("普通 Hall 斜率必须为有限数值。")
        elif not (
            math.isfinite(self.fit_min_t)
            and math.isfinite(self.fit_max_t)
            and 0 < self.fit_min_t < self.fit_max_t <= self.end_oe / 10000
        ):
            raise ValueError("高场拟合区间需满足 0 < 下限 < 上限 ≤ 插值最大磁场（T）。")


@dataclass
class HallInput:
    key: str
    temperature: float
    source: str
    down: tuple[list[float], list[float]]
    up: tuple[list[float], list[float]]
    note: str
    error: str | None = None

    @property
    def single(self):
        return not self.down[0] or not self.up[0]

    @cached_property
    def field_support(self):
        """Coverage for up(B) with down(-B), then for the reciprocal branch."""
        if self.error:
            raise ValueError(self.error)
        ranges = [
            FieldRange.from_channel(xs, ys) for xs, ys in (self.up, self.down) if xs
        ]
        first = ranges[0].intersect(ranges[-1].reflected())
        return (first,) if self.single else (first, first.reflected())

    def validate_grid(self, settings):
        if self.error:
            raise ValueError(self.error)
        for branch, support in enumerate(self.field_support, 1):
            support.validate_grid(
                settings.start_oe / 10000,
                settings.end_oe / 10000,
                f"{self.temperature:g} K {self.key} 第 {branch} 支",
            )

    def layout_branches(self):
        """Return AB (9 T -> -9 T) and CD (-9 T -> 9 T) branches.

        A one-way measurement has only one physical branch. For the worksheet
        layout we pair it with a reversed copy, preserving the reference
        project's single-scan antisymmetrization without claiming a second
        measurement was acquired.
        """
        if self.error:
            raise ValueError(self.error)
        if self.down[0] and self.up[0]:
            return self.down, self.up
        branch = self.down if self.down[0] else self.up
        reversed_branch = (list(reversed(branch[0])), list(reversed(branch[1])))
        return (branch, reversed_branch) if self.down[0] else (reversed_branch, branch)


def segment_fields(item, seg) -> list[float]:
    col = field_column(item)
    fields = []
    for row in item.rows[seg.start : seg.stop]:
        raw = str(row[col]).strip()
        try:
            fields.append(float(raw) if raw else math.nan)
        except ValueError:
            return []
    return fields


def is_single_sweep(fields) -> bool:
    """Identify a unidirectional field sweep strictly from magnetic field runs."""
    return (
        len(fields) >= 2
        and all(math.isfinite(v) for v in fields)
        and len(sweep_runs(fields)) == 1
    )


def is_single_segment(item, seg) -> bool:
    return seg.kind == "Field" and is_single_sweep(segment_fields(item, seg))


def prepare_hall(
    plan, *, include_single: bool = True, allow_invalid_single: bool = False
) -> list[HallInput]:
    return prepare_sweeps(
        plan,
        "Hall",
        "Resistance Ch2 (Ohms)",
        include_single=include_single,
        allow_invalid_single=allow_invalid_single,
    )


def prepare_sweeps(
    plan,
    kind,
    channel,
    *,
    include_single: bool = True,
    allow_invalid_single: bool = False,
) -> list[HallInput]:
    """Read a resistance channel without dropping rows or changing sweep order."""
    result = []
    for index, seg in enumerate(plan.segments, 1):
        if seg.kind != "Field":
            continue
        item = plan.data[seg.source]
        fields = segment_fields(item, seg)
        single_by_field = is_single_sweep(fields)
        if single_by_field and not include_single:
            continue
        key = f"F{seg.source + 1}_S{index}"
        source = f"{item.path.name} 数据行 {seg.start + 1}–{seg.stop}"
        operation = "反对称" if kind == "Hall" else "对称化"
        try:
            name = channel
            if name not in item.headers:
                raise ValueError(f"{item.path.name} 缺少 {kind} 通道 {name}。")
            raw = item.column(item.headers.index(name))[seg.start : seg.stop]
            try:
                signal = [float(v) if str(v).strip() else math.nan for v in raw]
            except ValueError as exc:
                raise ValueError(
                    f"{item.path.name} 的 {kind} 通道包含非数值。"
                ) from exc
            if any(math.isinf(v) for v in signal):
                raise ValueError(f"{item.path.name} 的 {kind} 通道包含无穷值。")
            down, up = split_branches(fields, signal)
        except ValueError as exc:
            if single_by_field and allow_invalid_single:
                result.append(
                    HallInput(
                        key,
                        seg.temperature,
                        source,
                        ([], []),
                        ([], []),
                        "单向扫描（未通过单向校验）",
                        error=str(exc),
                    )
                )
                continue
            raise
        note = (
            f"单向扫描：AB/CD 由实测支线及其倒序配对，单支{operation}"
            if not down[0] or not up[0]
            else f"双向扫描：两支交叉{operation}"
        )
        result.append(
            HallInput(
                key,
                seg.temperature,
                source,
                down,
                up,
                note,
            )
        )
    return result


def sweep_runs(x):
    """Directional runs with shared turning points and field jitter tolerance."""
    threshold = max(5.0, (max(x) - min(x)) * 0.001)
    direction = 0
    extreme = 0
    start = 0
    runs = []
    for i in range(1, len(x)):
        if direction == 0:
            if abs(x[i] - x[0]) > threshold:
                direction = 1 if x[i] > x[0] else -1
                extreme = i
        elif (x[i] - x[extreme]) * direction >= 0:
            extreme = i
        elif (x[extreme] - x[i]) * direction > threshold:
            runs.append((direction, start, extreme + 1))
            start = extreme
            direction = -direction
            extreme = i
    if direction:
        runs.append((direction, start, len(x)))
    return runs


def split_branches(x, y):
    """Split at a measured turning point, ignoring tiny field jitter.

    A turn is committed only after movement exceeds max(5 Oe, 0.1% range).
    The turning-point row is shared by the two branches. Never manufacture a
    missing sweep by reversing a measured branch.
    """
    if len(x) != len(y) or len(x) < 5 or not all(math.isfinite(v) for v in x):
        raise ValueError("扫场段缺少足够的有效磁场点。")
    runs = sweep_runs(x)
    if not runs or len(runs) > 2:
        raise ValueError(
            "该恒温段包含多次往返或无法确定方向，请在扫场支线审核中舍弃预扫支或分开测量段。"
        )
    branches = {-1: ([], []), 1: ([], [])}
    for direction, first, last in runs:
        bx, by = list(x[first:last]), list(y[first:last])
        good = [(a, b) for a, b in zip(bx, by) if math.isfinite(b)]
        if len(good) < 5 or len({a for a, _ in good}) < 3:
            raise ValueError("每支扫描至少需要 5 个有效电阻点、3 个不同磁场值。")
        if min(a for a, _ in good) >= 0 or max(a for a, _ in good) <= 0:
            raise ValueError(
                "每支扫描必须跨过零场，请在扫场支线审核中检查并舍弃预扫支。"
            )
        branches[direction] = (bx, by)
    return branches[-1], branches[1]


def measured_fit_settings(item, settings):
    """Restrict automatic fits to fields supported by every measured branch."""
    from dataclasses import replace

    if settings.slope_mode != "fit":
        return settings
    upper = min(settings.fit_max_t, settings.end_oe / 10000)
    coverage = []
    for x, y in (item.up, item.down):
        if not x:
            continue
        fields = {
            a / 10000 for a, v in zip(x, y) if math.isfinite(a) and math.isfinite(v)
        }
        for sign in (-1, 1):
            side = {sign * b for b in fields if sign * b > 0}
            upper = min(upper, max(side, default=0))
            coverage.append(side)
    if not coverage or any(
        sum(settings.fit_min_t <= b <= upper for b in side) < 3 for side in coverage
    ):
        raise ValueError(
            "Hall 高场拟合需在每条实测支线的正负场共同范围内各有至少三个不同场点；请调整拟合区间。"
        )
    return replace(settings, fit_max_t=upper)


def fit_high_field_segments(x, curves, minimum, maximum):
    """Independent intercepts for branch 1 negative/positive, then branch 2."""
    fits = []
    if not (
        math.isfinite(minimum) and math.isfinite(maximum) and 0 < minimum < maximum
    ):
        raise ValueError("高场拟合范围需满足 0 < 下限 < 上限。")
    for branch, y in enumerate(curves, 1):
        if len(x) != len(y):
            raise ValueError("Hall 拟合的磁场与电阻率长度不一致。")
        for sign in (-1, 1):
            points = [
                (a, b)
                for a, b in zip(x, y)
                if math.isfinite(a)
                and math.isfinite(b)
                and minimum <= sign * a <= maximum
            ]
            if len(points) < 3:
                raise ValueError(
                    f"第 {branch} 支{'负' if sign < 0 else '正'}高场至少需要 3 个有效点。"
                )
            mx = sum(a for a, _ in points) / len(points)
            my = sum(b for _, b in points) / len(points)
            denominator = sum((a - mx) ** 2 for a, _ in points)
            if denominator <= 0:
                raise ValueError("高场拟合需要不同的磁场值。")
            slope = sum((a - mx) * (b - my) for a, b in points) / denominator
            fits.append(
                dict(
                    branch=branch,
                    sign=sign,
                    slope=slope,
                    intercept=my - slope * mx,
                    points=len(points),
                )
            )
    if not fits:
        raise ValueError("没有可拟合的 Hall 曲线。")
    return fits


def fit_branch_slopes(x, curves, minimum, maximum):
    """Return slopes ordered as 1−, 1+, 2−, 2+ (single sweep: 1−, 1+)."""
    return [
        fit["slope"] for fit in fit_high_field_segments(x, curves, minimum, maximum)
    ]


def fit_slope(x, curves, minimum, maximum):
    slopes = fit_branch_slopes(x, curves, minimum, maximum)
    return sum(slopes) / len(slopes)


def physical_columns(columns, settings, single):
    """Populate R–Z using the reference's cross-branch antisymmetrization."""
    grid = columns[8] or columns[10]
    b = [v / 10000 for v in grid]
    if single:
        forward = columns[9] or columns[11]
        reverse = columns[13] or columns[15]
        s = [(a - c) / 2 for a, c in zip(forward, reverse)]
        x = []
    else:
        s = [(a - c) / 2 for a, c in zip(columns[11], columns[13])]
        x = [(a - c) / 2 for a, c in zip(columns[9], columns[15])]
    factor = settings.hall_dimension_mm / 10 * 1e6
    t = [v * factor for v in s] if factor else [math.nan] * len(s)
    y = [v * factor for v in x] if factor else [math.nan] * len(x)
    slope = None if settings.slope_mode == "off" else settings.slope
    if settings.slope_mode == "fit" and factor:
        slope = fit_slope(
            b, [t, y] if y else [t], settings.fit_min_t, settings.fit_max_t
        )
    u = (
        [v - slope * a for a, v in zip(b, t)]
        if slope is not None
        else []
        if settings.slope_mode == "off"
        else [math.nan] * len(t)
    )
    z = (
        [v - slope * a for a, v in zip(b, y)]
        if slope is not None
        else []
        if settings.slope_mode == "off"
        else [math.nan] * len(y)
    )
    columns[17:26] = [b, s, t, u, [], b if x else [], x, y, z]
    return slope
