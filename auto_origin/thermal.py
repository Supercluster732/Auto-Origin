"""Thermal text-file discovery and paired sweep input."""

from __future__ import annotations

import csv
import filecmp
import math
import re
from bisect import bisect_left
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from .cleaning import CleaningPlan
from .core import Measurement
from .field_coverage import FieldRange, reaches_extrapolation_limit

_NAME = re.compile(
    r"^(?P<t>\d+(?:\.\d+)?)K_(?:(?P<heater>\d{4})_)?"
    r"(?P<a>[np]?\d+(?:\.\d+)?)T?[_-]"
    r"(?P<b>[np]?\d+(?:\.\d+)?)T?(?:_(?P<drive>\d+(?:\.\d+)?mA))?$",
    re.I,
)


def thermal_name(path):
    path = Path(path)
    name = path.stem if path.suffix.lower() in (".txt", ".dat") else path.name
    temperature = re.match(r"(?P<prefix>.*?[-_ ])?(?P<t>\d+(?:\.\d+)?)K_", name, re.I)
    if not temperature:
        return None
    prefix = temperature["prefix"] or ""
    name = name[len(prefix) :]
    raw = re.search(
        r"(?:" + re.escape(temperature["t"]) + r"K)?\s*raw\s*data$", name, re.I
    )
    raw = re.search(r"(?<=ma)(?:\d+(?:\.\d+)?K)?\s*raw\s*data$", name, re.I) or raw
    base = name[: raw.start()] if raw else name
    match = _NAME.fullmatch(base)
    if not match:
        return None
    return dict(
        match.groupdict(),
        prefix=prefix.casefold(),
        a=match["a"].lower().removeprefix("p"),
        b=match["b"].lower().removeprefix("p"),
        raw=bool(raw),
    )


def discover_thermal(folder):
    return sorted(p for p in Path(folder).iterdir() if p.is_file() and thermal_name(p))


def thermal_folder_files(folder):
    folder = Path(folder)
    files = discover_thermal(folder)
    if files:
        return files
    candidates = []
    for child in sorted(folder.iterdir()):
        if child.is_dir():
            matches = discover_thermal(child)
            if matches:
                candidates.append((child.name, matches))
    if len(candidates) == 1:
        return candidates[0][1]
    if candidates:
        names = "、".join(name for name, _ in candidates)
        raise ValueError(f"多个子文件夹包含热学数据，请选择具体的测量目录：{names}")
    raise ValueError(
        f"{folder} 中未找到可识别的热学文件。示例：10K_n9_9 和 10K_n9_910K raw data。"
    )


def _sweep_key(m):
    return (
        m["prefix"],
        float(m["t"]),
        m["heater"],
        m["a"],
        m["b"],
        float(m["drive"][:-2]) if m["drive"] else None,
    )


def selected_thermal_files(paths):
    selected = [Path(p) for p in paths if thermal_name(p)]
    if not selected:
        raise ValueError(
            f"所选文件中未识别到热学扫场：{Path(paths[0]).name}。请选择主文件或 raw data。"
        )

    result = list(dict.fromkeys(selected))
    for folder in dict.fromkeys(p.parent for p in selected):
        roles = {}
        for p in selected:
            if p.parent == folder:
                name = thermal_name(p)
                roles.setdefault(_sweep_key(name), set()).add(name["raw"])
        missing = {k: not next(iter(v)) for k, v in roles.items() if len(v) == 1}
        if missing:
            for p in discover_thermal(folder):
                name = thermal_name(p)
                if name["raw"] == missing.get(_sweep_key(name)):
                    result.append(p)
    return result


def read_thermal(path):
    path = Path(path).resolve()
    match = thermal_name(path)
    if not match:
        raise ValueError(f"{path.name}：不是热学主文件或 raw data 文件。")
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"{path.name}：无法识别文本编码。")
    rows = list(csv.reader(text.splitlines(), delimiter="\t"))
    if not rows:
        raise ValueError(f"{path.name}：文件为空。")
    headers = [v.strip() for v in rows.pop(0)]
    required = (
        {"Field", "dT mean", "Current", "PPMS T"}
        if match["raw"]
        else {"Field", "dT", "Temperatu"}
    )
    if not required.issubset(headers) or len(set(headers)) != len(headers):
        raise ValueError(
            f"{path.name}：缺少热学列或存在重复列名：{sorted(required - set(headers))}"
        )
    rows = [r for r in rows if any(v.strip() for v in r)]
    if not rows:
        raise ValueError(f"{path.name}：没有测量数据。")
    shared = [i for i, name in enumerate(headers) if name in required]
    for i, row in enumerate(rows, 1):
        if len(row) != len(headers):
            raise ValueError(f"{path.name}：数据行 {i} 列数不一致。")
        for column in shared:
            value = row[column]
            try:
                number = float(value) if value.strip() else math.nan
            except ValueError as exc:
                raise ValueError(f"{path.name}：数据行 {i} 含非数值。") from exc
            if math.isinf(number):
                raise ValueError(f"{path.name}：数据行 {i} 含无穷值。")
    # Canonical coordinate labels allow the existing point editor to be reused.
    headers[headers.index("Field")] = "Field (Oe)"
    headers[headers.index("PPMS T" if match["raw"] else "Temperatu")] = (
        "Temperature (K)"
    )
    # A standalone main scan has its own mean. Pairing pools the original rows
    # across directions and gives the background file the same sample temperature.
    temperature = None if match["heater"] else float(match["t"])
    item = Measurement(path, headers, rows, encoding, temperature)
    if match["heater"] and not match["raw"]:
        item.temperature = _sample_temperature([item])
    return item


def _sample_temperature(mains):
    """Pool paired readings from all main scans, rounding only the final mean."""
    total, count = Decimal(0), 0
    for item in mains:
        names = [h.casefold() for h in item.headers]
        if names.count("hot") != 1 or names.count("cold") != 1:
            raise ValueError(
                f"{item.path.name}：需要唯一的 Hot 和 Cold 列计算样品温度。"
            )
        hot, cold = names.index("hot"), names.index("cold")
        before = count
        for row in item.rows:
            try:
                h, c = Decimal(row[hot]), Decimal(row[cold])
            except InvalidOperation:
                continue
            if h.is_finite() and c.is_finite():
                total += h + c
                count += 1
        if count == before:
            raise ValueError(f"{item.path.name}：没有成对有效的 Hot 和 Cold 温度读数。")
    return float((total / (2 * count)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class ThermalPair:
    main: int
    raw: int
    temperature: float
    start_t: float
    end_t: float
    drive_ma: float | None = None
    sample: tuple[Path, str] | None = None


def _check_samples(samples):
    identities = sorted({sample for sample in samples if sample is not None})
    if len(identities) > 1:
        names = "、".join(
            f"{folder}（{prefix or '无样品前缀'}）" for folder, prefix in identities
        )
        raise ValueError(
            f"所选文件具有不同样品标识 {names}。每批请选择同一样品的上扫和下扫。"
        )


def pair_thermal(data):
    groups = {}
    for i, item in enumerate(data):
        m = thermal_name(item.path)
        if m is None:
            raise ValueError(f"{item.path.name}：文件名不符合热学格式。")
        key = (item.path.resolve().parent, *_sweep_key(m))
        role = "raw" if m["raw"] else "main"
        if role in groups.setdefault(key, {}):
            raise ValueError(f"{item.path.name}：同一扫场存在重复 {role} 文件。")
        groups[key][role] = i
    runs = {}
    for (folder, prefix, temp, heater, a, b, drive), group in groups.items():
        if set(group) != {"main", "raw"}:
            tag = f"{heater}_" if heater else ""
            raise ValueError(
                f"{temp:g}K_{tag}{a}_{b}：需要同时选择无后缀文件与 raw data 文件。"
            )
        sample = (folder, prefix[:-1])  # Exclude the separator before temperature.
        runs.setdefault((sample, temp, heater), []).append((group, a, b, drive))

    _check_samples(sample for sample, _, _ in runs)
    result, seen = [], {}
    for (sample, temp, heater), sweeps in runs.items():
        if heater:
            temp = _sample_temperature(data[g["main"]] for g, *_ in sweeps)
        # Cleaning and per-temperature settings use the same numeric key.
        first = data[sweeps[0][0]["main"]].path.name
        if temp in seen:
            raise ValueError(
                f"{seen[temp]} 与 {first} 的样品温度重合（{temp:g} K），请分批导入。"
            )
        seen[temp] = first
        for group, a, b, drive in sweeps:
            data[group["main"]].temperature = data[group["raw"]].temperature = temp
            result.append(
                ThermalPair(
                    group["main"],
                    group["raw"],
                    temp,
                    float(a.replace("n", "-")),
                    float(b.replace("n", "-")),
                    drive,
                    sample,
                )
            )
    return sorted(result, key=lambda p: (p.temperature, p.start_t, p.main))


def load_thermal(paths):
    unique = {}
    for p in dict.fromkeys(Path(p).resolve() for p in paths):
        base = p.with_suffix("") if p.suffix.lower() in (".dat", ".txt") else p
        previous = unique.get(base)
        if previous is not None and not filecmp.cmp(previous, p, shallow=False):
            raise ValueError(
                f"{previous.name} 与 {p.name} 同名但内容不同，请只选择需要的版本。"
            )
        if previous is None or p.suffix.lower() == ".dat":
            unique[base] = p
    data = [read_thermal(p) for p in unique.values()]
    pair_thermal(data)
    return data


@dataclass
class ThermalCleaningPlan(CleaningPlan):
    channels = ("dT", "dT mean", "dV mean", "dN mean", "Power", "dV", "dN", "Current")
    document_format = "auto-origin-thermal-cleaning"
    field_ranges: dict[float, tuple[float, float]] = field(default_factory=dict)
    disabled_temperatures: set[float] = field(default_factory=set)

    def validate(self, data):
        super().validate(data)
        temperatures = {d.temperature for d in data}
        if not self.disabled_temperatures <= temperatures:
            raise ValueError("停用记录包含未知温度。")
        for temperature, limits in self.field_ranges.items():
            if (
                temperature not in temperatures
                or len(limits) != 2
                or not all(math.isfinite(v) for v in limits)
                or limits[0] >= limits[1]
            ):
                raise ValueError("磁场范围必须为有限且递增的 aT、bT。")

    def to_document(self, data):
        doc = super().to_document(data)
        doc["field_ranges"] = {str(k): list(v) for k, v in self.field_ranges.items()}
        doc["disabled_temperatures"] = sorted(self.disabled_temperatures)
        return doc

    @classmethod
    def from_document(cls, document, data):
        plan = super().from_document(document, data)
        plan.field_ranges = {
            float(k): tuple(v) for k, v in document.get("field_ranges", {}).items()
        }
        plan.disabled_temperatures = set(document.get("disabled_temperatures", []))
        plan.validate(data)
        return plan


def origin_source_name(item, cleaning=None):
    if cleaning and item.temperature in cleaning.disabled_temperatures:
        return re.sub(
            r"^((?:.*?[-_ ])?\d+(?:\.\d+)?K)(?=_)", r"\1False", item.path.name, count=1
        )
    return item.path.name


@dataclass(frozen=True)
class ThermalSettings:
    length_mm: float = 1.18
    width_mm: float = 2.38
    thickness_mm: float = 0.20
    step_oe: float = 50.0
    span: float | None = (
        None  # Legacy shared span for callers without channel settings.
    )
    start_t: float | None = None
    end_t: float | None = None
    points: int = 1601
    extrapolate: bool = True
    tscan_fields: tuple[float, ...] = (0, 0.1, 0.3, 0.5, 0.7, 1, 2, 3, 4)

    seebeck_factor: float = -1.0
    transverse_spacing_mm: float | None = None

    quantities: tuple[str, ...] = ("S", "N", "K1")

    span_dt: float = 0.0
    span_dv: float = 0.0
    span_dn: float = 0.0
    span_dt_n: float = 0.0

    @property
    def smoothing_spans(self):
        spans = {}
        if "S" in self.quantities or self.needs_kappa:
            spans["dT"] = self.span_dt
        if "S" in self.quantities:
            spans["dV mean"] = self.span_dv
        if self.needs_nernst:
            spans["dT (N)"] = self.span_dt_n
            spans["dN mean"] = self.span_dn
        if self.span is not None:
            return dict.fromkeys(spans, self.span)
        return spans

    @property
    def needs_nernst(self):
        return "N" in self.quantities or "N1" in self.quantities

    @property
    def needs_kappa(self):
        return "K1" in self.quantities

    @property
    def background_columns(self):
        columns = ["dT"]
        if "S" in self.quantities:
            columns.append("dV")
        if self.needs_nernst:
            columns.append("dN")
        return columns

    @property
    def nernst_spacing_mm(self):
        return (
            self.width_mm
            if self.transverse_spacing_mm is None
            else self.transverse_spacing_mm
        )

    def validate(self):
        if not self.quantities or set(self.quantities) - {"S", "N", "N1", "K1"}:
            raise ValueError("请至少选择一项热学处理项目（S、N、N1、K1）。")
        if "S" in self.quantities and (
            not math.isfinite(self.seebeck_factor) or self.seebeck_factor == 0
        ):
            raise ValueError("塞贝克有符号系数必须为非零有限数。")
        if self.needs_nernst and (
            not math.isfinite(self.nernst_spacing_mm) or self.nernst_spacing_mm <= 0
        ):
            raise ValueError("横向电压触点间距必须为有限正数。")
        dimensions = ["step_oe"]
        if self.needs_kappa or self.needs_nernst:
            dimensions.append("length_mm")
        if self.needs_kappa:
            dimensions.extend(("width_mm", "thickness_mm"))
        for name in dimensions:
            if not math.isfinite(getattr(self, name)) or getattr(self, name) <= 0:
                raise ValueError(f"{name} 必须为有限正数。")
        for channel, span in self.smoothing_spans.items():
            if not math.isfinite(span) or not 0 <= span <= 1:
                raise ValueError(
                    f"{channel} Loess span 必须在 0–1 之间；0 表示不平滑。"
                )
        if type(self.points) is not int or not 3 <= self.points <= 100001:
            raise ValueError("插值点数必须为 3–100001 的整数。")
        if (self.start_t is None) != (self.end_t is None):
            raise ValueError("插值起止场需同时填写或同时留空。")
        if self.start_t is not None and (
            not all(math.isfinite(v) for v in (self.start_t, self.end_t))
            or not self.start_t < 0 < self.end_t
            or not math.isclose(self.start_t, -self.end_t, abs_tol=1e-9)
        ):
            raise ValueError("对称化的插值范围需要关于零对称，例如 -4 到 4 T。")
        if not self.tscan_fields or not all(
            math.isfinite(v) for v in self.tscan_fields
        ):
            raise ValueError("请填写有限的 TScan 磁场取点。")


@dataclass
class ThermalCurve:
    temperature: float
    field_t: list[float]
    seebeck: list[float]
    nernst: list[float]
    kappa_even_dt: list[float]
    dt: list[float]
    dv: list[float]
    dn: list[float]
    power: list[float]
    sources: tuple[int, int]
    stages: dict[str, list[list[float]]] = field(default_factory=dict)
    sample: tuple[Path, str] | None = None
    field_support: dict[str, FieldRange] = field(default_factory=dict)
    nernst_up: list[float] = field(default_factory=list)
    nernst_down: list[float] = field(default_factory=list)


@dataclass
class ThermalOutput:
    curves: list[ThermalCurve]
    backgrounds: dict
    skipped: list[str]


def _column(item, name):
    if name not in item.headers:
        raise ValueError(f"{item.path.name}：缺少计算所需的 {name} 列。")
    column = item.headers.index(name)
    values = []
    for row_number, row in enumerate(item.rows, 1):
        text = row[column].strip()
        try:
            value = float(text) if text else math.nan
        except ValueError as exc:
            raise ValueError(
                f"{item.path.name} 的 {name} 第 {row_number} 行含非数值。"
            ) from exc
        if math.isinf(value):
            raise ValueError(f"{item.path.name} 的 {name} 第 {row_number} 行含无穷值。")
        values.append(value)
    return values


def background(item, settings=None):
    current = _column(item, "Current")
    index = next(
        (i for i, v in enumerate(current) if math.isfinite(v) and v != 0), None
    )
    if index is None or any(not math.isfinite(v) for v in current[: index + 1]):
        raise ValueError(f"{item.path.name}：无法确定 Current 首个非零行。")
    if index == 0:
        raise ValueError(f"{item.path.name}：首行已通电，缺少加热前的零电流背景行。")
    index -= 1
    names = (settings or ThermalSettings()).background_columns
    result = {name: _column(item, name + " mean")[index] for name in names}
    missing = [name + " mean" for name, v in result.items() if not math.isfinite(v)]
    if missing:
        raise ValueError(
            f"{item.path.name}：背景行 {index + 1} 的 {'/'.join(missing)} 缺失或已剔除，请恢复或检查该行。"
        )
    result["rows"] = index + 1
    return result


def interpolate(x, y, grid, extrapolate=False):
    """Linearly interpolate fields in Oe, limiting any requested extrapolation."""
    from statistics import mean

    values = {}
    for a, b in zip(x, y):
        if math.isfinite(a) and math.isfinite(b):
            values.setdefault(a, []).append(b)
    xs = sorted(values)
    ys = [mean(values[a]) for a in xs]
    if len(xs) < 2:
        raise ValueError("插值至少需要两个不同磁场的有效点。")
    support = FieldRange(xs[0] / 10000, xs[-1] / 10000)
    result = []
    for a in grid:
        i = bisect_left(xs, a)
        if i < len(xs) and xs[i] == a:
            result.append(ys[i])
        elif i == 0 or i == len(xs):
            if extrapolate:
                support.validate_grid(a / 10000, a / 10000, "热学插值输入")
                j = 1 if i == 0 else len(xs) - 1
                result.append(
                    ys[j - 1]
                    + (ys[j] - ys[j - 1]) * (a - xs[j - 1]) / (xs[j] - xs[j - 1])
                )
            else:
                result.append(math.nan)
        else:
            result.append(
                ys[i - 1] + (ys[i] - ys[i - 1]) * (a - xs[i - 1]) / (xs[i] - xs[i - 1])
            )
    return result


def _even(values):
    return [(a + b) / 2 for a, b in zip(values, reversed(values))]


def thermal_formulas(dt, dv, dn, power, settings, *, nernst_dt=None):
    """Reference order: average sweeps, ratios, parity, then geometry."""

    def divide(a, b):
        return a / b if math.isfinite(a) and math.isfinite(b) and b > 0 else math.nan

    if "S" not in settings.quantities:
        dv = []
    if "N" not in settings.quantities:
        dn = []
    s = [divide(settings.seebeck_factor * v, t) for t, v in zip(dt, dv)]
    n = [divide(v, t) for t, v in zip(dt if nernst_dt is None else nernst_dt, dn)]
    seebeck = _even(s)
    nernst = [
        (a - b) / 2 * settings.length_mm / settings.nernst_spacing_mm
        for a, b in zip(n, reversed(n))
    ]
    kappa = _conductivity(_even(dt), power, settings) if settings.needs_kappa else []
    return seebeck, nernst, kappa


def _conductivity(dt, power, settings):
    scale = settings.length_mm * 1000 / (settings.width_mm * settings.thickness_mm)
    return [
        p * scale / t if math.isfinite(p) and math.isfinite(t) and t > 0 else math.nan
        for p, t in zip(power, dt)
    ]


def _nernst_branch(branch, settings):
    """Normalize at each field before extracting this sweep's odd component."""
    ratio = [
        v / t if math.isfinite(v) and math.isfinite(t) and t > 0 else math.nan
        for v, t in zip(branch["dN mean"], branch["dT (N)"])
    ]
    odd = [
        (a - b) / 2 * settings.length_mm / settings.nernst_spacing_mm
        for a, b in zip(ratio, reversed(ratio))
    ]
    return ratio, odd


def process_thermal(
    data, settings=None, cleaning=None, smoother=None, per_temperature=None
):
    from .cleaning import apply_cleaning

    settings = settings or ThermalSettings()
    settings.validate()
    working = apply_cleaning(data, cleaning)
    groups, skipped, backgrounds = {}, [], {}
    for pair in pair_thermal(data):
        item = working[pair.main]
        if cleaning and pair.temperature in cleaning.disabled_temperatures:
            skipped.append(f"{origin_source_name(item, cleaning)}: False，仅导入")
            continue
        if pair.start_t * pair.end_t >= 0:
            skipped.append(f"{item.path.name}: 半扫场，仅导入")
            continue
        key = (item.path.parent, pair.temperature)
        direction = "up" if pair.end_t > pair.start_t else "down"
        if direction in groups.setdefault(key, {}):
            raise ValueError(f"{pair.temperature:g}K：存在重复同向扫场，请分批选择。")
        groups[key][direction] = pair
    curves = []
    for (_, temperature), group in groups.items():
        config = replace(
            (per_temperature or {}).get(temperature, settings),
            quantities=settings.quantities,
        )
        config.validate()
        spans = config.smoothing_spans
        if any(spans.values()) and smoother is None:
            raise ValueError(
                "启用 Loess 时需要 Origin 平滑器；纯数值处理请设置 span=0。"
            )
        if set(group) != {"up", "down"}:
            raise ValueError(f"{temperature:g}K：需要上扫和下扫。")
        up, down = group["up"], group["down"]
        if up.drive_ma != down.drive_ma:
            raise ValueError(
                f"{temperature:g} K：正反扫场的驱动电流不一致或仅一支有电流标记。"
            )
        currents = [
            next(
                (
                    v
                    for v in _column(working[p.raw], "Current")
                    if math.isfinite(v) and v != 0
                ),
                math.nan,
            )
            for p in (up, down)
        ]
        if all(map(math.isfinite, currents)) and not math.isclose(
            *currents, rel_tol=1e-6
        ):
            raise ValueError(
                f"{temperature:g} K：正反扫 raw data 的首个非零驱动电流不一致。"
            )
        limits = cleaning.field_ranges.get(temperature) if cleaning else None
        raw, smooth, supports = [], [], []
        channel_ranges = {}
        for direction in ("up", "down"):
            pair = group[direction]
            item = working[pair.main]
            bg = background(working[pair.raw], config)
            backgrounds[pair.raw] = bg
            fields = _column(item, "Field (Oe)")
            indices = [
                i
                for i, x in enumerate(fields)
                if math.isfinite(x)
                and (limits is None or limits[0] * 10000 <= x <= limits[1] * 10000)
            ]
            if len(indices) < 2:
                raise ValueError(f"{item.path.name}：选定场区内点数不足。")
            x = [fields[i] for i in indices]
            raw_branch = {"field": x}
            smooth_branch = {}
            offsets = {"dT": bg["dT"]}
            if "S" in config.quantities:
                offsets["dV mean"] = bg["dV"]
            if config.needs_nernst:
                offsets["dN mean"] = bg["dN"]
            if config.needs_kappa and direction == "up":
                offsets["Power"] = 0
            for name, offset in offsets.items():
                all_values = _column(item, name)
                y = [all_values[i] - offset for i in indices]
                raw_branch[name] = y
                valid = [(a, b) for a, b in zip(x, y) if math.isfinite(b)]
                if len(valid) < 2:
                    raise ValueError(f"{item.path.name}：{name} 有效点不足。")
                sx, sy = map(list, zip(*valid))
                low, high = min(sx), max(sx)
                measured = FieldRange(low / 10000, high / 10000)
                if not low < 0 < high:
                    raise ValueError(
                        f"{item.path.name} 的 {name} 有效实测场为 {measured.label}，"
                        "每支扫场均需同时包含负场和正场。"
                    )
                supports.append(min(-low, high))
                if config.start_t is not None:
                    measured.validate_grid(
                        config.start_t, config.end_t, f"{item.path.name} 的 {name}"
                    )
                if name in channel_ranges:
                    measured = measured.intersect(channel_ranges[name])
                channel_ranges[name] = measured
                # Start both temperature paths from the same cleaned, unsmoothed points.
                targets = ("dT", "dT (N)") if name == "dT" else (name,)
                by_span = {0: (sx, sy)}
                for target in targets:
                    if target not in spans and target != "Power":
                        continue
                    span = spans.get(target, 0)
                    if span not in by_span:
                        by_span[span] = smoother(pair, name, sx, sy, span)
                    smooth_branch[target] = by_span[span]
            raw.append(raw_branch)
            smooth.append(smooth_branch)
        if config.start_t is None:
            common = min(supports)
            steps = (round if config.extrapolate else math.floor)(
                common / config.step_oe
            )
            if reaches_extrapolation_limit(steps * config.step_oe - common):
                steps = math.floor(common / config.step_oe)
            if limits:
                steps = min(
                    steps,
                    math.floor(min(-limits[0], limits[1]) * 10000 / config.step_oe),
                )
            if steps < 1:
                raise ValueError(
                    f"{temperature:g} K 的共同实测场为 ±{common:g} Oe，"
                    f"按 {config.step_oe:g} Oe 间隔无法取到正、负两侧的网格点，请减小间隔。"
                )
            if steps > 50000:
                raise ValueError(f"{temperature:g}K：网格过密。")
            grid = [i * config.step_oe for i in range(-steps, steps + 1)]
        else:
            if limits and (config.start_t < limits[0] or config.end_t > limits[1]):
                raise ValueError(
                    f"{temperature:g}K：插值范围超出坏点窗口设定的处理场区。"
                )
            if not config.extrapolate and config.end_t * 10000 > min(supports) + 1e-8:
                raise ValueError(
                    f"{temperature:g}K：插值范围超出有效数据；请缩小范围或启用外推。"
                )
            grid = [
                (
                    config.start_t
                    + (config.end_t - config.start_t) * i / (config.points - 1)
                )
                * 10000
                for i in range(config.points)
            ]
        interps = [
            {
                name: interpolate(*branch[name], grid, config.extrapolate)
                for name in branch
            }
            for branch in smooth
        ]
        means = {
            name: [(a + b) / 2 for a, b in zip(interps[0][name], interps[1][name])]
            for name in interps[1]
            if name != "dN mean" or "N" in config.quantities
        }
        dt, dv, dn = (means.get(name, []) for name in ("dT", "dV mean", "dN mean"))
        power = interps[0].get("Power", [])
        nernst_dt = means.get("dT (N)", [])
        if "dT" not in means:
            dt = nernst_dt
        s, n, k = thermal_formulas(dt, dv, dn, power, config, nernst_dt=nernst_dt)
        stages = {}
        n1_up, n1_down = [], []
        for kind, signal, output, sign in (
            ("S", "dV mean", s, config.seebeck_factor),
            ("N", "dN mean", n, 1),
            ("N1", "dN mean", None, 1),
        ):
            if kind not in config.quantities:
                continue
            dt_key = "dT" if kind == "S" else "dT (N)"
            columns = [[] for _ in range(30 if kind == "S" else 31)]
            for i in range(2):
                columns[i * 3 : i * 3 + 3] = [
                    raw[i]["field"],
                    raw[i]["dT"],
                    raw[i][signal],
                ]
                columns[6 + i * 4 : 10 + i * 4] = [
                    *smooth[i][dt_key],
                    *smooth[i][signal],
                ]
                columns[14 + i * 4 : 18 + i * 4] = [
                    grid,
                    interps[i][dt_key],
                    grid,
                    interps[i][signal],
                ]
            if kind == "N1":
                up_ratio, n1_up = _nernst_branch(interps[0], config)
                down_ratio, n1_down = _nernst_branch(interps[1], config)
                columns[22:] = [
                    grid,
                    up_ratio,
                    down_ratio,
                    grid[::-1],
                    up_ratio[::-1],
                    down_ratio[::-1],
                    grid,
                    n1_up,
                    n1_down,
                ]
                stages[kind] = columns
                continue
            ratio = [
                sign * v / t
                if math.isfinite(v) and math.isfinite(t) and t > 0
                else math.nan
                for v, t in zip(means[signal], means[dt_key])
            ]
            columns[22:30] = [
                means[dt_key],
                means[signal],
                ratio,
                grid,
                ratio,
                list(reversed(grid)),
                list(reversed(ratio)),
                output
                if kind == "S"
                else [(a - b) / 2 for a, b in zip(ratio, reversed(ratio))],
            ]
            if kind == "N":
                columns[30] = output
            stages[kind] = columns
        if config.needs_kappa:
            used_dt = _even(dt)
            stages["K1"] = [
                grid,
                dt,
                grid,
                dt,
                grid[::-1],
                dt[::-1],
                used_dt,
                [
                    config.width_mm * config.thickness_mm * t / config.length_mm / 1000
                    for t in used_dt
                ],
                power,
                k,
            ]
        field_support = {}
        dt_range = channel_ranges["dT"]
        paired_dt = dt_range.intersect(dt_range.reflected())
        for kind, name in (
            ("S", "dV mean"),
            ("N", "dN mean"),
            ("N1", "dN mean"),
            ("K1", "Power"),
        ):
            if kind in config.quantities:
                signal = channel_ranges[name]
                if name != "Power":
                    signal = signal.intersect(signal.reflected())
                field_support[kind] = paired_dt.intersect(signal)
        curves.append(
            ThermalCurve(
                temperature,
                [v / 10000 for v in grid],
                s,
                n,
                k,
                dt,
                dv,
                dn,
                power,
                (group["up"].main, group["down"].main),
                stages,
                up.sample,
                field_support,
                n1_up,
                n1_down,
            )
        )
    return ThermalOutput(curves, backgrounds, skipped)


def temperature_scan(curves, fields, quantity):
    curves = sorted(curves, key=lambda c: c.temperature)
    _check_samples(getattr(c, "sample", None) for c in curves)

    def sample(curve, field):
        grid, values = curve.field_t, getattr(curve, quantity)
        i = bisect_left(grid, field)
        if i < len(grid) and grid[i] == field:
            return values[i]
        if not 0 < i < len(grid):
            return math.nan
        weight = (field - grid[i - 1]) / (grid[i] - grid[i - 1])
        return values[i - 1] + weight * (values[i] - values[i - 1])

    return [c.temperature for c in curves], {
        b: [sample(c, b) for c in curves] for b in fields
    }


def tscan_uses_extrapolation(curve, field, kind):
    """An off-grid TScan value uses both of its neighboring HScan points."""
    grid = curve.field_t
    i = bisect_left(grid, field)
    support = curve.field_support[kind]
    if i < len(grid) and grid[i] == field:
        return support.outside(grid[i])
    return 0 < i < len(grid) and (
        support.outside(grid[i - 1]) or support.outside(grid[i])
    )
