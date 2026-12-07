"""Release Origin automation at the end of the outermost task."""

import functools
import gc
import sys
import threading
import traceback

_state = threading.local()


def attach_origin(op):
    """Nested MH/MT imports share the outer batch connection."""
    if getattr(_state, "depth", 0) <= 1:
        op.attach()


def release_origin_after_task(function):
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        depth = getattr(_state, "depth", 0)
        _state.depth = depth + 1
        try:
            return function(*args, **kwargs)
        except BaseException as exc:
            # Finished stack frames can otherwise retain workbook/graph COM objects
            # while the GUI is displaying the error dialog.
            traceback.clear_frames(exc.__traceback__)
            raise
        finally:
            _state.depth = depth
            if depth == 0:
                op = sys.modules.get("originpro")
                if op is not None:
                    gc.collect()
                    op.detach()  # Release only: do not close or save the user's project.

    return wrapped
