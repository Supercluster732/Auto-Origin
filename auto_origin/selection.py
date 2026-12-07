"""Explicit decisions for repeated electrical acquisition segments."""

from dataclasses import dataclass, field, replace

from .cleaning import data_signatures
from .electrical import ElectricalPlan, field_column
from .hall import sweep_runs


def segment_key(segment):
    return (segment.source, segment.start, segment.stop)


def branch_ranges(plan, segment):
    item = plan.data[segment.source]
    column = field_column(item)
    fields = [float(row[column]) for row in item.rows[segment.start : segment.stop]]
    return [
        (segment.start + a, segment.start + b, fields[a], fields[b - 1])
        for _, a, b in sweep_runs(fields)
    ]


def kept_segments(plan, segment, discarded):
    if not discarded:
        return [segment]
    pieces = []
    for i, (start, stop, _, _) in enumerate(branch_ranges(plan, segment)):
        if i in discarded:
            continue
        if pieces and pieces[-1].stop == start + 1:
            pieces[-1] = replace(pieces[-1], stop=stop)
        else:
            pieces.append(replace(segment, start=start, stop=stop))
    return pieces


def review_groups(plan):
    groups = {}
    for segment in plan.segments:
        if segment.kind == "Field":
            label = f"{segment.temperature:g} K 扫场"
        elif segment.kind == "RT":
            # Review all RT runs together; overlapping temperature coverage is
            # only a candidate duplicate, never evidence for automatic deletion.
            label = "RT（检查温区是否重复）"
        else:
            continue
        groups.setdefault(label, []).append(segment)
    return groups


@dataclass
class SegmentSelection:
    signatures: tuple[str, ...]
    settings: object
    decisions: dict[tuple[int, int, int], bool]

    discarded: dict = field(default_factory=dict)

    def validate(self, data, plan):
        keys = {segment_key(s) for s in plan.segments if s.kind != "Unassigned"}
        if (
            self.signatures != data_signatures(data)
            or self.settings != plan.settings
            or set(self.decisions) != keys
            or any(type(v) is not bool for v in self.decisions.values())
        ):
            raise ValueError("文件或切割容差已改变，请重新审核多文件 / 重复温度段。")


def select_plan(plan, selection=None):
    if selection is None:
        return plan
    kept = []
    for segment in plan.segments:
        key = segment_key(segment)
        if segment.kind == "Unassigned" or selection.decisions[key]:
            kept.extend(kept_segments(plan, segment, selection.discarded.get(key, ())))
    return ElectricalPlan(plan.data, kept, plan.settings)


def require_review(data, plan, selection):
    if selection is not None:
        selection.validate(data, plan)
    elif any(len(group) > 1 for group in review_groups(plan).values()):
        raise ValueError(
            "发现同温度的多个扫场段或多个 RT 段，请先完成“多文件 / 重复段审核”。"
        )
    return select_plan(plan, selection)
