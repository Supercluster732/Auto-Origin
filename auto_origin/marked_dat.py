"""Portable per-channel exclusions stored alongside unchanged measurement cells."""

import csv
from pathlib import Path

from .cleaning import CHANNELS, CleaningPlan, data_signatures
from .core import read_dat

FLAGS = ("Exclude_Ch1", "Exclude_Ch2")
REASONS = ("Exclude_Reason_Ch1", "Exclude_Reason_Ch2")


def marked_plan(data):
    excluded = {}
    for source, item in enumerate(data):
        present = [name in item.headers for name in FLAGS]
        if any(present) and any(
            channel in item.headers and not has_flag
            for channel, has_flag in zip(CHANNELS, present)
        ):
            raise ValueError(
                f"{item.path.name}：坏点标记列不完整，每个实测电阻通道需要对应的 Exclude 列。"
            )
        if not any(present):
            continue
        for row, values in enumerate(item.rows):
            for channel, flag, reason in zip(CHANNELS, FLAGS, REASONS):
                if flag not in item.headers:
                    continue
                value = values[item.headers.index(flag)].strip()
                if value not in ("0", "1"):
                    raise ValueError(
                        f"{item.path.name} 数据行 {row + 1}：{flag} 必须为 0 或 1。"
                    )
                if value == "1":
                    excluded[source, row, channel] = (
                        values[item.headers.index(reason)]
                        if reason in item.headers
                        else ""
                    )
    plan = CleaningPlan(data_signatures(data), excluded)
    plan.validate(data)
    return plan


def save_marked_dat(data, plan, source, destination):
    """Write a new file exclusively, never overwrite an input or existing copy."""
    plan.validate(data)
    destination = Path(destination)
    if destination.suffix.lower() != ".dat":
        raise ValueError("请另存为 .dat 文件。")
    if destination.resolve() in {item.path.resolve() for item in data}:
        raise ValueError("请使用新文件名，不能覆盖原始 DAT。")
    item = data[source]
    current = read_dat(item.path, required={"Temperature (K)"}, allow_plain=True)
    if current.headers != item.headers or current.rows != item.rows:
        raise ValueError("源文件已发生变化，请重新读取后再另存。")
    lines = item.path.read_text(encoding=current.encoding).splitlines()
    marker = next(
        (i for i, line in enumerate(lines) if line.strip().lower() == "[data]"), None
    )
    preamble = lines[:marker] if marker is not None else []
    reserved = set(FLAGS + REASONS)
    original = [i for i, header in enumerate(item.headers) if header not in reserved]
    with destination.open("x", encoding="utf-8-sig", newline="") as stream:
        stream.write("\n".join(preamble + ["[Data]"]) + "\n")
        writer = csv.writer(stream)
        writer.writerow(
            [item.headers[i] for i in original] + list(FLAGS) + list(REASONS)
        )
        for row, values in enumerate(item.rows):
            keys = [(source, row, channel) for channel in CHANNELS]
            writer.writerow(
                [values[i] for i in original]
                + ["1" if key in plan.excluded else "0" for key in keys]
                + [plan.excluded.get(key, "") for key in keys]
            )
    return destination
