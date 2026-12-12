"""Two explicit wiring geometries with fixed physical sample dimensions."""

import math
import tkinter as tk
from tkinter import ttk

from . import dialogs as messagebox
from .appearance import scrollable_body, size_dialog

MODES = {
    "out_of_plane": "面外 B∥z；Hall 沿 y 跨宽度",
    "in_plane": "面内 B∥y；Hall 沿 z 跨上下表面",
}


def geometry_ready(geometry, *, rt=False, mr=False, hall=False):
    if not (rt or mr or hall):
        return True
    if geometry is None or len(geometry) != 4:
        return False
    mode, t, w, length = geometry
    if mode not in MODES:
        return False

    def positive(val):
        try:
            number = float(val)
            return math.isfinite(number) and number > 0
        except (TypeError, ValueError):
            return False

    if rt or mr:
        return positive(t) and positive(w) and positive(length)
    return positive(w if mode == "in_plane" else t)


def draw_geometry(canvas, mode):
    """Six physical leads; dimension arrows are separate from electrode wires."""
    canvas.delete("all")
    blue, green, purple, gray = "#2563eb", "#059669", "#9333ea", "#64748b"
    # Fixed physical coordinates: x right, y back/up-right, z vertical.
    canvas.create_polygon(
        90, 145, 290, 145, 350, 85, 150, 85, fill="#e0edff", outline="#536987", width=2
    )
    canvas.create_polygon(
        90, 145, 290, 145, 290, 185, 90, 185, fill="#b4cbea", outline="#536987"
    )
    canvas.create_polygon(
        290, 145, 350, 85, 350, 125, 290, 185, fill="#91b1db", outline="#536987"
    )

    def contact(points, color, *, hidden=False):
        # A finite electrode segment lies on the sample, collinear with
        # its free lead. Hidden rear/bottom contacts use a dashed stroke.
        canvas.create_line(*points, fill=color, width=4, dash=(3, 2) if hidden else ())

    def lead(points, color, label, label_x, label_y, anchor="center"):
        canvas.create_line(*points, fill=color, width=2, joinstyle="round")
        canvas.create_text(label_x, label_y, text=label, fill=color, anchor=anchor)

    # Follow the user's sketches: straight, parallel diagonal leads for
    # current/longitudinal contacts. Fixed end coordinates make each lead
    # visibly independent rather than suggesting joints or bent routing.
    for x, label, color in (
        (150, "I+", blue),
        (200, "Ch1+", green),
        (300, "Ch1−", green),
        (350, "I−", blue),
    ):
        # Sample width projects as (+60, -60); every width-directed
        # wire uses exactly that same direction, including its contact.
        end_x = x - 130
        lead((x, 85, end_x, 215), color, label, end_x, 229)
        contact((x, 85, x - 60, 145), color)
    canvas.create_line(92, 111, 130, 111, arrow="last", fill=blue, width=2)
    canvas.create_text(100, 96, text="I ∥ x", fill=blue)
    # Lxx is measured between the actual longitudinal contacts on the
    # upper back edge, not between the free ends of the wires.
    canvas.create_line(200, 80, 200, 64, fill=gray, dash=(2, 2))
    canvas.create_line(300, 80, 300, 64, fill=gray, dash=(2, 2))
    canvas.create_line(200, 67, 300, 67, arrow="both", fill=gray, dash=(3, 2))
    canvas.create_text(300, 52, text="Lxx", fill=gray)
    canvas.create_line(358, 84, 358, 124, arrow="both", fill=gray)
    canvas.create_text(379, 101, text="t (z)", fill=gray)
    canvas.create_line(304, 193, 356, 141, arrow="both", fill=gray, dash=(3, 2))
    canvas.create_text(359, 172, text="w (y)", fill=gray)

    if mode == "out_of_plane":
        canvas.create_line(217, 106, 217, 15, arrow="last", fill="#dc2626", width=3)
        canvas.create_text(260, 14, text="B ∥ z", fill="#dc2626")
        lead((190, 145, 190, 25), purple, "Ch2−", 168, 14)
        lead((250, 85, 250, 30), purple, "Ch2+", 282, 30)
        contact((190, 145, 190, 185), purple)
        contact((250, 85, 250, 125), purple, hidden=True)
        caption = "Hall：两侧边缘测压，dH=w；ρH=RH·t"
    else:
        canvas.create_line(330, 57, 368, 16, arrow="last", fill="#dc2626", width=3)
        canvas.create_text(301, 17, text="B ∥ y", fill="#dc2626")
        # Same x,y position, separated only by physical z thickness.
        # Two straight leads extend down-left with no elbow or shared path.
        lead((190, 145, 112, 223), purple, "Ch2+（上）", 112, 208, "e")
        lead((190, 185, 112, 263), purple, "Ch2−（下）", 112, 278)
        contact((190, 145, 250, 85), purple)
        contact((190, 185, 250, 125), purple, hidden=True)
        canvas.create_text(207, 136, text="上", fill=purple)
        canvas.create_text(207, 184, text="下", fill=purple)
        caption = "Hall：上、下表面测压，dH=t；ρH=RH·w"
    canvas.create_text(230, 329, text=caption, fill=purple)
    canvas.create_text(
        230, 357, text="彩色粗线：线接触；细线：笔直引线；虚线：遮挡部分", fill=gray
    )
    canvas.create_text(230, 385, text="灰色箭头：实际尺寸", fill=gray)
    # Canvas coordinates are pixels; scale them together with point-sized text.
    scale = canvas.winfo_fpixels("1i") / 96
    canvas.scale("all", 0, 0, scale, scale)


class GeometryDialog:
    def __init__(
        self,
        parent,
        mode,
        thickness,
        width,
        length,
        *,
        is_mr=False,
        is_rt=False,
        shared=False,
    ):
        self.result = None
        self.is_mr = is_mr
        self.is_rt = is_rt
        self.longitudinal = is_mr or is_rt
        self.shared = shared
        self.window = tk.Toplevel(parent)
        self.window.title("尺寸与接线示意 · 核对完整测量构型")
        scale = size_dialog(self.window, 1080, 820, 850, 600)
        self.window.transient(parent)
        self.window.grab_set()
        footer = ttk.Frame(self.window, padding=(20, 12))
        footer.pack(side="bottom", fill="x")
        self.apply_button = ttk.Button(
            footer, text="应用尺寸与构型", command=self.apply
        )
        self.apply_button.pack(side="right")
        ttk.Button(footer, text="取消", command=self.window.destroy).pack(
            side="right", padx=8
        )
        frame = scrollable_body(self.window)
        ttk.Label(
            frame,
            text="固定薄片坐标：I 沿 x；面内宽度 w 沿 y；厚度 t 沿 z",
            font=("Microsoft YaHei UI", 14, "bold"),
        ).pack(anchor="w")
        self.mode = tk.StringVar(value=mode)
        self.confirmed = tk.BooleanVar(value=False)
        diagrams = ttk.Frame(frame)
        diagrams.pack(fill="x", pady=10)
        for key, title in MODES.items():
            pane = ttk.LabelFrame(diagrams, text=title, padding=4)
            pane.pack(side="left", fill="both", expand=True, padx=3)
            ttk.Radiobutton(
                pane,
                text="使用此完整构型",
                variable=self.mode,
                value=key,
                command=self.changed,
            ).pack(anchor="w")
            canvas = tk.Canvas(
                pane,
                width=round(460 * scale),
                height=round(410 * scale),
                background="white",
                highlightthickness=0,
            )
            canvas.pack(fill="both", expand=True)
            draw_geometry(canvas, key)
        fields = ttk.Frame(frame)
        fields.pack(fill="x", pady=4)
        self.values = [
            tk.StringVar(value=value) for value in (thickness, width, length)
        ]
        self.dimension_fields = []
        for label, variable in zip(
            ("薄片厚度 t (mm)", "面内宽度 w (mm)", "纵向测压间距 Lxx (mm)"), self.values
        ):
            field = ttk.Frame(fields)
            field.pack(side="left")
            self.dimension_fields.append(field)
            ttk.Label(field, text=label).pack(side="left", padx=5)
            ttk.Entry(field, textvariable=variable, width=10).pack(side="left", padx=5)
            variable.trace_add("write", lambda *_: self.update_formula())
        self.formula = tk.StringVar()
        ttk.Label(
            frame, textvariable=self.formula, wraplength=950, foreground="#155e75"
        ).pack(anchor="w", pady=8)
        ttk.Label(
            frame,
            text="Lxx 不是样品总长。仅旋转磁场、测压接线不变时，不可据此切换 Hall 因子。\n这两图只适用于 I 在面内、I⊥B、规则样品和近似均匀电流；不覆盖任意斜场或非标准接触。图中 ± 仅标识两根引线，不规定实际接线极性；Hall 正负号不自动翻转。",
            wraplength=950,
        ).pack(anchor="w")
        if self.longitudinal and not shared:
            if is_rt and not is_mr:
                confirm_text = "已核对纵向电流与测压电极位置（RT 使用绿色纵向测压电极 Ch1）"
            elif is_rt and is_mr:
                confirm_text = "已核对实际电流、磁场方向与所选图一致（RT / MR 使用绿色纵向测压电极）"
            else:
                confirm_text = "已核对实际电流、磁场方向与所选图一致（MR 使用绿色纵向测压电极）"
        else:
            confirm_text = "已核对实际电流、磁场方向与所选图一致，Hall 测压电极也与紫色位置一致"
        ttk.Checkbutton(
            frame,
            text=confirm_text,
            variable=self.confirmed,
        ).pack(anchor="w", pady=8)
        self.update_formula()

    def changed(self):
        self.confirmed.set(False)
        self.update_formula()

    def update_formula(self):
        mode = self.mode.get()
        if not self.longitudinal:
            for i, widget in enumerate(self.dimension_fields):
                if i == int(mode == "in_plane"):
                    widget.pack(side="left")
                else:
                    widget.pack_forget()
        else:
            for widget in self.dimension_fields:
                if not widget.winfo_manager():
                    widget.pack(side="left")
        if self.is_rt and not self.is_mr:
            text = "RT 纵向电阻率：ρxx [μΩ·cm] = Rxx [Ω] × (w·t/Lxx) [mm] × 10⁵（零场变温使用 Ch1）。"
        elif self.longitudinal:
            text = "两种构型均为 ρxx [μΩ·cm] = Rxx [Ω] × (w·t/Lxx) [mm] × 10⁵；MR% 的尺寸因子抵消。"
        else:
            dim = "w" if mode == "in_plane" else "t"
            component = "ρzx" if mode == "in_plane" else "ρyx"
            text = f"横向分量 {component}：ρH [μΩ·cm] = RH [Ω] × {dim} [mm] × 10⁵。原 Hall 表沿用 Rxy 名称。"
        if self.shared:
            dim = "w" if mode == "in_plane" else "t"
            text += f"\nHall：ρH [μΩ·cm] = RH [Ω] × {dim} [mm] × 10⁵。"
        try:
            t, w, length = [float(v.get() or 0) for v in self.values]
            factor = (
                t * w / length
                if self.longitudinal and length
                else (w if mode == "in_plane" else t)
                if not self.longitudinal
                else 0
            )
            if factor > 0:
                text += f" 当前换算因子：{factor * 1e5:.8g} μΩ·cm/Ω。"
        except ValueError:
            pass
        self.formula.set(text)

    def apply(self):
        if not self.confirmed.get():
            messagebox.showerror(
                "请核对接线",
                "请先核对示意图并勾选确认；不要仅依据磁场方向选择 Hall 尺寸因子。",
                parent=self.window,
            )
            return
        from .hall import HallSettings
        from .mr import MRSettings

        try:
            t, w, length = [float(v.get() or 0) for v in self.values]
            if self.longitudinal:
                MRSettings(
                    thickness_mm=t,
                    width_mm=w,
                    length_mm=length,
                    geometry_mode=self.mode.get(),
                ).validate()
            else:
                HallSettings(
                    thickness_mm=t, width_mm=w, geometry_mode=self.mode.get(), slope=0
                ).validate()
        except ValueError as exc:
            messagebox.showerror("尺寸输入", str(exc), parent=self.window)
            return
        self.result = (self.mode.get(), *(v.get() for v in self.values))
        self.window.destroy()
