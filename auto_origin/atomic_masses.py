"""User-supplied atomic weights, in atomic-number order, H through Bi."""

import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def atomic_masses() -> dict[int, Decimal]:
    lines = (
        (Path(__file__).parent / "data" / "mass.txt")
        .read_text(encoding="utf-8-sig")
        .splitlines()
    )
    values = []
    for line in lines:
        if not line.strip():
            continue
        match = re.fullmatch(
            r"原子量（相对原子质量）：\s*(\d+(?:\.\d+)?)\s*\(g/mol\)", line.strip()
        )
        if not match:
            raise ValueError("内置 mass.txt 格式错误。")
        values.append(Decimal(match[1]))
    if len(values) != 83 or any(value <= 0 for value in values):
        raise ValueError("内置质量表应包含 H 至 Bi 的 83 项正数。")
    return dict(enumerate(values, 1))


def molar_mass_from_atoms(atoms) -> float:
    masses = atomic_masses()
    total = Decimal(0)
    for atom, count in atoms.items():
        if atom.number not in masses or getattr(atom, "isotope", None) is not None:
            raise ValueError(
                f"提供的 mass.txt 未包含 {atom} 的质量，不能用其他质量表代替。"
            )
        total += masses[atom.number] * Decimal(str(count))
    return float(total)
