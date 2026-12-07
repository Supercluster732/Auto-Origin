"""Hold the exact private Origin process handle until preview cleanup completes."""

import ctypes
import os
from ctypes import wintypes
from pathlib import Path


class PreviewProcess:
    def __init__(self, op):
        source = Path(__file__).with_name("origin_preview_pid.c").resolve()
        if op.lt_int(f'run.LoadOC("{source}", 16)') != 0:
            raise RuntimeError("无法加载预览进程识别模块。")
        pid = op.lt_int("auto_origin_preview_pid()")
        if pid <= 0 or pid == os.getpid():
            raise RuntimeError("无法确认独立 Origin 预览进程。")
        self.pid = pid
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.api.OpenProcess.restype = wintypes.HANDLE
        self.api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.api.WaitForSingleObject.restype = wintypes.DWORD
        self.api.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self.api.TerminateProcess.restype = wintypes.BOOL
        self.api.CloseHandle.argtypes = [wintypes.HANDLE]
        self.api.CloseHandle.restype = wintypes.BOOL
        # Keep a handle, not just a PID: PID reuse cannot target another process.
        self.handle = self.api.OpenProcess(0x100000 | 0x0001, False, pid)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def finish(self):
        try:
            state = self.api.WaitForSingleObject(self.handle, 10000)
            if state == 258:  # normal COM exit did not finish within ten seconds
                if not self.api.TerminateProcess(self.handle, 0):
                    raise ctypes.WinError(ctypes.get_last_error())
                state = self.api.WaitForSingleObject(self.handle, 5000)
            if state != 0:
                raise RuntimeError(f"预览进程未能退出（等待结果 {state}）。")
        finally:
            self.api.CloseHandle(self.handle)
            self.handle = None
