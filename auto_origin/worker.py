"""Run Origin on a dedicated process's main thread, never Tk's thread."""

import logging
import multiprocessing as mp
import os
import sys
import traceback
from pathlib import Path


def run_import(events, data, sample, magnetic, settings):
    from .diagnostics import log_directory

    log_path = None

    def progress(message):
        logging.info(message)
        events.send(("progress", message))

    try:
        log_dir = log_directory()
        log_path = log_dir / f"task-{os.getpid()}.log"
        logging.basicConfig(
            filename=log_path,
            level=logging.INFO,
            encoding="utf-8",
            format="%(asctime)s %(message)s",
            force=True,
        )
        from .electrical import ElectricalSettings
        from .electrical_origin import ElectricalJob, import_electrical
        from .hall_origin import HallJob
        from .magnetic_cleaning import MagneticJob
        from .mr_origin import MRJob
        from .origin import import_batch
        from .thermal_origin import ThermalJob, import_thermal

        progress(f"任务日志：{log_path}")
        if isinstance(settings, ThermalJob):
            results = import_thermal(data, settings, progress=progress)
        elif isinstance(settings, ElectricalJob):
            results = import_electrical(
                data,
                settings.electrical,
                progress=progress,
                hall_job=settings.hall,
                mr_job=settings.mr,
                ane_summary=settings.ane,
                assume_equal_resistivity=settings.assume_equal_resistivity,
                cleaning=settings.cleaning,
                selection=settings.selection,
                geometry=settings.geometry,
                rt=settings.rt,
            )
        elif isinstance(settings, HallJob):
            results = import_electrical(
                data,
                settings.electrical,
                progress=progress,
                hall_job=settings,
                rt=False,
            )
        elif isinstance(settings, MRJob):
            results = import_electrical(
                data,
                settings.electrical,
                progress=progress,
                mr_job=settings,
                rt=False,
            )
        elif isinstance(settings, ElectricalSettings):
            results = import_electrical(data, settings, progress=progress, rt=False)
        elif isinstance(settings, MagneticJob):
            results = import_batch(
                data,
                sample,
                magnetic,
                settings.plotting,
                progress=progress,
                cleaning=settings.cleaning,
            )
        else:
            results = import_batch(data, sample, magnetic, settings, progress=progress)
        events.send(("done", results))
    except Exception:
        error = traceback.format_exc()
        logging.error(error)
        events.send(("error", f"{error}\n日志：{log_path}" if log_path else error))
    finally:
        events.close()


def start_import(data, sample, magnetic, settings):
    # pythonw keeps the worker console-free even when started from a terminal.
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if (
        sys.platform == "win32"
        and not getattr(sys, "frozen", False)
        and pythonw.exists()
    ):
        mp.set_executable(str(pythonw))
    context = mp.get_context("spawn")
    events, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=run_import, args=(sender, data, sample, magnetic, settings)
    )
    try:
        process.start()
    except Exception:
        events.close()
        sender.close()
        process.close()
        raise
    sender.close()
    return process, events
