"""Origin MR output: native Loess and interpolation followed by symmetric MR."""

from dataclasses import dataclass

from .electrical import ElectricalSettings
from .hall_origin import calculate_branches
from .mr import MRSettings, physical_columns, prepare_mr, zero_formula


@dataclass
class MRJob:
    electrical: ElectricalSettings
    settings: dict[str, MRSettings]
    include_single: bool = True

    def validate(self, plan):
        inputs = prepare_mr(plan, include_single=self.include_single)
        if not inputs and not any(seg.kind == "Field" for seg in plan.segments):
            raise ValueError("未识别到可处理的恒温扫场段。")
        for item in inputs:
            if item.key not in self.settings:
                raise ValueError("数据或切割条件已改变，请重新打开 MR 设置。")
            self.settings[item.key].validate()
            item.validate_grid(self.settings[item.key])
        return inputs


def calculate_sheet(sheet, item, settings, *, preview=False):
    settings.validate(preview=preview)
    cols = calculate_branches(sheet, item, settings)
    details = physical_columns(cols, settings, item.single)
    labels = [
        "Field down",
        "Rxx raw down",
        "Field up",
        "Rxx raw up",
        "Field down",
        "Loess down",
        "Field up",
        "Loess up",
        "Field",
        "Interpolated down",
        "Field",
        "Interpolated up",
        "Field reversed",
        "Reversed down",
        "Field reversed",
        "Reversed up",
        "",
        "B",
        "Rxx symmetric",
        "resistivity",
        "MR",
        "",
        "B",
        "Rxx symmetric",
        "resistivity",
        "MR",
    ]
    if settings.span is None:
        labels[4:8] = [""] * 4
    xcols = {0, 2, 4, 6, 8, 10, 12, 14, 17, 22}
    for col, values in enumerate(cols):
        unit = (
            "Oe"
            if col in xcols and col < 17
            else "T"
            if col in xcols and values
            else "µΩ cm"
            if col in (19, 24) and values
            else "%"
            if col in (20, 25) and values
            else "Ohms"
            if values
            else ""
        )
        sheet.from_list(
            col,
            values,
            lname=labels[col],
            units=unit,
            axis="X" if col in xcols and values else "Y" if values else "N",
        )
        sheet.set_label(col, "", "C")
    formulas = {
        17: "col(K)/10000",
        18: "(col(L)+col(N))/2",
    }
    if item.single:
        formulas.update({17: "col(I)/10000", 18: "(col(J)+col(N))/2"})
    else:
        formulas.update({22: "col(K)/10000", 23: "(col(J)+col(P))/2"})
    factor = settings.geometry_factor
    if factor:
        geometry = (
            f"1000000*{settings.thickness_mm / 10:.17g}"
            f"*{settings.width_mm:.17g}/{settings.length_mm:.17g}"
        )
        formulas[19] = f"col(S)*{geometry}"
        if not item.single:
            formulas[24] = f"col(X)*{geometry}"
    for mr_col, rho, resistance in [(20, "T", "S"), (25, "Y", "X")]:
        if mr_col == 25 and item.single:
            continue
        column = rho if factor else resistance
        zero = zero_formula(column, details["zero_rows"])
        formulas[mr_col] = f"(col({column})-{zero})*100/{zero}"
    for col, formula in formulas.items():
        sheet.set_formula(col, formula)
    return {"columns": cols, "note": item.note, "formulas": formulas, **details}


def write_mr(book, item, settings, number=1):
    sheet = book.add_sheet("MR" if number == 1 else f"MR_{number}")
    calculate_sheet(sheet, item, settings)
    return sheet.name
