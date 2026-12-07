import tkinter as tk
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from auto_origin.appearance import configure_appearance
from auto_origin.electrical import load_electrical
from auto_origin.file_picker import FolderFileDialog, is_log_file
from auto_origin.gui import App


@pytest.fixture(scope="module")
def root():
    window = tk.Tk()
    window.withdraw()
    configure_appearance(window)
    yield window
    window.destroy()


@pytest.mark.parametrize(
    "name, expected",
    [
        ("log.dat", True),
        ("LOG_00001.DAT", True),
        ("eto_default.dat", False),
        ("eto_default_1.dat", False),
        ("logarithm.dat", False),
    ],
)
def test_log_name_hint(name, expected):
    assert is_log_file(Path(name)) is expected


def test_folder_selection_excludes_invalid_logs_before_parsing(tmp_path, root):
    paths = [
        tmp_path / name
        for name in ("eto_default.dat", "eto_default_1.dat", "log.dat", "log_00001.dat")
    ]
    for path in paths[:2]:
        path.write_text(
            "Temperature (K),Field (Oe),Resistance Ch1 (Ohms)\n2,100,1\n",
            encoding="utf-8",
        )
    for path in paths[2:]:
        path.write_text("invalid,log\n1,2,3\n", encoding="utf-8")
    dialog = FolderFileDialog(root, tmp_path, paths)
    assert dialog.checked == {0, 1}
    dialog.select_all(False)
    assert dialog.confirm.instate(["disabled"])
    dialog.accept()
    assert dialog.result is None
    dialog.select_all(True)
    assert dialog.checked == {0, 1, 2, 3}
    dialog.toggle("2")
    dialog.table.focus("3")
    dialog.keyboard_toggle(None)
    dialog.accept()
    assert dialog.result == paths[:2]
    assert len(load_electrical(dialog.result)) == 2


@pytest.mark.parametrize("cancel", [False, True])
def test_folder_only_loads_confirmed_paths(tmp_path, cancel):
    paths = [tmp_path / name for name in ("eto_default.dat", "log.dat")]
    for path in paths:
        path.touch()
    (tmp_path / "eto_default.dat.gph").touch()
    (tmp_path / "nested.dat").mkdir()
    app = App.__new__(App)
    app.task = None
    app.root = Mock()
    app.is_electrical = Mock(return_value=True)
    app.is_thermal = Mock(return_value=False)
    app.load = Mock()
    with (
        patch("auto_origin.gui.filedialog.askdirectory", return_value=str(tmp_path)),
        patch("auto_origin.file_picker.FolderFileDialog") as picker,
    ):
        picker.return_value.result = None if cancel else paths[:1]
        app.folder()
        assert picker.call_args.args[2] == paths
        if cancel:
            app.load.assert_not_called()
        else:
            app.load.assert_called_once_with(paths[:1])


def test_cancel_dialog_does_not_produce_selection(tmp_path, root):
    dialog = FolderFileDialog(root, tmp_path, [tmp_path / "eto_default.dat"])
    dialog.window.destroy()
    assert dialog.result is None
