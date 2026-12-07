import codecs
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.platform != "win32", reason="Requires Windows Script Host")
def test_launcher_compiles_in_windows_script_host(tmp_path):
    """Compile the actual encoded launcher without installing or opening the app."""
    source = (Path(__file__).resolve().parents[1] / "start.vbs").read_bytes()
    # Preserve the file's original encoding: decoding/re-encoding as UTF-8 would
    # hide regressions in how Windows Script Host reads non-ASCII strings.
    if source.startswith(codecs.BOM_UTF16_LE):
        newline = "\n".encode("utf-16-le")
        stop = "WScript.Quit 0\r\n".encode("utf-16-le")
    else:
        newline, stop = b"\n", b"WScript.Quit 0\r\n"
    first, rest = source.split(newline, 1)
    probe = first + newline + stop + rest
    script = tmp_path / "launcher-probe.vbs"
    script.write_bytes(probe)
    result = subprocess.run(
        ["cscript.exe", "//Nologo", str(script)],
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
