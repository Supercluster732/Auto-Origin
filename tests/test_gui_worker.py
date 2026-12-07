from types import SimpleNamespace
from unittest.mock import Mock

from auto_origin.gui import App


def test_finished_worker_broken_pipe_does_not_break_gui(monkeypatch):
    app = App.__new__(App)
    app.task = Mock()
    app.task.is_alive.return_value = False
    app.task.exitcode = 0
    app.events = Mock()
    app.events.poll.side_effect = BrokenPipeError()
    app.task_result = ("done", {"MH": SimpleNamespace(folder="/batch")})
    app.data = [object()]
    app.status = Mock()
    app.import_button = Mock()
    app.poll_task()
    assert app.task is None
    assert "/batch" in app.status.set.call_args.args[0]
    app.events.close.assert_called_once()


def test_waiting_worker_keeps_polling_without_join():
    app = App.__new__(App)
    task = app.task = Mock()
    task.is_alive.return_value = True
    app.events = Mock()
    app.events.poll.return_value = False
    app.root = Mock()
    app.status = Mock()
    app.last_progress = "MH"
    app.progress_time = 0
    app.poll_task()
    app.root.after.assert_called_once_with(100, app.poll_task)
    task.join.assert_not_called()
