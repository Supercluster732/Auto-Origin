import pytest

from auto_origin.transport_origin import conductivity


@pytest.mark.parametrize("mode,axis", [("out_of_plane", "y"), ("in_plane", "z")])
@pytest.mark.parametrize("single", [True, False])
def test_sigma_geometry_labels_formulas_and_values(mode, axis, single):
    from types import SimpleNamespace

    from auto_origin.transport_origin import write_sigma

    columns, metadata, comments, formulas = {}, {}, {}, {}
    sheet = SimpleNamespace(
        from_list=lambda col, values, **kw: (
            columns.update({col: values}),
            metadata.update({col: kw}),
        ),
        set_label=lambda col, value, kind: comments.update({col: value}),
        set_formula=lambda col, value: formulas.update({col: value}),
    )
    hall = SimpleNamespace(
        to_list=lambda col: {
            17: [-1, 0, 1],
            19: [4] * 3,
            20: [2] * 3,
            24: [4] * 3,
            25: [2] * 3,
        }[col]
    )
    mr = SimpleNamespace(to_list=lambda col: [-1, 0, 1] if col == 17 else [3] * 3)
    write_sigma(
        SimpleNamespace(add_sheet=lambda name: sheet),
        hall,
        mr,
        single=single,
        geometry_mode=mode,
    )
    assert columns[8] == pytest.approx([12e6] * 3)
    assert columns[9] == pytest.approx([160000] * 3)
    assert columns[10] == pytest.approx([80000] * 3)
    assert metadata[3]["lname"] == f"rho_{axis}x"
    assert metadata[9]["lname"] == f"sigma_x{axis}"
    assert f"rho_{axis}{axis} = rho_xx" in comments[8]
    assert formulas[9] == "1e6*col(D)/(col(B)^2+col(D)^2)"
    if not single:
        assert columns[13] == columns[9]
        assert f"rho_{axis}{axis} = rho_xx" in comments[14]


def test_tensor_units_and_reference_anomalous_denominator():
    xx, xy, ah = conductivity([3], [4], [2])
    assert xx == pytest.approx([12e6])
    assert xy == pytest.approx([160000])
    assert ah == pytest.approx([80000])


def test_hall_sign_and_zero_field():
    xx, xy, ah = conductivity([10, 10], [-2, 0], [-1, 0])
    assert xy[0] < 0 and ah[0] < 0
    assert xx[1] == 1e7 and xy[1] == 0


@pytest.mark.parametrize(
    "values", [([0], [0], [0]), ([1], [float("nan")], [0]), ([1, 2], [1], [1])]
)
def test_reject_invalid_conductivity_input(values):
    with pytest.raises(ValueError):
        conductivity(*values)
