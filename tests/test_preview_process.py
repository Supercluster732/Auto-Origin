from types import SimpleNamespace

import pytest

from auto_origin.preview_process import PreviewProcess
from auto_origin.shortcuts import DEFAULTS, CleaningShortcuts, validate


@pytest.mark.parametrize("waits,terminate", [([0], False), ([258, 0], True)])
def test_cleanup_waits_for_exact_owned_handle(waits, terminate):
    calls = []
    process = PreviewProcess.__new__(PreviewProcess)
    process.handle = 123
    states = iter(waits)
    process.api = SimpleNamespace(
        WaitForSingleObject=lambda handle, timeout: next(states),
        TerminateProcess=lambda handle, code: calls.append((handle, code)) or True,
        CloseHandle=lambda handle: calls.append(("close", handle)),
    )
    process.finish()
    assert calls == ([(123, 0)] if terminate else []) + [("close", 123)]
    assert process.handle is None


def test_shortcuts_validate_conflicts_and_preserve_entry_editing():
    validate(DEFAULTS)
    bad = dict(DEFAULTS)
    bad["撤销"] = bad["标记为坏点"]
    with pytest.raises(ValueError):
        validate(bad)
    calls = []
    shortcuts = CleaningShortcuts.__new__(CleaningShortcuts)
    shortcuts.mapping = dict(DEFAULTS)
    shortcuts.actions = {
        name: lambda name=name: calls.append(name) for name in DEFAULTS
    }
    event = SimpleNamespace(
        state=4, keysym="z", widget=SimpleNamespace(winfo_class=lambda: "Canvas")
    )
    assert shortcuts.dispatch(event) == "break"
    assert calls == ["撤销"]
    event.widget.winfo_class = lambda: "TEntry"
    assert shortcuts.dispatch(event) is None
    assert calls == ["撤销"]
    shortcuts.mapping["撤销"] = "F8"
    event.widget.winfo_class = lambda: "Canvas"
    event.state, event.keysym = 0, "F8"
    assert shortcuts.dispatch(event) == "break"
