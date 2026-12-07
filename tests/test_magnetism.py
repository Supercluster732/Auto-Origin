import math
from pathlib import Path

import pytest

from auto_origin.core import Measurement, calculate_sample, read_dat
from auto_origin.magnetism import (
    calculate_columns,
    candidates,
    select_magnetic,
    validate_temperatures,
)
from auto_origin.origin import column_letter, import_measurements


def test_nested_fractional_counts_and_ambiguous_candidates():
    sample = calculate_sample("Fe2Co3(O0.8S0.2)4", "10", "mg")
    assert candidates(sample) == {"Fe": 2, "Co": 3}
    with pytest.raises(ValueError, match="指定"):
        select_magnetic(sample)
    assert select_magnetic(sample, "Fe").count == 2
    assert select_magnetic(sample, "Fe,Co,Fe").count == 5
    with pytest.raises(ValueError, match="存在"):
        select_magnetic(sample, "Eu")
    nested = calculate_sample("(Fe0.5Co0.5)2O3", "10", "mg")
    assert select_magnetic(nested, "Fe,Co").count == 2


def test_calculation_and_missing():
    sample = calculate_sample("Fe2O3", "159.687", "mg")
    magnetic = select_magnetic(sample)
    assert magnetic.count == 2
    item = Measurement(
        Path("M-H-2K.dat"),
        ["Moment (emu)", "Magnetic Field (Oe)"],
        [["0.02", "10000"], ["", "0"], ["-0.02", "-10000"]],
        "utf-8",
        2,
    )
    a, b, c, d, e, f = calculate_columns(item, sample, magnetic)
    assert a == [10000, 0, -10000]
    assert b == [1, 0, -1]
    assert c[0] == 0.02
    assert d[0] == pytest.approx(0.02 / sample.moles)
    assert e[0] == pytest.approx(d[0] / 2)
    assert f[0] == pytest.approx(e[0] / 5585)
    assert f[2] == -f[0]
    assert all(math.isnan(column[1]) for column in [c, d, e, f])


def test_temperature_conflicts_fail_before_origin(magnetic_dir):
    item = read_dat(magnetic_dir / "M-H-2K.dat")
    with pytest.raises(ValueError, match="多个"):
        validate_temperatures([item, item])
    with pytest.raises(ValueError, match="化学式"):
        import_measurements([item])
    item.temperature = None
    with pytest.raises(ValueError, match="温度"):
        validate_temperatures([item])


def test_column_letters_beyond_z():
    assert [column_letter(i) for i in [0, 7, 25, 26, 28, 32]] == [
        "A",
        "H",
        "Z",
        "AA",
        "AC",
        "AG",
    ]
