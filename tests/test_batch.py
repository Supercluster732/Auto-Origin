import shutil

import pytest

from auto_origin.batch import discover_all, group_measurements, load_all


def test_mixed_discovery(tmp_path, magnetic_dir):
    for source in [magnetic_dir / "M-H-2K.dat", *(magnetic_dir / "mt").glob("*.dat")]:
        shutil.copyfile(source, tmp_path / source.name)
    (tmp_path / "M-H-2K.dat.gph").touch()
    groups = group_measurements(load_all(discover_all(tmp_path)))
    assert {kind: len(items) for kind, items in groups.items()} == {"MH": 1, "MT": 2}
    assert groups["MT"][0].path.name.startswith("ZFC")


def test_mh_only_and_mt_only(magnetic_dir):
    assert list(group_measurements(load_all([magnetic_dir / "M-H-2K.dat"]))) == ["MH"]
    assert list(
        group_measurements(load_all(list((magnetic_dir / "mt").glob("*.dat"))))
    ) == ["MT"]


def test_unknown_filename_rejected(tmp_path, magnetic_dir):
    path = tmp_path / "unknown.dat"
    shutil.copyfile(magnetic_dir / "M-H-2K.dat", path)
    with pytest.raises(ValueError, match="类型"):
        load_all([path])
