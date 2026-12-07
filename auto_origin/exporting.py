"""Save exports in a writable user directory, without changing source permissions."""

import os
import tempfile
from pathlib import Path
from tkinter import filedialog, messagebox


def export_directory():
    folder = (
        Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AutoOrigin" / "Exports"
    )
    folder.mkdir(parents=True, exist_ok=True)
    # An existing directory can still be read-only; check actual write access.
    with tempfile.TemporaryFile(dir=folder):
        pass
    return folder


def save_export(parent, writer, *, title, initialfile, suffix, filetypes):
    try:
        directory = export_directory()
    except OSError:
        directory = Path.home()
    while True:
        path = filedialog.asksaveasfilename(
            parent=parent,
            title=title,
            initialdir=str(directory),
            initialfile=initialfile,
            defaultextension=suffix,
            filetypes=filetypes,
        )
        if not path:
            return None
        destination = Path(path)
        try:
            if destination.suffix.lower() != suffix:
                raise ValueError(f"请保存为 {suffix} 文件。")
            writer(destination)
            return destination
        except PermissionError:
            retry = messagebox.askretrycancel(
                "无法写入此位置",
                f"无法保存到：{destination}\n\n目标目录不可写，或同名文件只读 / 被占用。"
                "原始数据和当前剔除记录仍保留。\n点击“重试”可换一个目录或文件名。",
                parent=parent,
            )
        except (OSError, ValueError) as exc:
            retry = messagebox.askretrycancel(
                "保存失败",
                f"{exc}\n\n点击“重试”重新选择保存位置或文件名。",
                parent=parent,
            )
        if not retry:
            return None
        initialfile = destination.name
