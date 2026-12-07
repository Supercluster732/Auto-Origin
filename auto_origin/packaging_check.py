"""Offline executable smoke check, without starting an Origin session."""

import json
import multiprocessing as mp
from pathlib import Path


def _worker(connection):
    from .core import calculate_sample

    connection.send(calculate_sample("Fe", "1", "mg").molar_mass)
    connection.close()


def run(report_path):
    import tkinter as tk

    import OriginExt
    import originpro

    from .appearance import enable_high_dpi
    from .core import calculate_sample
    from .file_picker import FolderFileDialog
    from .gui import App

    report = {"passed": False}
    root = None
    try:
        assert OriginExt and originpro
        assert 55 < calculate_sample("Fe", "1", "mg").molar_mass < 56
        assert Path(__file__).with_name("origin_group_style_v5.c").is_file()
        assert Path(__file__).with_name("origin_preview_pid.c").is_file()
        assert Path(__file__).with_name("data").joinpath("mass.txt").is_file()
        enable_high_dpi()
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        root.update()
        app.mode.set("电学数据处理")
        app.change_mode()
        root.update()
        calculator = app.open_calculator()
        calculator.formula_var.set("H2O")
        calculator.total_mass_var.set("10")
        calculator.calculate()
        assert "18.01534681 g/mol" in calculator.summary_var.get()
        calculator.mode_var.set("element")
        calculator.update_mode_controls()
        calculator.known_element_var.set("O")
        calculator.known_mass_var.set("15.9994049240801")
        calculator.calculate()
        assert "18.01534681 g" in calculator.summary_var.get().split("摩尔质量")[0]
        calculator.root.destroy()
        choices = [
            Path(name)
            for name in (
                "eto_default.dat",
                "eto_default_1.dat",
                "log.dat",
                "log_00001.dat",
            )
        ]
        picker = FolderFileDialog(root, Path("."), choices)
        root.update()
        picker.accept()
        assert picker.result == choices[:2]
        context = mp.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_worker, args=(sender,))
        process.start()
        sender.close()
        try:
            assert receiver.poll(30), "Packaged worker timed out"
            assert 55 < receiver.recv() < 56
            process.join(10)
            assert process.exitcode == 0
        finally:
            if process.is_alive():
                process.terminate()
                process.join()
            receiver.close()
            process.close()
        report.update(
            passed=True,
            checks=[
                "Tk magnetic/electrical UI",
                "atomic masses",
                "molar calculator in both mass modes",
                "Origin Python bridge import",
                "Origin C resource",
                "spawn worker",
                "folder file selection excludes logs before reading",
            ],
        )
    except Exception:
        import traceback

        report["error"] = traceback.format_exc()
        raise
    finally:
        if root is not None:
            root.destroy()
        Path(report_path).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
