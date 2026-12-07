"""Field-cooled / zero-field-cooled temperature scans."""

import math
import re
from dataclasses import dataclass
from pathlib import Path

from .core import Measurement, Sample, read_dat
from .magnetism import MagneticSelection, normalized_moment


@dataclass(frozen=True)
class MTInfo:
    protocol: str
    field_oe: float

    @property
    def name(self):
        return f"{self.protocol}-{self.field_oe:g}Oe"


def mt_info(path: Path) -> MTInfo:
    match = re.match(
        r"^(ZFC|FC)(?:[-_]|\s+)\s*([+-]?\d+(?:\.\d+)?)\s*Oe(?=$|[_\s-])",
        Path(path).stem,
        re.IGNORECASE,
    )
    if not match:
        raise ValueError(
            f"{Path(path).name}：无法识别 FC/ZFC 和测试场，请使用 ZFC-500Oe-M-T-2-300K.dat 等命名。"
        )
    field = float(match[2])
    if not math.isfinite(field) or field == 0:
        raise ValueError(
            "测试场必须为非零有限数值（Oe），否则无法计算 χ。ZFC 指冷却方式，并不代表测量场为零。"
        )
    return MTInfo(match[1].upper(), field)


def discover_mt(folder: Path) -> list[Path]:
    return sorted(
        p
        for p in Path(folder).iterdir()
        if p.is_file()
        and p.suffix.lower() == ".dat"
        and re.match(r"^(ZFC|FC)(?=[_\s-])", p.stem, re.IGNORECASE)
    )


def sort_mt(data: list[Measurement]) -> list[Measurement]:
    seen = set()
    for item in data:
        info = mt_info(item.path)
        key = (info.protocol, info.field_oe)
        if key in seen:
            raise ValueError(
                f"{info.name} 有多个文件，请为每种冷却方式/测试场选择一个文件，避免覆盖或混合扫描。"
            )
        seen.add(key)
    return sorted(
        data,
        key=lambda item: (
            mt_info(item.path).field_oe,
            mt_info(item.path).protocol != "ZFC",
        ),
    )


def load_mt(paths: list[Path]) -> list[Measurement]:
    return sort_mt(
        [
            read_dat(p, required={"Temperature (K)", "Moment (emu)"})
            for p in dict.fromkeys(Path(p).resolve() for p in paths)
        ]
    )


def calculate_mt_columns(
    item: Measurement, sample: Sample, magnetic: MagneticSelection
) -> list[list[float]]:
    info = mt_info(item.path)
    moment, molar, per_atom, bohr = normalized_moment(item, sample, magnetic)
    temperature = item.column(item.headers.index("Temperature (K)"))
    chi = [value / info.field_oe for value in per_atom]
    inverse = [
        1 / value if math.isfinite(value) and value != 0 else math.nan for value in chi
    ]
    chi_t = [x * t for x, t in zip(chi, temperature)]
    return [temperature, moment, molar, per_atom, chi, inverse, bohr, chi_t]
