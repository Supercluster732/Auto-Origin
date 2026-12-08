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


def selection_audit(plan, selection, active_kinds):
    """Partition original data rows exactly as exported, including shared turns."""
    for segment in plan.segments:
        key = segment_key(segment)
        if segment.kind == "Unassigned":
            decision = "Unassigned"
        elif segment.kind not in active_kinds:
            decision = "Unselected"
        elif not selection.decisions[key]:
            decision = "Exclude"
        else:
            decision = "Keep"
        discarded = selection.discarded.get(key, ()) if decision == "Keep" else ()
        if not discarded:
            yield segment, segment.start, segment.stop, decision, ""
            continue
        branches = ", ".join(str(i + 1) for i in sorted(discarded))
        cursor = segment.start
        for kept in kept_segments(plan, segment, discarded):
            if cursor < kept.start:
                yield segment, cursor, kept.start, "Exclude", branches
            yield segment, kept.start, kept.stop, "Keep", branches
            cursor = kept.stop
        if cursor < segment.stop:
            yield segment, cursor, segment.stop, "Exclude", branches


SEGMENT_KINDS = frozenset(("RT", "Field"))


def normalize_kinds(kinds=None):
    if kinds is None:
        return SEGMENT_KINDS
    normalized = frozenset(kinds)
    if not normalized.issubset(SEGMENT_KINDS):
        raise ValueError(f"未知的电学分段类型：{sorted(normalized - SEGMENT_KINDS)}。")
    return normalized


def review_groups(plan, kinds=None):
    allowed = normalize_kinds(kinds)
    groups = {}
    for segment in plan.segments:
        if segment.kind not in allowed:
            continue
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

    def validate(self, data, plan, kinds=None):
        allowed = normalize_kinds(kinds)
        all_keys = {segment_key(s) for s in plan.segments if s.kind != "Unassigned"}
        required_keys = {segment_key(s) for s in plan.segments if s.kind in allowed}
        if (
            self.signatures != data_signatures(data)
            or self.settings != plan.settings
            or not set(self.decisions).issubset(all_keys)
            or not set(self.discarded).issubset(all_keys)
            or any(type(v) is not bool for v in self.decisions.values())
        ):
            raise ValueError("文件或切割容差已改变，请重新审核多文件 / 重复温度段。")
        if not required_keys.issubset(self.decisions):
            raise ValueError(
                "所选处理项目包含尚未审核的分段，请重新打开“多文件 / 重复段审核”确认。"
            )


def select_plan(plan, selection=None, kinds=None):
    allowed = normalize_kinds(kinds)
    if selection is None and allowed == SEGMENT_KINDS:
        return plan
    kept = []
    for segment in plan.segments:
        key = segment_key(segment)
        if segment.kind == "Unassigned":
            kept.append(segment)
        elif segment.kind not in allowed:
            continue
        elif selection is None or selection.decisions[key]:
            kept.extend(
                kept_segments(
                    plan,
                    segment,
                    selection.discarded.get(key, ()) if selection else (),
                )
            )
    return ElectricalPlan(plan.data, kept, plan.settings)


def require_review(data, plan, selection, kinds=None):
    if selection is not None:
        selection.validate(data, plan, kinds=kinds)
    elif any(len(group) > 1 for group in review_groups(plan, kinds=kinds).values()):
        raise ValueError(
            "发现同温度的多个扫场段或多个 RT 段，请先完成“多文件 / 重复段审核”。"
        )
    return select_plan(plan, selection, kinds=kinds)
