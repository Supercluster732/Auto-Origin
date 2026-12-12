"""Release Origin automation at the end of the outermost task."""

import functools
import gc
import logging
import sys
import threading
import time
import traceback

_state = threading.local()


def attach_origin(op):
    """Nested MH/MT imports share the outer batch connection."""
    if getattr(_state, "depth", 0) <= 1:
        for attempt in range(3):
            try:
                op.attach()
                break
            except Exception as exc:
                # COM explicitly rejected the call or asked the client to retry.
                code = getattr(exc, "hresult", None)
                if code is None:
                    code = getattr(exc, "winerror", None)
                if code is None and exc.args:
                    code = exc.args[0]
                if not isinstance(code, int) or (code & 0xFFFFFFFF) not in {
                    0x80010001, 0x8001010A,
                } or attempt == 2:
                    raise
                logging.warning("Origin 正忙，将重试连接（%d/2，HRESULT=%#x）", attempt + 1, code & 0xFFFFFFFF)
                time.sleep(0.5 * (attempt + 1))
        try:
            version = op.lt_float("@V")
        except Exception:
            logging.debug("Origin 版本读取失败", exc_info=True)
        else:
            logging.info("Origin 已连接，版本号 @V=%s", version)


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
