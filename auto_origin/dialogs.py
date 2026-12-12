"""Application message boxes with persistent diagnostics for reported errors."""

import sys
from tkinter import messagebox
from tkinter.messagebox import showinfo as showinfo

from .diagnostics import record_error


def showerror(title, message, **options):
    record_error(title, message, sys.exception())
    return messagebox.showerror(title, message, **options)
