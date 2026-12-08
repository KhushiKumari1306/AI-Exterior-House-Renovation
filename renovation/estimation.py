"""Scale calibration, surface measurement and material quantities (requirements 5.5, 5.6).

Pipeline: pixels -> feet via a scale (pixels per foot) -> surface (sq ft / rft)
-> purchase quantity = ceil(surface x coats x (1 + wastage) / coverage).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

import cv2
import numpy as np

from renovation import config
from renovation.config import COMPONENTS, KEEP_EXISTING, MATERIALS, Basis
from renovation.regions import Masks
from renovation.rendering import Design


class ScaleMethod(str, Enum):
    STOREYS = "Number of storeys"
    FACADE_WIDTH = "Known facade / plot width"
    AUTO = "Automatic (standard door / window size)"


PLAUSIBLE_FACADE_HEIGHT_FT = (10.0, 50.0)  # low-rise residential
EXPECTED_HEIGHT_TOLERANCE = 0.35  # door/window reference must agree with the storey count within 35 %
MIN_DOOR_SHARE_OF_FACADE = 0.08  # a door shorter than 8 % of the facade is a false positive


@dataclass(frozen=True)
class Scale:
    pixels_per_foot: float
    method: str
    detail: str


@dataclass(frozen=True)
class Measurement:
    component: str
    value: float  # sq ft or rft
    basis: Basis
    pixels: int


@dataclass(frozen=True)
class QuantityLine:
    component: str
    material: str
    surface: float
    surface_unit: str
    coats: int
    wastage_pct: float
    coverage: float
    quantity: int
    unit: str


# ---------------------------------------------------------------------------
# Scale
# ---------------------------------------------------------------------------

def _boxes(mask: np.ndarray, min_pixels: int = 50) -> np.ndarray:
    """Bounding boxes (x, y, w, h) of connected regions."""
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    stats = stats[1:]
    return stats[stats[:, cv2.CC_STAT_AREA] >= min_pixels][:, :4]


def _facade_rows_cols(masks: Masks) -> tuple[int, int]:
    union = np.logical_or.reduce(list(masks.values()))
    rows, cols = np.where(union.any(axis=1))[0], np.where(union.any(axis=0))[0]
    if rows.size == 0:
        return 0, 0
    return int(rows[-1] - rows[0] + 1), int(cols[-1] - cols[0] + 1)


def scale_from_components(masks: Masks, expected_height_ft: float | None = None) -> Scale | None:
    """Use the tallest door (7 ft) or the median window (4 ft) as a reference.

    A reference is rejected when the facade height it implies is not plausible
    (for a low-rise house, or versus ``expected_height_ft`` when given), which
    filters out mis-detected doors and merged windows.
    """
    facade_px, _ = _facade_rows_cols(masks)
    if facade_px == 0:
        return None
    low, high = PLAUSIBLE_FACADE_HEIGHT_FT
    if expected_height_ft:
        low = expected_height_ft * (1 - EXPECTED_HEIGHT_TOLERANCE)
        high = expected_height_ft * (1 + EXPECTED_HEIGHT_TOLERANCE)

    def plausible(ppf: float) -> bool:
        return low <= facade_px / ppf <= high

    if "Doors" in masks:
        boxes = _boxes(masks["Doors"])
        boxes = boxes[(boxes[:, 3] >= 1.5 * boxes[:, 2])
                      & (boxes[:, 3] >= MIN_DOOR_SHARE_OF_FACADE * facade_px)]
        if len(boxes):
            h = int(boxes[:, 3].max())
            ppf = h / config.STANDARD_DOOR_HEIGHT_FT
            if plausible(ppf):
                return Scale(ppf, ScaleMethod.AUTO.value,
                             f"Door height {h}px = {config.STANDARD_DOOR_HEIGHT_FT:g} ft (standard)")
    if "Windows" in masks:
        boxes = _boxes(masks["Windows"])
        if len(boxes):
            h = float(np.median(boxes[:, 3]))
            ppf = h / config.STANDARD_WINDOW_HEIGHT_FT
            if plausible(ppf):
                return Scale(ppf, ScaleMethod.AUTO.value,
                             f"Median window height {h:.0f}px = {config.STANDARD_WINDOW_HEIGHT_FT:g} ft (standard)")
    return None


def scale_from_storeys(masks: Masks, storeys: int) -> Scale:
    height_px, _ = _facade_rows_cols(masks)
    feet = storeys * config.STOREY_HEIGHT_FT + config.PARAPET_HEIGHT_FT
    return Scale(max(height_px, 1) / feet, ScaleMethod.STOREYS.value,
                 f"Facade height {height_px}px = {storeys} x {config.STOREY_HEIGHT_FT:g} ft "
                 f"+ {config.PARAPET_HEIGHT_FT:g} ft parapet")


def scale_from_width(masks: Masks, width_ft: float) -> Scale:
    _, width_px = _facade_rows_cols(masks)
    return Scale(max(width_px, 1) / width_ft, ScaleMethod.FACADE_WIDTH.value,
                 f"Facade width {width_px}px = {width_ft:g} ft")


def resolve_scale(masks: Masks, method: ScaleMethod, storeys: int = 2, width_ft: float = 30.0) -> Scale:
    if method is ScaleMethod.FACADE_WIDTH:
        return scale_from_width(masks, width_ft)
    if method is ScaleMethod.AUTO:
        expected = storeys * config.STOREY_HEIGHT_FT + config.PARAPET_HEIGHT_FT
        auto = scale_from_components(masks, expected_height_ft=expected)
        if auto is not None:
            return auto
        fallback = scale_from_storeys(masks, storeys)
        return Scale(fallback.pixels_per_foot, fallback.method,
                     "No reliable door/window reference; " + fallback.detail)
    return scale_from_storeys(masks, storeys)


# ---------------------------------------------------------------------------
# Measurement
# ---------------------------------------------------------------------------

def horizontal_run(mask: np.ndarray) -> int:
    """Total horizontal extent in pixels of a line-like component (sum of region widths)."""
    return int(_boxes(mask, min_pixels=10)[:, 2].sum()) if mask.any() else 0


def measure(masks: Masks, scale: Scale, view_angle_deg: float = 0.0) -> dict[str, Measurement]:
    """Convert masks to real-world quantities.

    ``view_angle_deg`` is the camera's horizontal angle off the facade normal;
    horizontal dimensions are foreshortened by cos(angle), so they are divided by it.
    """
    ppf = scale.pixels_per_foot
    foreshortening = 1.0 / max(math.cos(math.radians(view_angle_deg)), 0.2)
    result: dict[str, Measurement] = {}
    for name, mask in masks.items():
        component = COMPONENTS[name]
        pixels = int(mask.sum())
        if component.basis is Basis.LENGTH:
            value = horizontal_run(mask) / ppf * foreshortening
        else:
            value = pixels / ppf ** 2 * component.surface_factor * foreshortening
        result[name] = Measurement(name, round(value, 1), component.basis, pixels)
    return result


# ---------------------------------------------------------------------------
# Quantities
# ---------------------------------------------------------------------------

def required_quantity(surface: float, material_name: str) -> int:
    m = MATERIALS[material_name]
    return math.ceil(surface * m.coats * (1 + m.wastage_pct / 100) / m.coverage - 1e-9)


def quantities(surfaces: dict[str, float], design: Design) -> list[QuantityLine]:
    lines: list[QuantityLine] = []
    for component in COMPONENTS:
        selection = design.get(component)
        surface = surfaces.get(component, 0.0)
        if selection is None or selection.material == KEEP_EXISTING or surface <= 0:
            continue
        m = MATERIALS[selection.material]
        lines.append(QuantityLine(
            component=component,
            material=m.name,
            surface=round(surface, 1),
            surface_unit=m.basis.value,
            coats=m.coats,
            wastage_pct=m.wastage_pct,
            coverage=m.coverage,
            quantity=required_quantity(surface, m.name),
            unit=m.unit,
        ))
    return lines
