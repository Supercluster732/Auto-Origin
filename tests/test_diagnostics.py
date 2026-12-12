import json
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from auto_origin import __version__, dialogs
from auto_origin.diagnostics import export_report, log_directory
from auto_origin.gui import App


def test_ui_export_includes_caught_error_and_worker_recovery(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(dialogs.messagebox, "showerror", Mock())
    try:
        raise ValueError("合成异常")
    except ValueError as exc:
        dialogs.showerror("数据检查失败", str(exc))
    directory = log_directory()
    (directory / "task-123.log").write_text(f"恢复成功 {Path.home()}", encoding="utf-8")
    (directory / "sample.dat").write_text("experimental data")
    (directory / "task-other.log").write_text("unrelated log")
    destination = tmp_path / "报错日志.zip"
    monkeypatch.setattr(
        "tkinter.filedialog.asksaveasfilename", lambda **kwargs: str(destination)
    )
    monkeypatch.setattr(dialogs, "showinfo", Mock())
    app = App.__new__(App)
    app.root = Mock()
    app.export_errors()
    with ZipFile(destination) as archive:
        assert set(archive.namelist()) == {
            "environment.json",
            "logs/ui-errors.log",
            "logs/task-123.log",
        }
        assert (
            json.loads(archive.read("environment.json"))["auto_origin"] == __version__
        )
        assert "ValueError: 合成异常" in archive.read("logs/ui-errors.log").decode()
        assert archive.read("logs/task-123.log").decode() == "恢复成功 %USERPROFILE%"


def test_interrupted_export_preserves_previous_archive(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    destination = tmp_path / "report.zip"
    export_report(destination)
    before = destination.read_bytes()
    monkeypatch.setattr(ZipFile, "writestr", Mock(side_effect=OSError("disk full")))
    with pytest.raises(OSError):
        export_report(destination)
    assert destination.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["AutoOrigin", "report.zip"]
