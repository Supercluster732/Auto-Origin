"""Origin-native Loess and interpolation, shared by preview and final output."""

import math
from dataclasses import dataclass

from .electrical import ElectricalSettings
from .field_coverage import FieldRange
from .hall import (
    HallSettings,
    fit_high_field_segments,
    measured_fit_settings,
    physical_columns,
    prepare_hall,
)


@dataclass
class HallJob:
    electrical: ElectricalSettings
    settings: dict[str, HallSettings]
    include_single: bool = True

    def validate(self, plan):
        inputs = prepare_hall(plan, include_single=self.include_single)
        if not inputs and not any(seg.kind == "Field" for seg in plan.segments):
            raise ValueError("未识别到可处理的恒温扫场段。")
        for item in inputs:
            if item.key not in self.settings:
                raise ValueError("数据或切割条件已改变，请重新打开 Hall 设置。")
            self.settings[item.key].validate()
            item.validate_grid(self.settings[item.key])
            measured_fit_settings(item, self.settings[item.key])
        return inputs


def calculate_branches(sheet, item, settings):
    """Shared Hall/MR raw, native Loess, interpolation and reversal columns A–P."""
    item.validate_grid(settings)
    sheet.cols = 26
    cols = [[] for _ in range(26)]
    branches = item.layout_branches()
    for raw, smooth, interp, reverse, branch in [
        (0, 4, 8, 12, branches[0]),
        (2, 6, 10, 14, branches[1]),
    ]:
        x, y = branch
        if not x:
            continue
        for offset, values in enumerate((x, y)):
            sheet.from_list(raw + offset, values, axis="X" if offset == 0 else "Y")
            cols[raw + offset] = values
        interp_source = raw
        if settings.span is not None:
            interp_source = smooth
            sheet.lt_exec(
                f"smooth iy:=({raw + 1},{raw + 2}) method:=le prop:=1 span:={settings.span:.17g} oy:=({smooth + 1},{smooth + 2});"
            )
            for offset in (0, 1):
                values = sheet.to_list(smooth + offset)[: len(x)]
                if len(values) != len(x):
                    raise RuntimeError(
                        "Origin Loess 未生成完整结果，请检查 Origin 提示。"
                    )
                cols[smooth + offset] = values
            if any(
                not math.isfinite(v)
                for v, original in zip(cols[smooth + 1], y)
                if math.isfinite(original)
            ):
                raise ValueError(
                    "Loess 在有效点产生缺失值，请增大 span 或检查重复磁场点。"
                )
            FieldRange.from_channel(cols[smooth], cols[smooth + 1]).validate_grid(
                settings.start_oe / 10000,
                settings.end_oe / 10000,
                f"{item.temperature:g} K {item.key} Loess 插值输入",
            )
        sheet.lt_exec(
            f"interp1xy iy:=({interp_source + 1},{interp_source + 2}) method:=linear xby:=npts npts:={settings.points} xmin:={settings.start_oe:.17g} xmax:={settings.end_oe:.17g} oy:=({interp + 1},{interp + 2});"
        )
        for offset in (0, 1):
            values = sheet.to_list(interp + offset)[: settings.points]
            if len(values) != settings.points or not all(
                math.isfinite(v) for v in values
            ):
                raise RuntimeError("Origin 插值/外推未生成完整有限数值结果。")
            cols[interp + offset] = values
            cols[reverse + offset] = list(reversed(values))
    return cols


def calculate_sheet(sheet, item, settings, *, preview=False):
    settings.validate(preview=preview)
    settings = measured_fit_settings(item, settings)
    cols = calculate_branches(sheet, item, settings)
    slope = physical_columns(cols, settings, item.single)
    labels = [
        "Field down",
        "Rxy raw down",
        "Field up",
        "Rxy raw up",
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
        "Rxy",
        "total",
        "anomalous",
        "",
        "B",
        "Rxy",
        "total",
        "anomalous",
    ]
    if settings.slope_mode == "off":
        labels[20] = labels[25] = ""
    if settings.span is None:
        labels[4:8] = [""] * 4
    xcols = {0, 2, 4, 6, 8, 10, 12, 14, 17, 22}
    for col, values in enumerate(cols):
        unit = (
            "Oe"
            if col in xcols and col < 17
            else "T"
            if col in xcols
            else "µΩ cm"
            if col in (19, 20, 24, 25)
            else "Ohms"
            if values
            else ""
        )
        sheet.from_list(
            col,
            values,
            lname=labels[col],
            units=unit,
            axis="X" if col in xcols else "Y" if values else "N",
        )
        sheet.set_label(col, "", "C")
    formulas = {
        17: "col(K)/10000",
        18: "(col(L)-col(N))/2",
        19: f"col(S)*1000000*{settings.hall_dimension_mm / 10:.17g}",
        22: "col(K)/10000",
        23: "(col(J)-col(P))/2",
        24: f"col(X)*1000000*{settings.hall_dimension_mm / 10:.17g}",
    }
    if item.single:
        source, rev, grid = ("J", "N", "I") if item.down[0] else ("L", "P", "K")
        formulas = {
            17: f"col({grid})/10000",
            18: f"(col({source})-col({rev}))/2",
            19: formulas[19],
        }
    if slope is not None and settings.hall_dimension_mm:
        formulas[20] = f"col(T)-({slope:.17g})*col(R)"
        if not item.single:
            formulas[25] = f"col(Y)-({slope:.17g})*col(W)"
    # Preview can omit sample geometry. Do not create fake zero-resistivity formulas.
    for col, formula in formulas.items():
        if settings.hall_dimension_mm or col not in (19, 24):
            sheet.set_formula(col, formula)
    fitted = (
        fit_high_field_segments(
            cols[17],
            [cols[19]] + ([cols[24]] if not item.single else []),
            settings.fit_min_t,
            settings.fit_max_t,
        )
        if settings.slope_mode == "fit" and settings.hall_dimension_mm
        else []
    )
    return {
        "columns": cols,
        "slope": slope,
        "branch_slopes": [f["slope"] for f in fitted],
        "segment_fits": fitted,
        "note": item.note,
        "formulas": formulas,
    }


def write_hall(book, item, settings, number=1):
    sheet = book.add_sheet("Hall" if number == 1 else f"Hall_{number}")
    result = calculate_sheet(sheet, item, settings)
    if result["branch_slopes"]:
        sheet.set_label(
            20,
            "Segment slopes (1-, 1+, 2-, 2+): "
            + ", ".join(f"{v:.12g}" for v in result["branch_slopes"])
            + f"; mean: {result['slope']:.12g}; independent intercept per high-field segment; equal-weight mean",
            "C",
        )
    return sheet.name


def preview_worker(sender, item, settings):
    """A private Origin instance: never attach to or close the user's project."""
    import gc
    import traceback

    import originpro as op

    sheet = None
    owned_process = None
    response = None
    try:
        op.set_show(False)
        from .preview_process import PreviewProcess

        owned_process = PreviewProcess(op)
        from .mr import MRSettings
        from .mr_origin import calculate_sheet as calculate_mr

        is_mr = isinstance(settings, MRSettings)
        # Hide the application, not its only workbook. Origin 2025b can crash
        # while closing a private instance whose analysis workbook is hidden.
        sheet = op.new_sheet(
            "w", lname=f"AutoOrigin_{'MR' if is_mr else 'Hall'}_Preview"
        )
        calculate = calculate_mr if is_mr else calculate_sheet
        result = calculate(sheet, item, settings, preview=True)
        response = ("done", result)
    except Exception as exc:
        traceback.clear_frames(exc.__traceback__)
        response = ("error", str(exc))
    finally:
        # Release worksheet COM handles before shutting down the private app.
        sheet = None
        gc.collect()
        try:
            close_preview_origin(op)
        except Exception as exc:
            response = ("error", f"预览计算结束，但 Origin 退出失败：{exc}")
        finally:
            if owned_process is not None:
                try:
                    owned_process.finish()
                except Exception as exc:
                    response = ("error", f"预览进程清理失败：{exc}")
        try:
            sender.send(response)
        finally:
            sender.close()


def close_preview_origin(op):
    """Release the private COM application; never attach to an existing session."""
    import gc

    from originpro import config

    app = config.po._app
    if app is None:
        return
    try:
        app.PutIsModified(False)
        result = app.Exit(False)
        if result is False:
            raise RuntimeError("独立预览实例拒绝退出。")
    finally:
        config.po._app = None
        app = None
        gc.collect()


def start_preview(item, settings):
    import multiprocessing as mp
    import sys
    from pathlib import Path

    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not getattr(sys, "frozen", False) and pythonw.exists():
        mp.set_executable(str(pythonw))
    context = mp.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=preview_worker, args=(sender, item, settings))
    try:
        process.start()
    except Exception:
        receiver.close()
        sender.close()
        process.close()
        raise
    sender.close()
    return process, receiver
