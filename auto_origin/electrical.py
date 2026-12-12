"""Channel-independent electrical preprocessing; never infer Hall/MR/AHE signals."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from .core import Measurement, read_dat


@dataclass(frozen=True)
class ElectricalSettings:
    zero_field_oe: float = 5.0
    temperature_tolerance_k: float = 0.1
    min_field_span_oe: float = 20.0
    min_rt_span_k: float = 0.5
    min_points: int = 5

    def __post_init__(self):
        for name in (
            "zero_field_oe",
            "temperature_tolerance_k",
            "min_field_span_oe",
            "min_rt_span_k",
        ):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} 必须为有限正数。")
        if not isinstance(self.min_points, int) or self.min_points < 2:
            raise ValueError("最少点数必须为不小于 2 的整数。")


@dataclass
class Segment:
    source: int
    start: int  # Inclusive, zero-based measurement row (not physical file line).
    stop: int  # Exclusive.
    kind: str
    temperature: float | None = None


@dataclass
class ElectricalPlan:
    data: list[Measurement]
    segments: list[Segment]
    settings: ElectricalSettings

    @property
    def unassigned_rows(self):
        return sum(s.stop - s.start for s in self.segments if s.kind == "Unassigned")

    @property
    def temperatures(self):
        return sorted({s.temperature for s in self.segments if s.kind == "Field"})


def field_column(item: Measurement) -> int:
    names = ("Field (Oe)", "Magnetic Field (Oe)", "Filed (Oe)")
    matches = [i for i, h in enumerate(item.headers) if h in names]
    if len(matches) != 1:
        raise ValueError(
            f"{item.path.name}：需要唯一的 Field (Oe) 或 Magnetic Field (Oe) 列。"
        )
    return matches[0]


def read_electrical_dat(path: Path) -> Measurement:
    return read_dat(
        path,
        required={"Temperature (K)"},
        allow_plain=True,
        skip_short_timestamp_rows=True,
    )


def load_electrical(paths: list[Path]) -> list[Measurement]:
    result = []
    for path in dict.fromkeys(Path(p).resolve() for p in paths):
        item = read_electrical_dat(path)
        if len(set(item.headers)) != len(item.headers):
            raise ValueError(f"{path.name}：存在重复列名。")
        field_column(item)
        result.append(item)
    from .marked_dat import marked_plan

    marked_plan(result)  # Reject malformed flags before any processing.
    return result


def _coordinates(item):
    indices = [item.headers.index("Temperature (K)"), field_column(item)]
    columns = []
    for index in indices:
        values = []
        for row_number, row in enumerate(item.rows, 1):
            try:
                value = float(row[index]) if row[index].strip() else math.nan
            except ValueError as exc:
                raise ValueError(
                    f"{item.path.name}：数据行 {row_number} 的 {item.headers[index]} 非数值。"
                ) from exc
            if math.isinf(value):
                raise ValueError(f"{item.path.name}：数据行 {row_number} 包含无穷值。")
            values.append(value)
        columns.append(values)
    return columns


def _group_field_segments(segments, tolerance):
    """Choose nominal temperatures in sorted order, then restore acquisition order."""
    centers = sorted({s.temperature for s in segments if s.kind == "Field"})
    groups = {}
    anchor = None
    for center in centers:
        integer = round(center)
        if integer - tolerance <= center <= integer + tolerance:
            anchor = float(integer)
        elif anchor is None or center > anchor + tolerance:
            anchor = center
        groups[center] = anchor

    result = []
    for seg in segments:
        if seg.kind == "Field":
            seg.temperature = groups[seg.temperature]
            if (
                result
                and result[-1].source == seg.source
                and result[-1].kind == "Field"
                and result[-1].temperature == seg.temperature
            ):
                result[-1].stop = seg.stop
                continue
        result.append(seg)
    return result


def preprocess(
    data: list[Measurement], settings: ElectricalSettings | None = None
) -> ElectricalPlan:
    """Partition in acquisition order; ambiguous/missing coordinates stay Unassigned.

    Stable runs have a full temperature range <= 2*tolerance, NOT a chain of
    pairwise-close temperatures. Only contiguous near-zero runs with a real
    temperature span become RT; fixed-temperature zero crossings stay in sweeps.
    """
    settings = settings or ElectricalSettings()
    if not data:
        raise ValueError("请先选择电学 DAT 数据。")
    segments = []
    for source, item in enumerate(data):
        t, b = _coordinates(item)
        n = len(t)
        labels = [("Unassigned", None)] * n
        start = 0
        while start < n:

            def is_zero(i):
                return math.isfinite(t[i]) and abs(b[i]) <= settings.zero_field_oe

            if not is_zero(start):
                start += 1
                continue
            stop = start + 1
            while stop < n and is_zero(stop):
                stop += 1
            if (
                stop - start >= settings.min_points
                and max(t[start:stop]) - min(t[start:stop]) >= settings.min_rt_span_k
            ):
                labels[start:stop] = [("RT", None)] * (stop - start)
            start = stop
        start = 0
        while start < n:
            if labels[start][0] == "RT" or not (
                math.isfinite(t[start]) and math.isfinite(b[start])
            ):
                start += 1
                continue
            stop = start + 1
            low = high = t[start]
            while (
                stop < n
                and labels[stop][0] != "RT"
                and math.isfinite(t[stop])
                and math.isfinite(b[stop])
            ):
                next_low, next_high = min(low, t[stop]), max(high, t[stop])
                if next_high - next_low > 2 * settings.temperature_tolerance_k:
                    break
                low, high = next_low, next_high
                stop += 1
            fields = b[start:stop]
            if (
                stop - start >= settings.min_points
                and max(fields) - min(fields) >= settings.min_field_span_oe
                and max(abs(v) for v in fields) > settings.zero_field_oe
            ):
                center = median(t[start:stop])
                labels[start:stop] = [("Field", center)] * (stop - start)
            start = stop
        start = 0
        while start < n:
            stop = start + 1
            while stop < n and labels[stop] == labels[start]:
                stop += 1
            kind, center = labels[start]
            segments.append(Segment(source, start, stop, kind, center))
            start = stop
    return ElectricalPlan(
        data,
        _group_field_segments(segments, settings.temperature_tolerance_k),
        settings,
    )
