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


def _run_rt_geometry_dialog_check():
    import tkinter as tk
    from pathlib import Path
    from unittest.mock import patch

    from auto_origin.core import Measurement
    from auto_origin.electrical import preprocess
    from auto_origin.geometry_gui import GeometryDialog
    from auto_origin.hall_gui import MRDialog

    root = tk.Tk()
    root.withdraw()
    try:
        rt_dialog = GeometryDialog(
            root, "out_of_plane", "0.1", "", "", is_rt=True
        )
        rt_dialog.window.withdraw()
        assert "RT 纵向电阻率" in rt_dialog.formula.get()
        rt_dialog.confirmed.set(True)
        with patch("auto_origin.geometry_gui.messagebox.showerror") as err:
            rt_dialog.apply()
            err.assert_called_once()
            assert rt_dialog.result is None
        rt_dialog.values[1].set("1.2")
        rt_dialog.values[2].set("2.4")
        rt_dialog.apply()
        assert rt_dialog.result == ("out_of_plane", "0.1", "1.2", "2.4")

        # Partial Hall-only geometry passed to MRDialog must not mark geometry confirmed.
        item = Measurement(
            Path("mr.dat"),
            ["Temperature (K)", "Field (Oe)", "Resistance Ch1 (Ohms)"],
            [["2", str(b), "10"] for b in [90000, 45000, 0, -45000, -90000]],
            "utf-8",
            None,
        )
        mr_dialog = MRDialog(
            root, preprocess([item]), geometry=("out_of_plane", "0.1", "", "")
        )
        mr_dialog.window.withdraw()
        assert not mr_dialog.geometry_confirmed
        mr_dialog.close()
    finally:
        root.destroy()


def test_geometry_ready_and_rt_dialog_requirements():
    import subprocess
    import sys

    from auto_origin.geometry_gui import geometry_ready

    assert geometry_ready(None, rt=False, mr=False, hall=False)
    assert not geometry_ready(None, hall=True)
    assert not geometry_ready(None, rt=True)
    assert not geometry_ready(None, mr=True)

    hall_oop = ("out_of_plane", "0.1", "", "")
    assert geometry_ready(hall_oop, hall=True)
    assert not geometry_ready(hall_oop, mr=True)
    assert not geometry_ready(hall_oop, rt=True)
    assert not geometry_ready(hall_oop, hall=True, rt=True)

    hall_ip = ("in_plane", "", "1.2", "")
    assert geometry_ready(hall_ip, hall=True)
    assert not geometry_ready(("out_of_plane", "", "1.2", ""), hall=True)
    assert not geometry_ready(hall_ip, rt=True)

    full_dims = ("out_of_plane", "0.1", "1.2", "2.4")
    assert geometry_ready(full_dims, rt=True)
    assert geometry_ready(full_dims, mr=True)
    assert geometry_ready(full_dims, rt=True, mr=True, hall=True)

    subprocess.run(
        [
            sys.executable,
            "-c",
            "from tests.test_geometry import _run_rt_geometry_dialog_check; _run_rt_geometry_dialog_check()",
        ],
        check=True,
    )
