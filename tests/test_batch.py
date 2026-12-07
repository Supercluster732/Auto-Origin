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


@pytest.mark.parametrize("kind", ["MH", "MT"])
def test_only_selected_magnetic_files_and_coordinates_are_required(tmp_path, kind):
    from auto_origin.core import calculate_sample
    from auto_origin.magnetism import calculate_columns, select_magnetic
    from auto_origin.mt import calculate_mt_columns

    mh = tmp_path / "M-H-2K.dat"
    mt = tmp_path / "FC-500Oe.dat"
    picked, ignored, coordinate, calculate = (
        (mh, mt, "Magnetic Field (Oe)", calculate_columns)
        if kind == "MH" else (mt, mh, "Temperature (K)", calculate_mt_columns)
    )
    ignored.write_text("invalid DAT")
    picked.write_text(f"[Data]\n{coordinate},Moment (emu)\n100,0.01\n")
    data = load_all([ignored, picked], {kind})
    assert [d.path for d in data] == [picked]
    sample = calculate_sample("Fe", "1", "mg")
    assert calculate(data[0], sample, select_magnetic(sample, "Fe"))[0] == [100]
