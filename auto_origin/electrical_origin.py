"""Import raw electrical tables, then write independent RT/temperature books."""

import math
import re
from dataclasses import dataclass, field, replace
from datetime import datetime

from .ane_origin import from_hall_sheet, plot_ane, write_ane
from .cleaning import CleaningPlan, apply_cleaning
from .core import Measurement
from .electrical import ElectricalSettings, field_column, preprocess
from .hall_origin import HallJob
from .mr_origin import MRJob
from .rt_origin import plot_rt
from .selection import SegmentSelection, require_review, selection_audit
from .session import attach_origin, release_origin_after_task


@dataclass
class ElectricalResult:
    folder: str
    raw_books: list[str]
    split_books: dict[str, str]
    manifest_book: str
    unassigned_rows: int
    hall_sheets: list[str] = field(default_factory=list)
    mr_sheets: list[str] = field(default_factory=list)
    ane_book: str | None = None
    ane_graph: str | None = None
    excluded_points: int = 0
    transport_graphs: list[str] = field(default_factory=list)
    sigma_sheets: list[str] = field(default_factory=list)
    rt_graph: str | None = None


@dataclass
class ElectricalJob:
    electrical: ElectricalSettings
    hall: HallJob | None = None
    mr: MRJob | None = None
    ane: bool = False
    cleaning: CleaningPlan | None = None
    selection: SegmentSelection | None = None
    geometry: tuple | None = None
    assume_equal_resistivity: bool = False
    rt: bool = False


def selected_kinds(*, rt: bool | None = None, hall: bool = False, mr: bool = False):
    if rt is None or (not rt and not hall and not mr):
        return frozenset(("RT", "Field"))
    kinds = set()
    if rt:
        kinds.add("RT")
    if hall or mr:
        kinds.add("Field")
    return frozenset(kinds)


def output_columns(item, kind, *, hall=True, mr=True, preprocess_only=False):
    """Select output columns without changing source tables or row alignment."""
    if kind not in ("RT", "Field"):
        return list(range(len(item.headers)))
    if preprocess_only:
        candidates = (
            ("Resistance Ch1 (Ohms)",)
            if kind == "RT"
            else ("Resistance Ch1 (Ohms)", "Resistance Ch2 (Ohms)")
        )
        channels = [name for name in candidates if name in item.headers]
        if not channels and kind == "RT":
            channels = [
                name
                for name in ("Resistance Ch1 (Ohms)", "Resistance Ch2 (Ohms)")
                if name in item.headers
            ]
    elif kind == "RT":
        channels = ["Resistance Ch1 (Ohms)"]
    else:
        channels = [
            *(["Resistance Ch1 (Ohms)"] if mr else []),
            *(["Resistance Ch2 (Ohms)"] if hall else []),
        ]
        if not channels:
            channels = ["Resistance Ch1 (Ohms)", "Resistance Ch2 (Ohms)"]
    missing = [name for name in channels if name not in item.headers]
    if missing:
        raise ValueError(f"{item.path.name}：{kind} 输出缺少列 {', '.join(missing)}。")
    x = item.headers.index("Temperature (K)") if kind == "RT" else field_column(item)
    return [x, *(item.headers.index(name) for name in channels)]


def segment_output_columns(
    item,
    seg,
    *,
    hall=True,
    mr=True,
    preprocess_only=False,
    hall_include_single=True,
    mr_include_single=True,
):
    from .cleaning import CHANNELS
    from .hall import is_single_segment

    skip_hall = hall and not hall_include_single
    skip_mr = mr and not mr_include_single
    if not preprocess_only and (skip_hall or skip_mr) and is_single_segment(item, seg):
        # Keep available raw channels for skipped branches. A missing channel
        # still fails below when the other analysis needs it on this segment.
        hall = hall and (not skip_hall or CHANNELS[1] in item.headers)
        mr = mr and (not skip_mr or CHANNELS[0] in item.headers)
        preprocess_only = not (hall or mr)
    return output_columns(item, seg.kind, hall=hall, mr=mr, preprocess_only=preprocess_only)


def validate_rt_plan(working_data, plan, *, require_segments=True):
    rt_segments = [seg for seg in plan.segments if seg.kind == "RT"]
    if not rt_segments:
        if require_segments:
            raise ValueError("未识别到可处理的 RT 变温段。")
        return
    channel = "Resistance Ch1 (Ohms)"
    for seg in rt_segments:
        item = working_data[seg.source]
        if channel not in item.headers:
            raise ValueError(f"{item.path.name}：RT 输出缺少列 {channel}。")
        col_idx = item.headers.index(channel)
        temp_idx = item.headers.index("Temperature (K)")
        finite_count = 0
        for offset, row in enumerate(item.rows[seg.start : seg.stop], seg.start + 1):
            raw = str(row[col_idx]).strip()
            if not raw:
                continue
            try:
                value = float(raw)
            except ValueError as exc:
                raise ValueError(
                    f"{item.path.name}：数据行 {offset} 的 RT 通道 {channel} 非数值。"
                ) from exc
            if math.isinf(value):
                raise ValueError(
                    f"{item.path.name}：数据行 {offset} 的 RT 通道 {channel} 包含无穷值。"
                )
            t_raw = str(row[temp_idx]).strip()
            if math.isfinite(value) and t_raw and math.isfinite(float(t_raw)):
                finite_count += 1
        if finite_count < 2:
            raise ValueError(f"{item.path.name}：RT 段缺少足够的有效电阻点。")


def _extract_rt_dimensions(geometry, mr_job):
    if geometry is not None:
        try:
            return tuple(float(v or 0) for v in geometry[1:])
        except (TypeError, ValueError) as exc:
            raise ValueError("RT 尺寸必须为有限正数（mm）。") from exc
    if mr_job and mr_job.settings:
        dimensions = {
            (v.thickness_mm, v.width_mm, v.length_mm)
            for v in mr_job.settings.values()
        }
        if len(dimensions) == 1:
            return dimensions.pop()
    return None


def validate_shared_geometry(
    geometry,
    *,
    rt_dimensions=None,
    rt_active=False,
    has_rt_segments=False,
    hall_job=None,
    mr_job=None,
    assume_equal_resistivity=False,
):
    if rt_active and has_rt_segments:
        from .rt_origin import resistivity_factor

        resistivity_factor(rt_dimensions)
        if geometry is not None:
            rt_mode = geometry[0]
            rt_t, rt_w, rt_l = rt_dimensions
            if mr_job:
                for ms in mr_job.settings.values():
                    if (
                        ms.geometry_mode != rt_mode
                        or (ms.thickness_mm, ms.width_mm, ms.length_mm)
                        != (rt_t, rt_w, rt_l)
                    ):
                        raise ValueError(
                            "RT / MR 的共用尺寸与构型不一致，请重新保存参数。"
                        )
            if hall_job:
                for hs in hall_job.settings.values():
                    if (
                        hs.geometry_mode != rt_mode
                        or (
                            hs.geometry_mode == "out_of_plane"
                            and hs.thickness_mm != rt_t
                        )
                        or (hs.geometry_mode == "in_plane" and hs.width_mm != rt_w)
                    ):
                        raise ValueError(
                            "RT / Hall 的共用尺寸与构型不一致，请重新保存参数。"
                        )
    if hall_job and mr_job:
        for key in hall_job.settings.keys() & mr_job.settings.keys():
            hs, ms = hall_job.settings[key], mr_job.settings[key]
            if (
                hs.geometry_mode != ms.geometry_mode
                or hs.thickness_mm != ms.thickness_mm
                or (hs.geometry_mode == "in_plane" and hs.width_mm != ms.width_mm)
            ):
                raise ValueError("Hall / MR 的共用尺寸与构型不一致，请重新保存参数。")
            if assume_equal_resistivity and (hs.points, hs.start_oe, hs.end_oe) != (
                ms.points,
                ms.start_oe,
                ms.end_oe,
            ):
                raise ValueError(
                    "同时处理 Hall / MR 并计算 sigma 时，插值点数及起止场必须一致。"
                )


@release_origin_after_task
def import_electrical(
    data,
    settings: ElectricalSettings | None = None,
    progress=None,
    hall_job=None,
    mr_job=None,
    ane_summary=False,
    cleaning=None,
    selection=None,
    geometry=None,
    assume_equal_resistivity=False,
    rt: bool | None = None,
):
    progress = progress or (lambda message: None)
    progress("校验电学数据并识别 RT / 各温度扫场段")
    if ane_summary and hall_job is None:
        raise ValueError("反常霍尔汇总 AHE 需要先启用并设置 Hall 处理。")
    if cleaning is None:
        from .marked_dat import marked_plan

        cleaning = marked_plan(data)
    working_data = apply_cleaning(data, cleaning)
    raw_plan = preprocess(working_data, settings)
    all_segments = raw_plan.segments
    rt_dimensions = _extract_rt_dimensions(geometry, mr_job) if rt is not False else None
    has_valid_rt_dims = (
        rt_dimensions is not None
        and len(rt_dimensions) == 3
        and all(math.isfinite(v) and v > 0 for v in rt_dimensions)
    )
    if rt is not None:
        rt_active = bool(rt)
        hall_active = hall_job is not None
        mr_active = mr_job is not None
        preprocess_only = not (rt_active or hall_active or mr_active)
        active_kinds = selected_kinds(
            rt=rt_active, hall=hall_active, mr=mr_active
        )
        field_hall = hall_active
        field_mr = mr_active
    elif hall_job is None and mr_job is None:
        active_kinds = frozenset(("RT", "Field"))
        rt_active = geometry is not None
        preprocess_only = False
        field_hall = True
        field_mr = True
    elif hall_job is not None and mr_job is None:
        if has_valid_rt_dims and all(
            "Resistance Ch1 (Ohms)" in data[s.source].headers
            for s in all_segments
            if s.kind == "RT"
        ):
            active_kinds = frozenset(("RT", "Field"))
            rt_active = True
            preprocess_only = False
            field_hall = True
            field_mr = all(
                "Resistance Ch1 (Ohms)" in data[s.source].headers
                for s in all_segments
                if s.kind == "Field"
            )
        else:
            active_kinds = frozenset(("Field",))
            rt_active = False
            preprocess_only = False
            field_hall = True
            field_mr = False
    elif mr_job is not None and hall_job is None:
        active_kinds = frozenset(("RT", "Field"))
        rt_active = True
        preprocess_only = False
        field_mr = True
        field_hall = all(
            "Resistance Ch2 (Ohms)" in data[s.source].headers
            for s in all_segments
            if s.kind == "Field"
        )
    else:
        active_kinds = frozenset(("RT", "Field"))
        rt_active = True
        preprocess_only = False
        field_hall = True
        field_mr = True

    plan = require_review(data, raw_plan, selection, kinds=active_kinds)
    hall_include_single = (
        getattr(hall_job, "include_single", True)
        if hall_job is not None
        else mr_job is None
    )
    mr_include_single = (
        getattr(mr_job, "include_single", True)
        if mr_job is not None
        else hall_job is None
    )
    split_columns = [
        segment_output_columns(
            data[seg.source],
            seg,
            hall=field_hall,
            mr=field_mr,
            preprocess_only=preprocess_only,
            hall_include_single=hall_include_single,
            mr_include_single=mr_include_single,
        )
        for seg in plan.segments
    ]
    for kind, job in (("Hall", hall_job), ("MR", mr_job)):
        if job and job.electrical != plan.settings:
            raise ValueError(f"切割容差已改变，请重新保存 {kind} 设置。")
    if rt_active:
        validate_rt_plan(working_data, plan, require_segments=rt is True)
    if hall_job and not ane_summary:
        from copy import copy

        hall_job = copy(hall_job)
        hall_job.settings = {
            key: replace(setting, slope_mode="off", slope=None)
            for key, setting in hall_job.settings.items()
        }
    hall_inputs = hall_job.validate(plan) if hall_job else []
    mr_inputs = mr_job.validate(plan) if mr_job else []
    validate_shared_geometry(
        geometry,
        rt_dimensions=rt_dimensions,
        rt_active=rt_active,
        has_rt_segments=any(seg.kind == "RT" for seg in plan.segments),
        hall_job=hall_job,
        mr_job=mr_job,
        assume_equal_resistivity=assume_equal_resistivity,
    )
    if ane_summary:
        if hall_job is None:
            raise ValueError("反常霍尔汇总 AHE 需要先启用并设置 Hall 处理。")
        if not any(not item.single for item in hall_inputs):
            raise ValueError("示例 AHE 仅汇总双向 Hall 扫场，当前没有可汇总的双向段。")
        grids = {
            (
                hall_job.settings[item.key].points,
                hall_job.settings[item.key].start_oe,
                hall_job.settings[item.key].end_oe,
            )
            for item in hall_inputs
            if not item.single
        }
        if len(grids) != 1:
            raise ValueError("AHE 汇总要求所有温度的 Hall 插值点数、起点和终点一致。")
    import originpro as op

    progress("连接 Origin")
    attach_origin(op)
    op.set_show(True)
    op.pe.cd(op.pe.root_folder().path)
    folder = op.pe.mkdir(f"Electrical_{datetime.now():%Y%m%d_%H%M%S_%f}")
    if not folder:
        raise RuntimeError("Origin 创建文件夹失败。")
    op.pe.cd(folder)
    raw_books, split_books = [], {}
    books = {}

    def new_book(label):
        book = op.new_book("w", lname=label)
        if book is None:
            raise RuntimeError("Origin 无法创建工作簿。")
        book.lname = label
        book.set_int("title", 1)
        return book

    def write(sheet, item, kind, columns):
        sheet.cols = len(columns)
        x = (
            item.headers.index("Temperature (K)")
            if kind == "RT"
            else field_column(item)
        )
        for col, source_col in enumerate(columns):
            header = item.headers[source_col]
            match = re.fullmatch(r"(.*?)\s*\(([^()]*)\)", header)
            label, units = match.groups() if match else (header, "")
            if kind == "Field" and source_col == x:
                label = "Field"
            sheet.from_list(
                col,
                item.column(source_col),
                lname=label.strip(),
                units=units,
                axis="X"
                if source_col == x
                else "Y"
                if kind in ("RT", "Field")
                else "N",
            )
            sheet.set_label(col, "", "C")

    try:
        for i, item in enumerate(data, 1):
            progress(f"导入原始电学数据 {i}/{len(data)}：{item.path.name}")
            book = new_book(f"Raw_{i}_{item.path.stem}")
            book[0].name = "Data"
            write(book[0], item, "Raw", output_columns(item, "Raw"))
            raw_books.append(book.name)
        records = []
        rt_curves = []
        for i, seg in enumerate(plan.segments, 1):
            key = f"{seg.temperature:.8g}K" if seg.kind == "Field" else seg.kind
            progress(f"切割 {i}/{len(plan.segments)}：{key}")
            if key not in books:
                books[key] = new_book(key)
                split_books[key] = books[key].name
                sheet = books[key][0]
            else:
                sheet = books[key].add_sheet()
            sheet.name = f"F{seg.source + 1}_S{i}"
            item = working_data[seg.source]
            part = Measurement(
                item.path,
                item.headers,
                item.rows[seg.start : seg.stop],
                item.encoding,
                seg.temperature,
            )
            write(sheet, part, seg.kind, split_columns[i - 1])
            if seg.kind == "RT" and rt_active:
                rt_curves.append((sheet, f"{item.path.name} / {sheet.name}"))
            records.append(
                [
                    str(item.path),
                    raw_books[seg.source],
                    seg.start + 1,
                    seg.stop,
                    seg.stop - seg.start,
                    seg.kind,
                    seg.temperature if seg.temperature is not None else float("nan"),
                    books[key].name,
                    sheet.name,
                ]
            )
        rt_graph = None
        if rt_curves:
            progress(f"绘制 RTGraph：{len(rt_curves)} 个温度扫描段")
            rt_graph = plot_rt(rt_curves, rt_dimensions).name
        fit_records = []
        hall_outputs = {}
        mr_outputs = {}
        hall_sheets = []
        hall_counts = {}
        ane_curves = []
        for item in hall_inputs:
            if item.single and not hall_job.include_single:
                continue
            from .hall_origin import write_hall

            key = f"{item.temperature:.8g}K"
            progress(f"Hall：{key} · {item.key} · 插值 / 反对称")
            hall_counts[key] = hall_counts.get(key, 0) + 1
            name = write_hall(
                books[key], item, hall_job.settings[item.key], hall_counts[key]
            )
            if hall_job.settings[item.key].slope_mode == "fit":
                from .hall import fit_high_field_segments, measured_fit_settings

                hs = books[key][name]
                setting = measured_fit_settings(item, hall_job.settings[item.key])
                fits = fit_high_field_segments(
                    hs.to_list(17),
                    [hs.to_list(19)] + ([] if item.single else [hs.to_list(24)]),
                    setting.fit_min_t,
                    setting.fit_max_t,
                )
                slopes = [f["slope"] for f in fits]
                intercepts = [f["intercept"] for f in fits]
                fit_records.append(
                    (
                        item.key,
                        item.temperature,
                        *(slopes + [float("nan")] * (4 - len(slopes))),
                        *(intercepts + [float("nan")] * (4 - len(intercepts))),
                        sum(slopes) / len(slopes),
                        setting.fit_min_t,
                        setting.fit_max_t,
                    )
                )
            hall_outputs[item.key] = (books[key][name], item, hall_counts[key])
            hall_sheets.append(f"[{books[key].name}]{name}")
            if ane_summary and not item.single:
                ane_curves.append(
                    from_hall_sheet(
                        books[key][name], item, hall_job.settings[item.key].points
                    )
                )
        mr_sheets = []
        mr_counts = {}
        for item in mr_inputs:
            if item.single and not mr_job.include_single:
                continue
            from .mr_origin import write_mr

            key = f"{item.temperature:.8g}K"
            progress(f"MR：{key} · {item.key} · 插值 / 对称化")
            mr_counts[key] = mr_counts.get(key, 0) + 1
            name = write_mr(books[key], item, mr_job.settings[item.key], mr_counts[key])
            mr_outputs[item.key] = (books[key][name], item, mr_counts[key])
            mr_sheets.append(f"[{books[key].name}]{name}")
        from .transport_origin import plot_transport, write_sigma

        curves = {
            name: []
            for name in (
                "HALL",
                "MR",
                "rhoxx",
                "sigmaxx",
                "sigmaxy",
                "sigmaxyanomal",
                "sigmaxz",
                "sigmaxzanomal",
            )
        }
        sigma_sheets = []
        for kind, outputs, ycol, unit in [
            ("HALL", hall_outputs, 19, "µΩ cm"),
            ("MR", mr_outputs, 20, "%"),
            ("rhoxx", mr_outputs, 19, "µΩ cm"),
        ]:
            for sheet, item, number in outputs.values():
                for branch in range(1 if item.single else 2):
                    label = f"{item.temperature:g}K · {item.key} · branch {branch + 1}"
                    curves[kind].append(
                        (
                            label,
                            sheet,
                            17 + 5 * branch,
                            ycol + 5 * branch,
                            unit,
                            item.field_support[branch],
                        )
                    )
        for key, (hsheet, item, number) in hall_outputs.items():
            if not assume_equal_resistivity or key not in mr_outputs:
                continue
            geometry_mode = hall_job.settings[key].geometry_mode
            transverse = "z" if geometry_mode == "in_plane" else "y"
            progress(
                f"计算 sigma：{item.temperature:g}K · {key} · 等对角近似 rho_{transverse}{transverse}≈rho_xx"
            )
            sigma = write_sigma(
                books[f"{item.temperature:.8g}K"],
                hsheet,
                mr_outputs[key][0],
                single=item.single,
                number=number,
                geometry_mode=geometry_mode,
                include_ahe=ane_summary,
            )
            sigma_sheets.append(f"[{sigma.get_book().name}]{sigma.name}")
            for branch in range(1 if item.single else 2):
                label = f"{item.temperature:g}K · {key} · branch {branch + 1}"
                support = item.field_support[branch].intersect(
                    mr_outputs[key][1].field_support[branch]
                )
                for name, col, unit in [
                    ("sigmaxx", 8, "S/m"),
                    (f"sigmax{transverse}", 9, "S/cm"),
                    (f"sigmax{transverse}anomal", 10, "S/cm"),
                ]:
                    if not ane_summary and name.endswith("anomal"):
                        continue
                    curves[name].append(
                        (label, sigma, 0, col + 4 * branch, unit, support)
                    )
        transport_graphs = []
        for name, ylabel in [
            ("HALL", "Hall resistivity (µΩ cm)"),
            ("MR", "MR (%)"),
            ("rhoxx", "Longitudinal resistivity rho_xx (µΩ cm)"),
            ("sigmaxx", "Conductivity sigma_xx (S/m)"),
            ("sigmaxy", "Hall conductivity sigma_xy (S/cm)"),
            ("sigmaxyanomal", "Anomalous Hall conductivity (S/cm)"),
            (
                "sigmaxz",
                "Hall conductivity sigma_xz (S/cm), rho_zz = rho_xx approximation",
            ),
            (
                "sigmaxzanomal",
                "Anomalous sigma_xz (S/cm), rho_zz = rho_xx approximation",
            ),
        ]:
            if curves[name]:
                progress(f"绘图 {name}：{len(curves[name])} 条曲线")
                transport_graphs.append(plot_transport(name, curves[name], ylabel))
        ane_book = None
        ane_graph = None
        ane_records = []
        if ane_summary:
            progress(f"汇总反常霍尔 AHE：{len(ane_curves)} 个双向扫场段")
            summary = new_book("AHE")
            ane_curves.sort(key=lambda curve: curve.temperature)
            ane_records = write_ane(summary, ane_curves)
            ane_book = summary.name
            progress(f"绘制 AHEGraph：{len(ane_records)} 条反常霍尔曲线")
            supports = [r for c in ane_curves for r in c.field_support]
            ane_graph = plot_ane(summary[0], ane_records, supports).name
        manifest = new_book("Preprocess_Index")
        manifest[0].cols = 9
        headers = [
            "Source file",
            "Raw book",
            "First data row (1-based)",
            "Last data row (inclusive)",
            "Rows",
            "Kind",
            "Temperature (K)",
            "Output book",
            "Output sheet",
        ]
        for col, header in enumerate(headers):
            manifest[0].from_list(
                col, [r[col] for r in records], lname=header, axis="N"
            )
        config = manifest.add_sheet("Settings")
        config.from_list(0, list(vars(plan.settings)), lname="Parameter", axis="N")
        config.from_list(1, list(vars(plan.settings).values()), lname="Value", axis="N")
        if selection is not None:
            audit = manifest.add_sheet("Segment_Selection")
            decisions = [
                [
                    str(data[s.source].path),
                    raw_books[s.source],
                    start + 1,
                    stop,
                    s.kind,
                    s.temperature if s.temperature is not None else float("nan"),
                    decision,
                    s.start + 1,
                    s.stop,
                    dropped,
                ]
                for s, start, stop, decision, dropped in selection_audit(
                    raw_plan, selection, active_kinds
                )
            ]
            for col, label in enumerate(
                (
                    "Source file",
                    "Raw book",
                    "Start row",
                    "End row",
                    "Kind",
                    "Temperature (K)",
                    "Decision",
                    "Original segment start row",
                    "Original segment end row",
                    "Excluded branches of segment (1-based)",
                )
            ):
                audit.from_list(
                    col, [row[col] for row in decisions], lname=label, axis="N"
                )
        if cleaning and cleaning.excluded:
            excluded_sheet = manifest.add_sheet("Excluded_Points")
            exclusions = []
            for (source, row, channel), reason in sorted(cleaning.excluded.items()):
                original = data[source]
                exclusions.append(
                    [
                        str(original.path),
                        raw_books[source],
                        row + 1,
                        channel,
                        original.rows[row][original.headers.index(channel)],
                        original.rows[row][original.headers.index("Temperature (K)")],
                        original.rows[row][field_column(original)],
                        reason,
                    ]
                )
            for col, label in enumerate(
                (
                    "Source file",
                    "Raw book",
                    "Original data row (1-based)",
                    "Channel",
                    "Original resistance (Ohms)",
                    "Temperature (K)",
                    "Field (Oe)",
                    "Reason",
                )
            ):
                excluded_sheet.from_list(
                    col, [r[col] for r in exclusions], lname=label, axis="N"
                )
        for kind, job in (("Hall", hall_job), ("MR", mr_job)):
            if job:
                config = manifest.add_sheet(f"{kind}_Settings")
                records = [
                    (key, parameter, value)
                    for key, parameters in job.settings.items()
                    for parameter, value in vars(parameters).items()
                ]
                records.append(("All", "include_single", int(job.include_single)))
                for i, label in enumerate(("Source segment", "Parameter", "Value")):
                    config.from_list(
                        i, [row[i] for row in records], lname=label, axis="N"
                    )
        if fit_records:
            fit_sheet = manifest.add_sheet("Hall_Fit")
            for col, label in enumerate(
                (
                    "Source segment",
                    "Temperature (K)",
                    "Branch 1 negative slope",
                    "Branch 1 positive slope",
                    "Branch 2 negative slope",
                    "Branch 2 positive slope",
                    "Branch 1 negative intercept",
                    "Branch 1 positive intercept",
                    "Branch 2 negative intercept",
                    "Branch 2 positive intercept",
                    "Mean slope (µΩ cm/T)",
                    "Fit abs B min (T)",
                    "Fit abs B max (T)",
                )
            ):
                fit_sheet.from_list(
                    col, [r[col] for r in fit_records], lname=label, axis="N"
                )
        if ane_records:
            index = manifest.add_sheet("AHE_Index")
            for col, label in enumerate(
                (
                    "Source segment",
                    "Temperature (K)",
                    "Hall sheet",
                    "AHE column",
                    "Column number",
                )
            ):
                index.from_list(
                    col, [row[col] for row in ane_records], lname=label, axis="N"
                )
        progress(
            f"电学数据处理完成；待检查 {plan.unassigned_rows} 行，正在释放 Origin 连接"
        )
        return {
            "电学数据处理": ElectricalResult(
                folder,
                raw_books,
                split_books,
                manifest.name,
                plan.unassigned_rows,
                hall_sheets,
                mr_sheets,
                ane_book,
                ane_graph,
                len(cleaning.excluded) if cleaning else 0,
                transport_graphs,
                sigma_sheets,
                rt_graph,
            )
        }
    except Exception as exc:
        raise RuntimeError(
            f"电学导入未完成，部分结果保留在 {folder}，请检查后重试。原因：{exc}"
        ) from exc
