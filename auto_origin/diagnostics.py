"""Collect recent application errors and worker logs for a local support archive."""

import json
import os
import platform
import re
import sys
import tempfile
import traceback
from datetime import datetime
from importlib import metadata
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from . import __version__


def log_directory():
    directory = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AutoOrigin"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        return directory
    except OSError:
        directory = Path(tempfile.gettempdir()) / "AutoOrigin"
        directory.mkdir(parents=True, exist_ok=True)
        return directory


def record_error(title, message, exception=None):
    try:
        with (log_directory() / "ui-errors.log").open("a", encoding="utf-8") as stream:
            print(
                datetime.now().isoformat(timespec="seconds"),
                title,
                message,
                file=stream,
            )
            if exception:
                traceback.print_exception(exception, file=stream)
    except OSError:
        pass  # Keep the original error dialog usable when logging is unavailable.


def export_report(destination):
    directory = log_directory()
    versions = {}
    for package in ("originpro", "OriginExt", "numpy"):
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = None
    environment = {
        "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "auto_origin": __version__,
        "packaged": bool(getattr(sys, "frozen", False)),
        "os": platform.platform(),
        "python": platform.python_version(),
        "dependencies": versions,
    }
    workers = sorted(
        (
            p
            for p in directory.glob("task-*.log")
            if re.fullmatch(r"task-\d+\.log", p.name)
        ),
        key=lambda p: p.stat().st_mtime_ns,
        reverse=True,
    )
    files = [directory / "ui-errors.log", *workers[:5]]
    # Build beside the destination so a failed export preserves any previous ZIP.
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
            archive.writestr(
                "environment.json",
                json.dumps(environment, ensure_ascii=False, indent=2),
            )
            for path in files:
                if not path.is_file():
                    continue
                with path.open("rb") as stream:
                    stream.seek(max(0, path.stat().st_size - 256 * 1024))
                    data = stream.read(256 * 1024).decode("utf-8", errors="replace")
                data = re.sub(
                    re.escape(str(Path.home())), "%USERPROFILE%", data, flags=re.I
                )
                archive.writestr("logs/" + path.name, data)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
