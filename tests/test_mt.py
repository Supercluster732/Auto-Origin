import math
from pathlib import Path

import pytest

from auto_origin.core import Sample
from auto_origin.magnetism import MagneticSelection
from auto_origin.mt import calculate_mt_columns, discover_mt, load_mt, mt_info, sort_mt
from auto_origin.origin import import_measurements


@pytest.mark.parametrize(
    "name,protocol,field",
    [
        ("ZFC-500Oe-M-T-2-300K.dat", "ZFC", 500),
        ("FC-1000Oe-M-T-2-300K.dat", "FC", 1000),
        ("fc-2.5oe.dat", "FC", 2.5),
        ("FC--500Oe-M-T.dat", "FC", -500),
    ],
)
def test_filename(name, protocol, field):
    result = mt_info(Path(name))
    assert (result.protocol, result.field_oe) == (protocol, field)


@pytest.mark.parametrize(
    "name", ["M-H-2K.dat", "ZFC-M-T-2-300K.dat", "FC-500T.dat", "ZFC-0Oe.dat"]
)
def test_invalid_field(name):
    with pytest.raises(ValueError):
        mt_info(Path(name))


def test_calculation_zero_missing_and_nominal_field(magnetic_dir):
    data = load_mt(discover_mt((magnetic_dir / "mt")))
    assert [mt_info(d.path).protocol for d in data] == ["ZFC", "FC"]
    sample = Sample("Fe2O3", 0.159687, 159.687, 0.001)
    columns = calculate_mt_columns(data[0], sample, MagneticSelection(("Fe",), 2))
    assert [col[0] for col in columns] == pytest.approx(
        [2, -0.002, -2, -1, -0.002, -500, -1 / 5585, -0.004]
    )
    assert columns[0] == [2, 10, 100, 300]
    assert columns[4][1] == 0
    assert math.isnan(columns[5][1])
    assert all(math.isnan(columns[i][2]) for i in range(1, 8))
    # Different nominal field must change chi, regardless of actual field column.
    data[0].path = Path("ZFC-1000Oe.dat")
    changed = calculate_mt_columns(data[0], sample, MagneticSelection(("Fe",), 2))
    assert changed[4][0] == columns[4][0] / 2
    assert changed[5][0] == columns[5][0] * 2


def test_discovery_and_duplicates(tmp_path, magnetic_dir):
    for name in ["FC-500Oe.dat", "ZFC-500Oe.DAT", "ZFC-500Oe.dat.gph", "M-H-2K.dat"]:
        (tmp_path / name).touch()
    assert len(discover_mt(tmp_path)) == 2
    data = load_mt(discover_mt((magnetic_dir / "mt")))
    with pytest.raises(ValueError, match="多个"):
        sort_mt([data[0], data[0]])
    with pytest.raises(ValueError, match="切换"):
        import_measurements(data, Sample("Fe2O3", 1, 159.687, 1 / 159.687))
