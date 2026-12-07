"""Only explicit user exclusions are applied to magnetic moment cells."""

from dataclasses import dataclass
from typing import ClassVar

from .cleaning import CleaningPlan
from .plotting import PlotSettings


class MagneticCleaningPlan(CleaningPlan):
    channels: ClassVar[tuple[str, ...]] = ("Moment (emu)",)
    document_format: ClassVar[str] = "auto-origin-magnetic-manual-cleaning"


@dataclass
class MagneticJob:
    plotting: PlotSettings
    cleaning: MagneticCleaningPlan | None = None
