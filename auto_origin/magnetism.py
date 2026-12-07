"""Candidate elements; magnetic state still depends on valence and spin."""

import math
from dataclasses import dataclass

import periodictable

from .core import Measurement, Sample

MAGNETIC_ELEMENTS = {
    **dict.fromkeys(
        "Ti V Cr Mn Fe Co Ni Cu Zr Nb Mo Tc Ru Rh Pd Hf Ta W Re Os Ir Pt".split(),
        "过渡金属候选",
    ),
    **dict.fromkeys("Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb".split(), "稀土候选"),
    **dict.fromkeys("U Np Pu Am Cm Bk Cf Es Fm Md No".split(), "锕系候选"),
}


def composition(sample: Sample) -> dict[str, float]:
    return {
        atom.symbol: float(count)
        for atom, count in periodictable.formula(sample.formula).atoms.items()
    }


def candidates(sample: Sample) -> dict[str, float]:
    return {
        symbol: count
        for symbol, count in composition(sample).items()
        if symbol in MAGNETIC_ELEMENTS
    }


@dataclass(frozen=True)
class MagneticSelection:
    elements: tuple[str, ...]
    count: float


def select_magnetic(sample: Sample, selection: str = "") -> MagneticSelection:
    atoms = composition(sample)
    possible = candidates(sample)
    symbols = tuple(
        dict.fromkeys(
            s.strip() for s in selection.replace("，", ",").split(",") if s.strip()
        )
    )
    if not symbols:
        if len(possible) != 1:
            raise ValueError(
                "请指定磁性元素（多个用逗号分隔）；候选为："
                + (", ".join(possible) or "无，请依据样品手动输入元素")
            )
        symbols = tuple(possible)
    if any(symbol not in atoms for symbol in symbols):
        raise ValueError("磁性元素必须存在于当前化学式中，使用元素符号，例如 Sm。")
    count = sum(atoms[symbol] for symbol in symbols)
    if not math.isfinite(count) or count <= 0:
        raise ValueError("每分子式磁性原子数必须为有限正数。")
    return MagneticSelection(symbols, count)


def validate_temperatures(data: list[Measurement]) -> None:
    seen = set()
    for item in data:
        if item.temperature is None:
            raise ValueError(
                f"{item.path.name}：无法识别温度，请使用 M-H-xK.dat 文件名。"
            )
        if item.temperature in seen:
            raise ValueError(
                f"{item.temperature:g} K 有多个文件。请为每个温度选择一个有效文件，避免混合不同扫描。"
            )
        seen.add(item.temperature)


def normalized_moment(
    item: Measurement, sample: Sample, magnetic: MagneticSelection
) -> list[list[float]]:
    if (
        not math.isfinite(sample.moles)
        or sample.moles <= 0
        or not math.isfinite(magnetic.count)
        or magnetic.count <= 0
    ):
        raise ValueError("mol 数和磁性原子数必须为有限正数。")
    moment = item.column(item.headers.index("Moment (emu)"))
    molar = [value / sample.moles for value in moment]
    per_atom = [value / magnetic.count for value in molar]
    return [moment, molar, per_atom, [v / 5585 for v in per_atom]]


def calculate_columns(
    item: Measurement, sample: Sample, magnetic: MagneticSelection
) -> list[list[float]]:
    normalized = normalized_moment(item, sample, magnetic)
    field = item.column(item.headers.index("Magnetic Field (Oe)"))
    return [field, [v / 10000 for v in field], *normalized]
