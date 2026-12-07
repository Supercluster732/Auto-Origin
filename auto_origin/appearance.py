"""Shared native-resolution typography and ttk styling."""

import ctypes
import sys
import tkinter as tk
from tkinter import font, ttk


def enable_high_dpi():
    """Opt out of Windows bitmap stretching before creating any Tk window."""
    if sys.platform != "win32":
        return
    # System DPI awareness is supported by Tk 8.6, including its native dialogs.
    # Do not force per-monitor awareness: older Tk builds do not rescale layouts.
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()


def configure_appearance(root):
    family = "Microsoft YaHei UI"
    if family not in font.families(root):
        family = "Segoe UI" if "Segoe UI" in font.families(root) else "TkDefaultFont"
    for name in (
        "TkDefaultFont",
        "TkTextFont",
        "TkMenuFont",
        "TkHeadingFont",
        "TkCaptionFont",
        "TkSmallCaptionFont",
        "TkIconFont",
        "TkTooltipFont",
    ):
        font.nametofont(name, root=root).configure(family=family, size=10)
    root.option_add("*Listbox.font", "TkDefaultFont")
    root.option_add("*Listbox.background", "#ffffff")
    root.option_add("*Listbox.foreground", "#1e293b")
    style = ttk.Style(root)
    style.theme_use("clam")
    scale = root.winfo_fpixels("1i") / 96
    style.configure(
        ".", font="TkDefaultFont", background="#f3f5f9", foreground="#1e293b"
    )
    style.configure("TLabel", padding=(0, 2))
    style.configure("Muted.TLabel", foreground="#526176")
    style.configure("Title.TLabel", font=(family, 20, "bold"), foreground="#12243a")
    style.configure("TLabelframe", bordercolor="#cbd5e1", relief="solid")
    style.configure(
        "TLabelframe.Label", font=(family, 10, "bold"), foreground="#254569"
    )
    style.configure(
        "TButton", padding=(12, 7), bordercolor="#cbd5e1", background="#ffffff"
    )
    style.map(
        "TButton",
        background=[("active", "#e6edf7")],
        foreground=[("disabled", "#697586")],
    )
    style.configure("Accent.TButton", background="#245caa", foreground="#ffffff")
    style.map(
        "Accent.TButton",
        background=[
            ("disabled", "#e1e7ef"),
            ("pressed", "#183f79"),
            ("active", "#1b4d91"),
        ],
        foreground=[("disabled", "#637186"), ("!disabled", "#ffffff")],
    )
    style.configure("TEntry", padding=5, fieldbackground="#ffffff")
    style.configure("TCombobox", padding=5, arrowsize=16)
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "#ffffff")],
        foreground=[("readonly", "#1e293b")],
    )
    style.configure(
        "Treeview",
        background="#ffffff",
        fieldbackground="#ffffff",
        rowheight=max(
            round(30 * scale),
            font.nametofont("TkDefaultFont").metrics("linespace") + 10,
        ),
        bordercolor="#cbd5e1",
    )
    style.configure(
        "Treeview.Heading",
        font=(family, 10, "bold"),
        background="#e7edf5",
        padding=(8, 7),
    )
    style.map(
        "Treeview",
        background=[("selected", "#245caa")],
        foreground=[("selected", "#ffffff")],
    )
    root.configure(background="#f3f5f9")
    style.configure("Card.TFrame", background="#ffffff")
    style.configure(
        "Card.TLabelframe",
        background="#ffffff",
        borderwidth=0,
        relief="flat",
        padding=20,
    )
    style.configure(
        "Card.TLabelframe.Label",
        background="#ffffff",
        foreground="#12243a",
        font=(family, 11, "bold"),
        padding=(12, 8),
    )
    style.configure("Card.TLabel", background="#ffffff", foreground="#334155")
    style.configure("CardMuted.TLabel", background="#ffffff", foreground="#64748b")
    style.configure(
        "Section.TLabel",
        background="#ffffff",
        font=(family, 12, "bold"),
        foreground="#12243a",
    )
    style.configure("Eyebrow.TLabel", foreground="#35766f", font=(family, 9, "bold"))
    style.configure("Nav.TFrame", background="#142c3b")
    style.configure("Nav.TLabel", background="#142c3b", foreground="#a7bdca")
    style.configure(
        "Brand.TLabel",
        background="#142c3b",
        foreground="#ffffff",
        font=(family, 17, "bold"),
    )
    style.configure(
        "Nav.TRadiobutton",
        background="#142c3b",
        foreground="#d2e0e8",
        padding=(16, 14),
        font=(family, 10, "bold"),
    )
    style.layout(
        "Nav.TRadiobutton",
        [
            (
                "Radiobutton.padding",
                {
                    "children": [("Radiobutton.label", {"sticky": "nswe"})],
                    "sticky": "nswe",
                },
            )
        ],
    )
    style.map(
        "Nav.TRadiobutton",
        background=[("selected", "#285569"), ("active", "#203f50")],
        foreground=[("selected", "#ffffff")],
    )
    style.configure(
        "Badge.TLabel", background="#e4f1ed", foreground="#28675b", padding=(10, 5)
    )
    style.configure("Accent.TButton", background="#237a70")
    style.map(
        "Accent.TButton",
        background=[
            ("disabled", "#e1e7ef"),
            ("pressed", "#18594f"),
            ("active", "#1d6b61"),
        ],
    )
    style.configure("TCheckbutton", background="#ffffff")
    configure_checkmarks(root, style, scale)
    style.configure("Treeview", borderwidth=0)
    style.configure("Treeview.Heading", background="#f0f4f7", relief="flat")


def configure_checkmarks(root, style, scale):
    """Use an explicit tick instead of the clam theme's ambiguous cross."""
    if "ClearCheck.indicator" in style.element_names():
        return
    size = max(16, round(18 * scale))

    def indicator(selected, disabled=False):
        image = tk.PhotoImage(master=root, width=size, height=size)
        background = ("#b8c7c3" if disabled else "#237a70") if selected else "#ffffff"
        border = "#c5cdd5" if disabled else "#748494"
        pixels = []
        for y in range(size):
            row = []
            for x in range(size):
                px, py = x * 16 / size, y * 16 / size
                color = border if min(px, py, 16 - px, 16 - py) < 1 else background
                if selected:
                    for ax, ay, bx, by in ((3.5, 8, 6.5, 11), (6.5, 11, 12.5, 4.5)):
                        t = max(
                            0,
                            min(
                                1,
                                ((px - ax) * (bx - ax) + (py - ay) * (by - ay))
                                / ((bx - ax) ** 2 + (by - ay) ** 2),
                            ),
                        )
                        if (px - ax - t * (bx - ax)) ** 2 + (
                            py - ay - t * (by - ay)
                        ) ** 2 < 1.1:
                            color = "#ffffff"
                row.append(color)
            pixels.append("{" + " ".join(row) + "}")
        image.put(" ".join(pixels))
        return image

    off, on, disabled_off, disabled_on = (
        indicator(False),
        indicator(True),
        indicator(False, True),
        indicator(True, True),
    )
    # Tcl retains image names, so keep the Python images alive with the root.
    root._checkmark_images = (off, on, disabled_off, disabled_on)
    style.element_create(
        "ClearCheck.indicator",
        "image",
        off,
        ("disabled", "selected", disabled_on),
        ("disabled", disabled_off),
        ("selected", on),
        width=size + round(7 * scale),
        sticky="w",
    )
    style.layout(
        "TCheckbutton",
        [
            (
                "Checkbutton.padding",
                {
                    "sticky": "nswe",
                    "children": [
                        ("ClearCheck.indicator", {"side": "left", "sticky": "w"}),
                        (
                            "Checkbutton.focus",
                            {
                                "side": "left",
                                "sticky": "w",
                                "children": [("Checkbutton.label", {"sticky": "nswe"})],
                            },
                        ),
                    ],
                },
            )
        ],
    )


def style_card(card):
    """Keep card content on a continuous white surface."""
    for widget in card.winfo_children():
        if isinstance(widget, ttk.Frame):
            style_card(widget)
        if isinstance(widget, ttk.Label):
            if widget.cget("style") == "Section.TLabel":
                continue
            widget.configure(
                style="CardMuted.TLabel"
                if widget.cget("style") == "Muted.TLabel"
                else "Card.TLabel"
            )


def size_dialog(window, width, height, min_width, min_height):
    """Scale pixel geometry together with point-sized fonts on high-DPI screens."""
    scale = window.winfo_fpixels("1i") / 96
    available_width = window.winfo_screenwidth() - 80
    available_height = window.winfo_screenheight() - 100
    window.geometry(
        f"{min(round(width * scale), available_width)}x"
        f"{min(round(height * scale), available_height)}"
    )
    window.minsize(
        min(round(min_width * scale), available_width),
        min(round(min_height * scale), available_height),
    )
    return scale


def scrollable_body(root):
    """Keep controls reachable when screen space is smaller than the form."""
    container = ttk.Frame(root)
    container.pack(fill="both", expand=True)
    container.rowconfigure(0, weight=1)
    container.columnconfigure(0, weight=1)
    canvas = tk.Canvas(container, highlightthickness=0, background="#f3f5f9")
    vertical = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
    horizontal = ttk.Scrollbar(container, orient="horizontal", command=canvas.xview)
    canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    canvas.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    body = ttk.Frame(canvas, padding=22)
    item = canvas.create_window(0, 0, anchor="nw", window=body)

    def resize(_event):
        canvas.itemconfigure(
            item,
            width=max(canvas.winfo_width(), body.winfo_reqwidth()),
            height=max(canvas.winfo_height(), body.winfo_reqheight()),
        )
        canvas.configure(scrollregion=canvas.bbox("all"))
        if body.winfo_reqwidth() > canvas.winfo_width():
            horizontal.grid()
        else:
            horizontal.grid_remove()
        if body.winfo_reqheight() > canvas.winfo_height():
            vertical.grid()
        else:
            vertical.grid_remove()

    canvas.bind("<Configure>", resize)
    body.bind("<Configure>", resize)

    def reveal(event):
        widget = event.widget
        if not str(widget).startswith(str(body) + "."):
            return
        top = widget.winfo_rooty() - body.winfo_rooty()
        bottom = top + widget.winfo_height()
        visible_top = canvas.canvasy(0)
        if top < visible_top or bottom > visible_top + canvas.winfo_height():
            canvas.yview_moveto(max(0, top - 16) / max(1, body.winfo_height()))

    root.winfo_toplevel().bind("<FocusIn>", reveal, add="+")

    def wheel(event):
        # Leave table scrolling and combobox selection to their native bindings.
        if not str(event.widget).startswith(str(body)):
            return
        if event.widget.winfo_class() in {
            "Treeview",
            "TCombobox",
            "Text",
            "Listbox",
            "Canvas",
        }:
            return
        if canvas.bbox("all")[3] > canvas.winfo_height():
            canvas.yview_scroll(-int(event.delta / 120), "units")

    root.winfo_toplevel().bind("<MouseWheel>", wheel, add="+")
    return body
