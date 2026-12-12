from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass
from pathlib import Path

from .atomic_masses import molar_mass_from_atoms


@dataclass
class Measurement:
    path: Path
    headers: list[str]
    rows: list[list[str]]
    encoding: str
    temperature: float | None
    skipped_timestamp_rows: int = 0

    def column(self, index: int) -> list:
        values = [row[index] for row in self.rows]
        # Comments stay textual; empty numeric cells become Origin missing values.
        if self.headers[index].casefold() == "comment":
            return values
        try:
            return [float(value) if value.strip() else math.nan for value in values]
        except ValueError:
            return values


def _timestamp_only(row: list[str], index: int | None) -> bool:
    if index is None or index >= len(row):
        return False
    if any(cell.strip() for i, cell in enumerate(row) if i != index):
        return False
    try:
        return math.isfinite(float(row[index]))
    except ValueError:
        return False


def read_dat(
    path: Path,
    *,
    required: set[str] | None = None,
    allow_plain: bool = False,
    skip_short_timestamp_rows: bool = False,
) -> Measurement:
    path = Path(path)
    if path.suffix.lower() != ".dat":
        raise ValueError("仅支持 .dat 文件（忽略 .gph）。")
    raw = path.read_bytes()
    encodings = (
        ["utf-16"]
        if raw.startswith((b"\xff\xfe", b"\xfe\xff"))
        else ["utf-8-sig", "gb18030", "cp1252"]
    )
    for encoding in encodings:
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"{path.name}：无法识别文本编码。")
    lines = text.splitlines()
    marker = next(
        (i for i, line in enumerate(lines) if line.strip().casefold() == "[data]"), None
    )
    if marker is None and not allow_plain:
        raise ValueError(f"{path.name}：缺少 [Data] 标记。")
    reader = csv.reader(
        io.StringIO("\n".join(lines[marker + 1 :] if marker is not None else lines)),
        strict=True,
    )
    headers = next((row for row in reader if any(c.strip() for c in row)), [])
    headers = [cell.strip() for cell in headers]
    if required is None:
        required = {"Temperature (K)", "Magnetic Field (Oe)", "Moment (emu)"}
    if not required.issubset(headers):
        raise ValueError(
            f"{path.name}：缺少列 {', '.join(sorted(required - set(headers)))}。"
        )
    timestamp_index = None
    if skip_short_timestamp_rows:
        indices = [
            i
            for i, name in enumerate(headers)
            if name.casefold() in ("time stamp (s)", "time stamp (sec)")
        ]
        if len(indices) == 1:
            timestamp_index = indices[0]
    rows = []
    skipped = 0
    for row in reader:
        if not row or not any(cell.strip() for cell in row):
            continue
        if len(row) != len(headers):
            # ETO interleaves short timestamp records between channel readings.
            if len(row) < len(headers) and _timestamp_only(row, timestamp_index):
                skipped += 1
                continue
            line = reader.line_num + (marker + 1 if marker is not None else 0)
            raise ValueError(
                f"{path.name}：原文件第 {line} 行列数不一致"
                f"（表头 {len(headers)} 列，此行 {len(row)} 列）。"
            )
        for name in required:
            value = row[headers.index(name)].strip()
            if value:
                try:
                    number = float(value)
                except ValueError as exc:
                    raise ValueError(
                        f"{path.name}：{name} 包含非数值 {value!r}。"
                    ) from exc
                if math.isinf(number):
                    raise ValueError(f"{path.name}：{name} 包含无穷值。")
        rows.append(row)
    if not rows:
        if skipped:
            raise ValueError(f"{path.name}：仅有 {skipped} 行时间戳，没有测量数据。")
        raise ValueError(f"{path.name}：只有表头，没有测量数据。")
    match = re.search(r"(\d+(?:\.\d+)?)\s*K(?:\b|_)", path.stem, re.I)
    temperature = float(match[1]) if match else None
    return Measurement(path.resolve(), headers, rows, encoding, temperature, skipped)


def discover(folder: Path) -> list[Path]:
    """Only MH names by default: never silently mix MT files into an MH batch."""
    paths = [
        p
        for p in Path(folder).iterdir()
        if p.is_file()
        and p.suffix.lower() == ".dat"
        and re.match(r"m[\s_-]*h", p.stem, re.I)
    ]
    return sorted(paths, key=lambda p: p.name.casefold())


def load_batch(paths: list[Path]) -> list[Measurement]:
    data = [
        read_dat(p, required={"Magnetic Field (Oe)", "Moment (emu)"})
        for p in dict.fromkeys(Path(p).resolve() for p in paths)
    ]
    return sorted(
        data,
        key=lambda d: (
            d.temperature if d.temperature is not None else math.inf,
            d.path.name.casefold(),
        ),
    )


@dataclass
class Sample:
    formula: str
    mass_g: float
    molar_mass: float
    moles: float


def calculate_sample(formula: str, mass: str, unit: str) -> Sample:
    import periodictable

    formula = formula.strip().translate(str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789"))
    if not formula or not re.fullmatch(r"[A-Za-z0-9().]+", formula):
        raise ValueError(
            "请输入明确计量的化学式，例如 Ba0.5Sr0.5TiO3；不支持逗号、变量或水合物简写。"
        )
    try:
        compound = periodictable.formula(formula)
        mass_g = float(mass) * {"g": 1.0, "mg": 0.001}[unit]
    except Exception as exc:
        raise ValueError("化学式、质量或单位无效。") from exc
    if not compound.atoms or any(n <= 0 for n in compound.atoms.values()):
        raise ValueError("化学式各元素的计量数必须为正。")
    molar_mass = molar_mass_from_atoms(compound.atoms)
    if (
        not math.isfinite(mass_g)
        or mass_g <= 0
        or not math.isfinite(molar_mass)
        or molar_mass <= 0
    ):
        raise ValueError("质量和摩尔质量必须为有限正数。")
    return Sample(formula, mass_g, molar_mass, mass_g / molar_mass)
