"""Measured field support of an output curve, in tesla."""

import math
from dataclasses import dataclass

EXTRAPOLATION_LIMIT_OE = 1000


def reaches_extrapolation_limit(distance_oe):
    # An endpoint entered in T can round to just under 1000 Oe on conversion.
    return distance_oe >= EXTRAPOLATION_LIMIT_OE or math.isclose(
        distance_oe, EXTRAPOLATION_LIMIT_OE, rel_tol=0, abs_tol=1e-9
    )


@dataclass(frozen=True)
class FieldRange:
    low: float
    high: float

    @classmethod
    def from_channel(cls, fields_oe, signal):
        valid = [
            x
            for x, y in zip(fields_oe, signal)
            if math.isfinite(x) and math.isfinite(y)
        ]
        if not valid:
            raise ValueError("用于插值的通道缺少有效磁场点。")
        return cls(min(valid) / 10000, max(valid) / 10000)

    def reflected(self):
        return FieldRange(-self.high, -self.low)

    def intersect(self, other):
        return FieldRange(max(self.low, other.low), min(self.high, other.high))

    def outside(self, field):
        # Ignore roundoff from Oe/T conversion and construction of uniform grids.
        return field < self.low - 1e-12 or field > self.high + 1e-12

    def count_outside(self, grid):
        return sum(self.outside(b) for b in grid)

    def extension_oe(self, start_t, end_t):
        return max(0.0, self.low - start_t, end_t - self.high) * 10000

    def validate_grid(self, start_t, end_t, source):
        distance = self.extension_oe(start_t, end_t)
        if reaches_extrapolation_limit(distance):
            raise ValueError(
                f"{source} 的实测支持范围为 {self.label}，所选网格最大外推 {distance:.10g} Oe。"
                f"每侧外推必须小于 {EXTRAPOLATION_LIMIT_OE} Oe，请缩小插值范围。"
            )

    @property
    def label(self):
        return f"[{self.low:.8g}, {self.high:.8g}] T"

    def comment(self, outside, total):
        return f"实测支持 {self.label}，外推 {outside}/{total} 点"


def field_legend(entries):
    """Each legend entry carries a range only when its trace uses extrapolation."""
    ranges = {support for _, support in entries if support is not None}
    if not ranges:
        return "\n".join(label for label, _ in entries)
    if len(ranges) == 1:
        lines = [label + (" *" if support else "") for label, support in entries]
        lines.extend((f"* 实测 {next(iter(ranges)).label}", "   区间外为外推"))
    else:
        lines = [
            f"{label}  {support.label}" if support else label
            for label, support in entries
        ]
        lines.append("标注区间外为外推")
    return "\n".join(lines)
