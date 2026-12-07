from unittest.mock import Mock

from auto_origin.exporting import export_directory, save_export


def test_export_directory_is_user_owned(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    folder = export_directory()
    assert folder == tmp_path / "AutoOrigin" / "Exports"
    assert folder.is_dir()
    assert not list(folder.iterdir())


def test_permission_denied_can_retry_without_losing_payload(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    bad, good = tmp_path / "locked.json", tmp_path / "saved.json"
    picker = Mock(side_effect=[str(bad), str(good)])
    monkeypatch.setattr("auto_origin.exporting.filedialog.asksaveasfilename", picker)
    retry = Mock(return_value=True)
    monkeypatch.setattr("auto_origin.exporting.messagebox.askretrycancel", retry)

    def write(path):
        if path == bad:
            raise PermissionError("read-only")
        path.write_text('{"excluded": [1, 2]}', encoding="utf-8")

    result = save_export(
        None,
        write,
        title="Export",
        initialfile="record.json",
        suffix=".json",
        filetypes=[],
    )
    assert result == good
    assert good.read_text(encoding="utf-8") == '{"excluded": [1, 2]}'
    assert not bad.exists()
    retry.assert_called_once()
    assert picker.call_args_list[0].kwargs["initialdir"] == str(
        tmp_path / "AutoOrigin" / "Exports"
    )


def test_cancel_after_denied_save_does_not_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    picker = Mock(return_value=str(tmp_path / "locked.dat"))
    monkeypatch.setattr("auto_origin.exporting.filedialog.asksaveasfilename", picker)
    monkeypatch.setattr(
        "auto_origin.exporting.messagebox.askretrycancel", Mock(return_value=False)
    )
    writer = Mock(side_effect=PermissionError())
    assert (
        save_export(
            None,
            writer,
            title="Export",
            initialfile="copy.dat",
            suffix=".dat",
            filetypes=[],
        )
        is None
    )
    writer.assert_called_once()
    picker.assert_called_once()
