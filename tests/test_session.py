import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from auto_origin.session import attach_origin, release_origin_after_task


@pytest.mark.parametrize("fail", [False, True])
def test_release_once_after_whole_batch(monkeypatch, fail):
    detach = Mock()
    monkeypatch.setitem(sys.modules, "originpro", SimpleNamespace(detach=detach))

    @release_origin_after_task
    def inner():
        detach.assert_not_called()
        if fail:
            raise RuntimeError("import or plotting failed")
        return "book"

    @release_origin_after_task
    def outer():
        value = inner()
        detach.assert_not_called()
        return value

    if fail:
        with pytest.raises(RuntimeError, match="plotting failed"):
            outer()
    else:
        assert outer() == "book"
    detach.assert_called_once_with()


def test_batch_attaches_only_once(monkeypatch):
    op = SimpleNamespace(attach=Mock(), detach=Mock())
    monkeypatch.setitem(sys.modules, "originpro", op)

    @release_origin_after_task
    def child():
        attach_origin(op)

    @release_origin_after_task
    def batch():
        attach_origin(op)
        child()
        child()

    batch()
    op.attach.assert_called_once_with()
    op.detach.assert_called_once_with()


def test_busy_origin_retries_only_attachment(monkeypatch):
    monkeypatch.setattr("auto_origin.session.time.sleep", Mock())
    busy = OSError(-2147417846, "retry later")
    op = SimpleNamespace(attach=Mock(side_effect=[busy, None]))
    attach_origin(op)
    assert op.attach.call_count == 2
    op.attach = Mock(side_effect=busy)
    with pytest.raises(OSError):
        attach_origin(op)
    assert op.attach.call_count == 3
    op.attach = Mock(side_effect=ValueError("unrelated failure"))
    with pytest.raises(ValueError):
        attach_origin(op)
    op.attach.assert_called_once()
