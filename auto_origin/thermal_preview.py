"""Private Origin thermal previews using the same computation as final export."""

import gc
import multiprocessing as mp
import sys
from pathlib import Path


def preview_worker(sender, data, job, temperature):
    import originpro as op

    from .cleaning import apply_cleaning, data_signatures
    from .hall_origin import close_preview_origin
    from .preview_process import PreviewProcess
    from .thermal import ThermalCleaningPlan, process_thermal
    from .thermal_origin import origin_smoother

    owned = None
    sheet = None
    smooth = None
    response = None
    try:
        selected = [
            d
            for d in apply_cleaning(data, job.cleaning)
            if d.temperature == temperature
        ]
        plan = ThermalCleaningPlan(data_signatures(selected))
        if job.cleaning:
            if temperature in job.cleaning.disabled_temperatures:
                raise ValueError("此温度已停用，仅导入；请先在坏点窗口恢复。")
            if temperature in job.cleaning.field_ranges:
                plan.field_ranges[temperature] = job.cleaning.field_ranges[temperature]
        op.set_show(False)
        owned = PreviewProcess(op)
        sheet = op.new_sheet("w", lname="Thermal Preview")
        smooth = origin_smoother(sheet)
        result = process_thermal(
            selected, job.per_temperature.get(temperature, job.settings), plan, smooth
        )
        if not result.curves:
            raise ValueError("当前温度没有完整双向数据。")
        response = ("done", result.curves[0])
    except Exception as exc:
        import traceback

        traceback.clear_frames(exc.__traceback__)
        response = ("error", str(exc))
    finally:
        smooth = None
        sheet = None
        gc.collect()
        try:
            close_preview_origin(op)
            if owned:
                owned.finish()
        except Exception as exc:
            response = ("error", f"预览清理失败：{exc}")
        try:
            sender.send(response)
        finally:
            sender.close()


def start_thermal_preview(data, job, temperature):
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not getattr(sys, "frozen", False) and pythonw.exists():
        mp.set_executable(str(pythonw))
    context = mp.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=preview_worker, args=(sender, data, job, temperature)
    )
    try:
        process.start()
    except Exception:
        receiver.close()
        sender.close()
        process.close()
        raise
    sender.close()
    return process, receiver
