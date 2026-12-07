from decimal import Decimal

import pytest

from auto_origin.atomic_masses import atomic_masses
from auto_origin.core import calculate_sample
from auto_origin.labels import summary_labels


def test_supplied_mass_order_and_precision():
    masses = atomic_masses()
    assert len(masses) == 83
    assert masses[1] == Decimal("1.00797094202593")
    assert masses[26] == Decimal("55.8451436425238")
    assert masses[62] == Decimal("150.364653219894")
    assert masses[83] == Decimal("208.980398587653")
    sample = calculate_sample("Fe2O3", "10", "mg")
    expected = 2 * Decimal("55.8451436425238") + 3 * Decimal("15.9994049240801")
    assert sample.molar_mass == float(expected)
    assert sample.moles == 0.01 / float(expected)


def test_missing_mass_no_fallback():
    with pytest.raises(ValueError, match="未包含"):
        calculate_sample("UO2", "10", "mg")


def test_reference_mh():
    names, units, comments = summary_labels("MH", 2, None, None, "Sm")
    assert names == [
        "Magnetic Field",
        "Magnetic Field",
        "Moment",
        "Molar Magnetization",
        "Magnetization",
        "Magnetization",
    ]
    assert units == ["Oe", "T", "emu", "emu/mol", "emu/(mol · Sm)", "μB/Sm"]
    assert comments == ["", "", "2K", "per f.u.", "2K", "2K"]


def test_reference_mt():
    names, units, comments = summary_labels("MT", None, "ZFC", 500, "Fe")
    assert names == [
        "Temperature",
        "Moment",
        "Molar Magnetization",
        "Magnetization",
        "χ",
        "1/χ",
        "Magnetization",
        "χT",
    ]
    assert comments == [
        "",
        "ZFC-0.05T",
        "per f.u.",
        "ZFC-0.05T",
        "ZFC-0.05T",
        "ZFC-0.05T",
        "ZFC-0.05T",
        "ZFC-0.05T",
    ]
    assert units == [
        "K",
        "emu",
        "emu/mol",
        "emu/(mol · Fe)",
        "emu/(mol · Oe · Fe)",
        "(mol · Oe · Fe)/emu",
        "μB/Fe",
        "emu·K/(mol · Oe · Fe)",
    ]


@pytest.mark.parametrize("elements", ["Sm", "Fe", "Eu", "Fe+Co"])
@pytest.mark.parametrize("mode", ["MH", "MT"])
def test_selected_atom_labels_and_sample_comments(elements, mode):
    sample = calculate_sample("Fe2O3", "10", "mg")
    names, units, comments = summary_labels(
        mode, 2, "FC", 1000, elements, sample=sample
    )
    atom = f"({elements})" if "+" in elements else elements
    assert f"μB/{atom}" in units
    assert f"emu/(mol · {atom})" in units
    assert len(names) == len(units) == len(comments) == (6 if mode == "MH" else 8)
    condition = "2K" if mode == "MH" else "FC-0.1T"
    assert comments[2 if mode == "MH" else 1] == condition + "-Fe2O3-0.01g"
    assert all("3+" not in comment for comment in comments)
