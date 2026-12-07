"""Manual resistance exclusions, with immutable source data and row identities."""

import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import ClassVar

from .core import Measurement

CHANNELS = ("Resistance Ch1 (Ohms)", "Resistance Ch2 (Ohms)")


def data_signatures(data):
    return tuple(
        hashlib.sha256(
            json.dumps([item.headers, item.rows], ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        for item in data
    )


def finite_resistance(item, row, channel):
    if channel not in item.headers:
        return None
    try:
        value = float(item.rows[row][item.headers.index(channel)])
    except (ValueError, TypeError):
        return None
    return value if math.isfinite(value) else None


@dataclass
class CleaningPlan:
    channels: ClassVar[tuple[str, ...]] = CHANNELS
    document_format: ClassVar[str] = "auto-origin-manual-cleaning"
    signatures: tuple[str, ...]
    # Keys retain original, zero-based source and data-row indices.
    excluded: dict[tuple[int, int, str], str] = field(default_factory=dict)

    def validate(self, data):
        if self.signatures != data_signatures(data):
            raise ValueError("剔除记录与当前数据不一致，请重新检查原始文件和文件顺序。")
        for (source, row, channel), reason in self.excluded.items():
            if (
                type(source) is not int
                or not 0 <= source < len(data)
                or type(row) is not int
                or not 0 <= row < len(data[source].rows)
                or channel not in self.channels
                or not isinstance(reason, str)
                or finite_resistance(data[source], row, channel) is None
            ):
                raise ValueError("剔除记录包含无效的文件、数据行或电阻通道。")

    def to_document(self, data):
        self.validate(data)
        return {
            "format": self.document_format,
            "version": 1,
            "sources": [
                {"path": str(item.path), "rows": len(item.rows), "sha256": signature}
                for item, signature in zip(data, self.signatures)
            ],
            "excluded": [
                {
                    "source": source + 1,
                    "data_row": row + 1,
                    "channel": channel,
                    "original_value": data[source].rows[row][
                        data[source].headers.index(channel)
                    ],
                    "reason": reason,
                }
                for (source, row, channel), reason in sorted(self.excluded.items())
            ],
        }

    @classmethod
    def from_document(cls, document, data):
        try:
            if document["format"] != cls.document_format or document["version"] != 1:
                raise ValueError
            excluded = {}
            for record in document["excluded"]:
                if (
                    type(record["source"]) is not int
                    or type(record["data_row"]) is not int
                ):
                    raise ValueError
                key = (record["source"] - 1, record["data_row"] - 1, record["channel"])
                if key in excluded:
                    raise ValueError
                excluded[key] = record["reason"]
            result = cls(tuple(s["sha256"] for s in document["sources"]), excluded)
            result.validate(data)
            return result
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise ValueError("剔除记录格式无效，或与当前文件内容/顺序不匹配。") from exc


def apply_cleaning(data, plan=None):
    """Mask excluded resistance cells only; preserve coordinates and row order."""
    if plan is None:
        return data
    plan.validate(data)
    result = [
        Measurement(d.path, d.headers, d.rows.copy(), d.encoding, d.temperature)
        for d in data
    ]
    changed_rows = set()
    for source, row, channel in plan.excluded:
        if (source, row) not in changed_rows:
            result[source].rows[row] = result[source].rows[row].copy()
            changed_rows.add((source, row))
        result[source].rows[row][result[source].headers.index(channel)] = ""
    return result


class CleaningEditor:
    """Draft edits are transactional and do not alter the applied plan."""

    def __init__(self, data, previous=None, plan_type=CleaningPlan):
        self.plan_type = plan_type
        self.data = data
        self.signatures = data_signatures(data)
        if previous is not None:
            previous.validate(data)
        self.excluded = dict(previous.excluded) if previous else {}
        self.undo_stack = []
        self.redo_stack = []

    def plan(self):
        return self.plan_type(self.signatures, dict(self.excluded))

    def replace(self, excluded):
        changes = [
            (key, self.excluded.get(key), excluded.get(key))
            for key in self.excluded.keys() | excluded.keys()
            if self.excluded.get(key) != excluded.get(key)
        ]
        if changes:
            self._apply(changes, True)
            self.undo_stack.append(changes)
            self.redo_stack.clear()
        return len(changes)

    def mark(self, source, rows, channels, reason="", *, restore=False):
        updated = dict(self.excluded)
        for row in rows:
            if not 0 <= row < len(self.data[source].rows):
                raise ValueError("原始数据行超出文件范围。")
            for channel in channels:
                key = (source, row, channel)
                if restore:
                    updated.pop(key, None)
                elif finite_resistance(self.data[source], row, channel) is not None:
                    updated[key] = reason.strip()
        return self.replace(updated)

    def _apply(self, changes, forward):
        for key, before, after in changes:
            value = after if forward else before
            if value is None:
                self.excluded.pop(key, None)
            else:
                self.excluded[key] = value

    def undo(self):
        if self.undo_stack:
            changes = self.undo_stack.pop()
            self._apply(changes, False)
            self.redo_stack.append(changes)

    def redo(self):
        if self.redo_stack:
            changes = self.redo_stack.pop()
            self._apply(changes, True)
            self.undo_stack.append(changes)


def parse_row_selection(text, count):
    """Convert explicit 1-based row lists/ranges to original row indices."""
    rows = set()
    for part in text.replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        endpoints = part.split("-")
        if len(endpoints) == 1:
            start = stop = int(endpoints[0])
        elif len(endpoints) == 2:
            start, stop = map(int, endpoints)
        else:
            raise ValueError("行号示例：1501,1505-1510；从数据区第 1 行计数。")
        if not 1 <= start <= stop <= count:
            raise ValueError(f"行号必须在 1–{count} 范围内，且起点不大于终点。")
        rows.update(range(start - 1, stop))
    return rows
