"""Session state, cached resources and project <-> session mapping.

Widget keys start with ``w:`` so they can be cleared together when a new image or
project is loaded (Streamlit would otherwise keep stale widget values).
"""

from __future__ import annotations

import copy
import json
import uuid
from typing import Any

import streamlit as st
from PIL import Image

from renovation import config
from renovation.config import COMPONENTS, DEFAULT_DESIGN, KEEP_EXISTING, MATERIALS
from renovation.costing import Rate, default_rates
from renovation.detection import StructureDetector
from renovation.estimation import Scale, ScaleMethod, resolve_scale
from renovation.quality import assess_quality
from renovation.regions import Masks
from renovation.rendering import Design, Selection, render_design
from renovation.storage import Project, ProjectStore

WIDGET_PREFIX = "w:"
MAX_CACHED_RENDERS = 8

_DEFAULTS: dict[str, Any] = {
    "image": None,
    "image_name": "",
    "image_token": None,
    "quality": None,
    "auto_masks": None,
    "masks": None,
    "masks_version": 0,
    "designs": {},
    "active_design": None,
    "scale_method": ScaleMethod.STOREYS.value,
    "storeys": 2,
    "facade_width": 30.0,
    "view_angle": 0,
    "base_overrides": {},
    "overrides": {},
    "base_rates": {},
    "rates": {},
    "project_id": None,
    "project_name": "My house",
    "renders": {},
    "report_pdf": None,
}


@st.cache_resource(show_spinner="Loading AI models (first run downloads ~700 MB)...")
def get_detector() -> StructureDetector:
    return StructureDetector()


@st.cache_resource
def get_store() -> ProjectStore:
    return ProjectStore(config.DB_PATH)


def init() -> None:
    for key, value in _DEFAULTS.items():
        st.session_state.setdefault(key, copy.deepcopy(value))
    if not st.session_state.base_rates:
        st.session_state.base_rates = {n: [r.material, r.labour] for n, r in default_rates().items()}


def clear_widgets() -> None:
    for key in [k for k in st.session_state if str(k).startswith(WIDGET_PREFIX)]:
        del st.session_state[key]


def reset_project(keep: tuple[str, ...] = ()) -> None:
    clear_widgets()
    for key, value in _DEFAULTS.items():
        if key not in keep:
            st.session_state[key] = copy.deepcopy(value)
    init()


# ---------------------------------------------------------------------------
# Image and masks
# ---------------------------------------------------------------------------

def set_image(image: Image.Image, name: str) -> None:
    """Start a fresh analysis (and a new unsaved project) for a new photo."""
    reset_project(keep=("project_name",))
    st.session_state.image = image
    st.session_state.image_name = name
    st.session_state.image_token = uuid.uuid4().hex
    st.session_state.quality = assess_quality(image)


def set_masks(masks: Masks, *, from_ai: bool = False) -> None:
    st.session_state.masks = masks
    st.session_state.masks_version += 1
    if from_ai:
        st.session_state.auto_masks = {n: m.copy() for n, m in masks.items()}
    ensure_designs()


def has_masks() -> bool:
    return bool(st.session_state.masks)


# ---------------------------------------------------------------------------
# Designs
# ---------------------------------------------------------------------------

def default_selection(component: str) -> dict[str, str]:
    material = DEFAULT_DESIGN.get(component, KEEP_EXISTING)
    color = MATERIALS[material].color if material in MATERIALS else "#FFFFFF"
    return {"material": material, "color": color}


def ensure_designs() -> None:
    designs: dict = st.session_state.designs
    if not designs:
        designs["Design A"] = {}
        st.session_state.active_design = "Design A"
    for design in designs.values():
        for component in COMPONENTS:
            design.setdefault(component, default_selection(component))


def design(name: str | None = None) -> Design:
    raw = st.session_state.designs.get(name or st.session_state.active_design, {})
    return {c: Selection(s["material"], s["color"]) for c, s in raw.items()}


# ---------------------------------------------------------------------------
# Derived values
# ---------------------------------------------------------------------------

def current_scale() -> Scale:
    return resolve_scale(
        st.session_state.masks,
        ScaleMethod(st.session_state.scale_method),
        storeys=int(st.session_state.storeys),
        width_ft=float(st.session_state.facade_width),
    )


def current_rates() -> dict[str, Rate]:
    source = st.session_state.rates or st.session_state.base_rates
    return {n: Rate(float(v[0]), float(v[1])) for n, v in source.items()}


def render(design_name: str) -> Image.Image:
    """Render a design, memoised per image, mask version, design and scale."""
    ppf = round(current_scale().pixels_per_foot, 1)
    selections = st.session_state.designs[design_name]
    key = (st.session_state.image_token, st.session_state.masks_version,
           json.dumps(selections, sort_keys=True), ppf)
    cache: dict = st.session_state.renders
    if key not in cache:
        if len(cache) >= MAX_CACHED_RENDERS:
            cache.pop(next(iter(cache)))
        cache[key] = render_design(st.session_state.image, st.session_state.masks, design(design_name), ppf)
    return cache[key]


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

_PERSISTED = ("designs", "active_design", "scale_method", "storeys", "facade_width", "view_angle", "image_name")


def to_project() -> Project:
    state = {key: st.session_state[key] for key in _PERSISTED}
    state["overrides"] = st.session_state.overrides
    state["rates"] = st.session_state.rates or st.session_state.base_rates
    return Project(
        name=st.session_state.project_name.strip() or "Untitled",
        image=st.session_state.image,
        masks=st.session_state.masks,
        state=state,
        id=st.session_state.project_id,
    )


def load_project(project: Project) -> None:
    reset_project()
    st.session_state.project_id = project.id
    st.session_state.project_name = project.name
    st.session_state.image = project.image
    st.session_state.image_token = uuid.uuid4().hex
    st.session_state.quality = assess_quality(project.image)
    for key in _PERSISTED:
        if key in project.state:
            st.session_state[key] = project.state[key]
    st.session_state.base_overrides = project.state.get("overrides", {})
    st.session_state.overrides = dict(st.session_state.base_overrides)
    saved_rates = project.state.get("rates", {})
    st.session_state.base_rates.update({k: v for k, v in saved_rates.items() if k in MATERIALS})
    set_masks(project.masks, from_ai=True)
