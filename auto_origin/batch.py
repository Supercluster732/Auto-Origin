"""One selection and shared sample settings for MH and MT."""

import re
from pathlib import Path

from .core import Measurement, discover, read_dat
from .magnetism import validate_temperatures
from .mt import discover_mt, sort_mt


def measurement_kind(path: Path, *, strict=True) -> str | None:
    if re.match(r"^(ZFC|FC)[_\s-]", path.stem, re.IGNORECASE):
        return "MT"
    if re.match(r"^m[\s_-]*h", path.stem, re.IGNORECASE):
        return "MH"
    if strict:
        raise ValueError(f"{path.name}：无法识别类型，请使用 M-H-xK 或 ZFC/FC-xOe 文件名。")
    return None


def discover_all(folder: Path) -> list[Path]:
    return sorted(set(discover(folder) + discover_mt(folder)))


def group_measurements(data: list[Measurement]) -> dict[str, list[Measurement]]:
    groups = {"MH": [], "MT": []}
    for item in data:
        groups[measurement_kind(item.path)].append(item)
    validate_temperatures(groups["MH"])
    groups["MH"].sort(key=lambda item: item.temperature)
    groups["MT"] = sort_mt(groups["MT"])
    return {kind: items for kind, items in groups.items() if items}


def load_all(paths: list[Path], kinds=None) -> list[Measurement]:
    data = []
    for path in dict.fromkeys(Path(p).resolve() for p in paths):
        kind = measurement_kind(path, strict=kinds is None)
        if kinds is None or kind in kinds:
            coordinate = "Magnetic Field (Oe)" if kind == "MH" else "Temperature (K)"
            data.append(read_dat(path, required={coordinate, "Moment (emu)"}))
    return [item for group in group_measurements(data).values() for item in group]
