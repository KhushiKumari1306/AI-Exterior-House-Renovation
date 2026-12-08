"""Domain configuration: building components, material catalogue and estimation assumptions.

All rates are illustrative INR values (2026) and are editable in the UI.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum


class Basis(str, Enum):
    """How a component is measured."""

    AREA = "sq ft"
    LENGTH = "rft"  # running feet


@dataclass(frozen=True)
class Component:
    name: str
    basis: Basis
    color: tuple[int, int, int]  # overlay colour
    surface_factor: float = 1.0  # real finishable surface / visible projected surface
    note: str = ""


# Order matters: later components take precedence where masks overlap,
# and materials are rendered in this order.
COMPONENTS: dict[str, Component] = {
    c.name: c
    for c in (
        Component("Main Walls", Basis.AREA, (46, 204, 113)),
        Component("Parapet", Basis.AREA, (241, 196, 15),
                  note="Top band of each facade segment."),
        Component("Balconies", Basis.AREA, (230, 126, 34)),
        Component("Pillars", Basis.AREA, (155, 89, 182), surface_factor=3.0,
                  note="Visible face x3 to include hidden sides of columns."),
        Component("Gate", Basis.AREA, (231, 76, 60), surface_factor=2.0,
                  note="Both faces are finished."),
        Component("Windows", Basis.AREA, (52, 152, 219)),
        Component("Doors", Basis.AREA, (211, 84, 0)),
        Component("Railings", Basis.LENGTH, (26, 188, 156)),
        Component("Roof Edge", Basis.LENGTH, (192, 57, 43),
                  note="Horizontal run of the roof line (coping / edge trim)."),
    )
}


@dataclass(frozen=True)
class Material:
    name: str
    basis: Basis
    unit: str  # purchase unit
    coverage: float  # sq ft (or rft) covered by one purchase unit, per coat
    material_rate: float  # INR per purchase unit
    labour_rate: float  # INR per sq ft / rft of surface
    pattern: str  # rendering pattern, see rendering.py
    color: str  # default hex colour
    components: tuple[str, ...]
    coats: int = 1
    wastage_pct: float = 0.0
    tintable: bool = False  # user can choose the colour
    durability: str = ""
    maintenance: str = ""
    best_for: str = ""


KEEP_EXISTING = "Keep existing"

_WALL_LIKE = ("Main Walls", "Parapet", "Balconies", "Pillars")

MATERIALS: dict[str, Material] = {
    m.name: m
    for m in (
        Material("Exterior Emulsion Paint", Basis.AREA, "litre", 100, 380, 14, "paint", "#E8DCC4",
                 _WALL_LIKE, coats=2, wastage_pct=5, tintable=True,
                 durability="5-7 years", maintenance="Repaint every 5-7 years; washable.",
                 best_for="Budget refresh of any plastered surface."),
        Material("Texture Finish", Basis.AREA, "kg", 20, 120, 28, "texture", "#C9B79C",
                 _WALL_LIKE, wastage_pct=10, tintable=True,
                 durability="8-10 years", maintenance="Hides hairline cracks; low upkeep.",
                 best_for="Feature walls and weather-exposed facades."),
        Material("Natural Stone Cladding", Basis.AREA, "sq ft", 1, 190, 65, "stone", "#8C7B6B",
                 ("Main Walls", "Pillars", "Balconies"), wastage_pct=10,
                 durability="25+ years", maintenance="Seal every 3-5 years.",
                 best_for="Premium accent walls and pillars; needs a sound wall."),
        Material("Exterior Wall Tiles (2x1 ft)", Basis.AREA, "tile", 2, 110, 45, "tiles", "#B9AFA3",
                 ("Main Walls", "Balconies", "Parapet"), wastage_pct=8,
                 durability="15-20 years", maintenance="Wash yearly; re-grout if cracked.",
                 best_for="Rain-facing walls; very low maintenance."),
        Material("ACP Panels (8x4 ft)", Basis.AREA, "sheet", 32, 4200, 85, "panels", "#5D6D7E",
                 ("Main Walls", "Parapet", "Balconies"), wastage_pct=12, tintable=True,
                 durability="15-20 years", maintenance="Wipe clean; check sealant joints.",
                 best_for="Modern look on flat facades and parapets."),
        Material("WPC Wood Panels", Basis.AREA, "sq ft", 1, 260, 60, "wood", "#8B5A2B",
                 ("Main Walls", "Balconies", "Doors", "Gate"), wastage_pct=10,
                 durability="10-15 years", maintenance="Termite and water resistant.",
                 best_for="Warm accent bands, balcony fascias and gates."),
        Material("Enamel Paint (Metal/Wood)", Basis.AREA, "litre", 120, 420, 18, "paint", "#2C3E50",
                 ("Gate", "Doors", "Windows"), coats=2, wastage_pct=5, tintable=True,
                 durability="3-5 years", maintenance="Touch up rust spots yearly.",
                 best_for="Gates, grills, doors and window frames."),
        Material("Toughened Glass (Clear)", Basis.AREA, "sq ft", 1, 180, 40, "glass", "#A9D6E5",
                 ("Windows",), wastage_pct=5,
                 durability="20+ years", maintenance="Clean periodically.",
                 best_for="Replacing old window panes."),
        Material("Reflective Glass Film", Basis.AREA, "sq ft", 1, 60, 20, "glass", "#3E6A8A",
                 ("Windows",), wastage_pct=10,
                 durability="5-8 years", maintenance="Avoid abrasive cleaners.",
                 best_for="Heat reduction and privacy on existing glass."),
        Material("Glass Railing (12 mm)", Basis.LENGTH, "rft", 1, 2200, 300, "glass_railing", "#BFE3EE",
                 ("Railings",), wastage_pct=3,
                 durability="20+ years", maintenance="Clean glass; check SS fittings.",
                 best_for="Unobstructed views on balconies."),
        Material("MS Metal Railing", Basis.LENGTH, "rft", 1, 900, 200, "metal_railing", "#2E2E2E",
                 ("Railings",), wastage_pct=5, tintable=True,
                 durability="10-15 years", maintenance="Repaint every 3-4 years.",
                 best_for="Economical, sturdy railings."),
        Material("SS Railing (304)", Basis.LENGTH, "rft", 1, 1500, 250, "metal_railing", "#B8BCC0",
                 ("Railings",), wastage_pct=5,
                 durability="20+ years", maintenance="Rust-free; polish occasionally.",
                 best_for="Coastal areas and modern homes."),
        Material("Granite Coping", Basis.LENGTH, "rft", 1, 160, 55, "paint", "#3B3B3B",
                 ("Roof Edge",), wastage_pct=5,
                 durability="25+ years", maintenance="None.",
                 best_for="Sealing and finishing parapet tops."),
        Material("Aluminium Edge Trim", Basis.LENGTH, "rft", 1, 120, 40, "paint", "#D0D3D4",
                 ("Roof Edge",), wastage_pct=5, tintable=True,
                 durability="15+ years", maintenance="None.",
                 best_for="Crisp modern roof lines."),
    )
}


def materials_for(component: str) -> list[str]:
    return [name for name, m in MATERIALS.items() if component in m.components]


# Default design applied to newly detected components.
DEFAULT_DESIGN: dict[str, str] = {
    "Main Walls": "Exterior Emulsion Paint",
    "Parapet": "Exterior Emulsion Paint",
    "Balconies": "Texture Finish",
    "Pillars": "Natural Stone Cladding",
    "Gate": "Enamel Paint (Metal/Wood)",
    "Windows": KEEP_EXISTING,
    "Doors": KEEP_EXISTING,
    "Railings": "Glass Railing (12 mm)",
    "Roof Edge": "Granite Coping",
}

# ---- Estimation assumptions ------------------------------------------------
STANDARD_DOOR_HEIGHT_FT = 7.0
STANDARD_WINDOW_HEIGHT_FT = 4.0
STOREY_HEIGHT_FT = 10.0
PARAPET_HEIGHT_FT = 3.0
PARAPET_FRACTION_OF_FACADE = 0.09  # ~3 ft on a two-storey (~33 ft) facade

# ---- Image quality gates ---------------------------------------------------
MAX_IMAGE_SIDE = 1280  # downscale for speed and bandwidth
MIN_IMAGE_SIDE = 400
MIN_SHARPNESS = 25.0  # variance of Laplacian
WARN_SHARPNESS = 80.0
MIN_BRIGHTNESS, MAX_BRIGHTNESS = 35.0, 230.0
MIN_CONTRAST = 18.0
MIN_FACADE_COVERAGE = 0.12  # facade must fill >= 12 % of the frame

# ---- Models & storage ------------------------------------------------------
SCENE_MODEL_ID = os.getenv("SCENE_MODEL_ID", "nvidia/segformer-b2-finetuned-ade-512-512")
PROMPT_MODEL_ID = os.getenv("PROMPT_MODEL_ID", "CIDAS/clipseg-rd64-refined")
DB_PATH = os.getenv("RENOVATION_DB_PATH", "data/projects.db")
