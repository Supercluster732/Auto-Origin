from dataclasses import replace

import pytest

from auto_origin.hall import HallSettings
from auto_origin.hall import physical_columns as hall_columns
from auto_origin.mr import MRSettings
from auto_origin.mr import physical_columns as mr_columns


def columns(values):
    cols = [[] for _ in range(26)]
    cols[8] = cols[10] = [-10000, 0, 10000]
    cols[9] = list(values)
    cols[13] = list(reversed(values))
    return cols


def test_hall_uses_physical_width_for_through_thickness_voltage():
    settings = HallSettings(thickness_mm=0.05, width_mm=1, slope=0)
    out, inside = columns([-0.001, 0, 0.001]), columns([-0.001, 0, 0.001])
    hall_columns(out, settings, True)
    hall_columns(inside, replace(settings, geometry_mode="in_plane"), True)
    assert out[19] == pytest.approx([-5, 0, 5])
    assert inside[19] == pytest.approx([-100, 0, 100])
    # Changing the unused physical thickness cannot alter this component.
    again = columns([-0.001, 0, 0.001])
    hall_columns(
        again, replace(settings, geometry_mode="in_plane", thickness_mm=0.2), True
    )
    assert again[19] == inside[19]


def test_mr_cross_section_stays_fixed_when_field_rotates():
    settings = MRSettings(thickness_mm=0.05, width_mm=1, length_mm=2)
    out, inside = columns([0.011, 0.010, 0.011]), columns([0.011, 0.010, 0.011])
    mr_columns(out, settings, True)
    mr_columns(inside, replace(settings, geometry_mode="in_plane"), True)
    assert out[19] == pytest.approx([27.5, 25, 27.5])
    assert inside[19] == out[19]
    assert inside[20] == out[20]


def test_in_plane_cannot_export_without_width():
    with pytest.raises(ValueError, match="宽度"):
        HallSettings(thickness_mm=0.1, geometry_mode="in_plane", slope=0).validate()
    HallSettings(width_mm=1, geometry_mode="in_plane", slope=0).validate()
    with pytest.raises(ValueError, match="构型"):
        MRSettings(geometry_mode="unknown").validate(preview=True)


def test_origin_formula_uses_same_in_plane_factor(monkeypatch):
    from types import SimpleNamespace

    from auto_origin import hall_origin

    formulas = {}
    sheet = SimpleNamespace(
        from_list=lambda *a, **k: None,
        set_label=lambda *a: None,
        set_formula=lambda col, value: formulas.update({col: value}),
    )
    monkeypatch.setattr(
        hall_origin, "calculate_branches", lambda *args: columns([-0.001, 0, 0.001])
    )
    item = SimpleNamespace(single=True, down=([1], [1]), up=([], []), note="test")
    result = hall_origin.calculate_sheet(
        sheet, item, HallSettings(width_mm=1, geometry_mode="in_plane", slope=0)
    )
    assert result["columns"][19] == pytest.approx([-100, 0, 100])
    factor = float(formulas[19].split("*")[-1]) * 1000000
    assert factor == pytest.approx(100000)
    assert formulas[20] == "col(T)-(0)*col(R)"
