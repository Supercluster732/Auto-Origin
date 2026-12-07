import sys
import weakref
from types import SimpleNamespace

import pytest

from auto_origin.hall import HallSettings
from auto_origin.hall_origin import preview_worker
from auto_origin.mr import MRSettings


@pytest.mark.parametrize("kind", ["Hall", "MR"])
@pytest.mark.parametrize("fail", [False, True])
def test_preview_releases_sheet_before_one_exit_and_reports_afterwards(
    monkeypatch, kind, fail
):
    events = []
    sheet_ref = None

    class Sheet:
        pass

    def new_sheet(*args, **kwargs):
        nonlocal sheet_ref
        assert not kwargs.get("hidden", False)
        sheet = Sheet()
        sheet_ref = weakref.ref(sheet)
        return sheet

    def calculate(sheet, item, settings, *, preview):
        assert preview
        assert sheet_ref() is sheet
        if fail:
            raise ValueError("invalid signal")
        return {"columns": [[1, 2, 3]]}

    def exit_origin(release_only):
        assert release_only is False
        assert sheet_ref() is None
        events.append("exit")

    op = SimpleNamespace(
        set_show=lambda visible: events.append(visible),
        new_sheet=new_sheet,
        exit=exit_origin,
        config=SimpleNamespace(
            po=SimpleNamespace(
                _app=SimpleNamespace(
                    PutIsModified=lambda modified: None,
                    Exit=exit_origin,
                )
            )
        ),
    )
    monkeypatch.setattr(
        "auto_origin.preview_process.PreviewProcess",
        lambda op: SimpleNamespace(finish=lambda: events.append("finished")),
    )
    monkeypatch.setitem(sys.modules, "originpro", op)
    monkeypatch.setattr(f"auto_origin.{kind.lower()}_origin.calculate_sheet", calculate)
    sender = SimpleNamespace(
        send=lambda response: events.append(response),
        close=lambda: events.append("close"),
    )
    preview_worker(sender, object(), MRSettings() if kind == "MR" else HallSettings())
    assert events[:2] == [False, "exit"]
    assert events[2] == "finished"
    assert events[3][0] == ("error" if fail else "done")
    assert events[4:] == ["close"]
    assert op.config.po._app is None
