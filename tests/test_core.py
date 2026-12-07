import math

import pytest

from auto_origin.core import calculate_sample, discover, load_batch, read_dat

HEADER = "Comment,Time Stamp (sec),Temperature (K),Magnetic Field (Oe),Moment (emu),M. Std. Err. (emu)\n"
BODY = "[Header]\nINFO,example,SAMPLE_MATERIAL\n[Data]\n" + HEADER


def write(
    tmp_path,
    name="M-H-2K.dat",
    tail=',1,2,-500,-0.002,\n"note, quoted",2,2,500,0.002,1e-6\n',
    encoding="utf-8",
):
    path = tmp_path / name
    path.write_text(BODY + tail, encoding=encoding)
    return path


def test_parser_preserves_source_columns_comments_and_missing(tmp_path):
    path = write(tmp_path)
    before = path.read_bytes()
    result = read_dat(path)
    assert result.rows[1][0] == "note, quoted"
    assert result.column(3) == [-500, 500]
    assert math.isnan(result.column(5)[0])
    assert result.temperature == 2
    assert path.read_bytes() == before


def test_batch_sort_duplicate_temperatures_and_ignore_gph(tmp_path):
    for name in [
        "M-H-100K.dat",
        "M-H-10K_00001.dat",
        "M-H-2K.dat",
        "M-H-10K.dat",
        "M-T.dat",
        "M-H-2K.dat.gph",
    ]:
        write(tmp_path, name)
    result = load_batch(discover(tmp_path))
    assert [d.temperature for d in result] == [2, 10, 10, 100]


@pytest.mark.parametrize("tail", ["", ",1,2,3\n", ",1,2,wrong,3,4\n"])
def test_reject_empty_ragged_invalid_numeric(tmp_path, tail):
    with pytest.raises(ValueError):
        read_dat(write(tmp_path, tail=tail))


def test_missing_marker(tmp_path):
    path = tmp_path / "M-H-2K.dat"
    path.write_text(HEADER)
    with pytest.raises(ValueError, match="Data"):
        read_dat(path)


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16", "gb18030"])
def test_encoding(tmp_path, encoding):
    result = read_dat(write(tmp_path, tail="备注,1,2,3,4,5\n", encoding=encoding))
    assert result.rows[0][0] == "备注"


def test_sample_units_and_fractional_formula():
    a = calculate_sample("H₂O", "18.015", "g")
    b = calculate_sample("H2O", "18015", "mg")
    assert a.moles == pytest.approx(1, rel=1e-4)
    assert a.moles == b.moles
    c = calculate_sample("Ba0.5Sr0.5TiO3", "1", "mg")
    assert c.molar_mass == pytest.approx(
        0.5 * (137.327 + 87.62) + 47.867 + 3 * 15.999, rel=1e-5
    )


@pytest.mark.parametrize(
    "formula,mass",
    [
        ("Ba(Sr,Ca)O3", "1"),
        ("H2O", "nan"),
        ("H2O", "0"),
        ("H2O", "-1"),
        ("Xx2", "1"),
        ("", "1"),
    ],
)
def test_reject_invalid_sample(formula, mass):
    with pytest.raises(ValueError):
        calculate_sample(formula, mass, "mg")
