"""Region map operations: exclusivity, manual correction and overlay rendering."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import cv2
import numpy as np
from PIL import Image

from renovation.config import COMPONENTS

Masks = dict[str, np.ndarray]


class EditMode(str, Enum):
    ADD = "Add area"
    ERASE = "Erase area"


@dataclass(frozen=True)
class Box:
    """Rectangle in fractional image coordinates (0..1)."""

    x0: float
    y0: float
    x1: float
    y1: float

    def to_pixels(self, width: int, height: int) -> tuple[int, int, int, int]:
        return (
            int(round(min(self.x0, self.x1) * width)),
            int(round(min(self.y0, self.y1) * height)),
            int(round(max(self.x0, self.x1) * width)),
            int(round(max(self.y0, self.y1) * height)),
        )


def make_exclusive(masks: Masks) -> Masks:
    """Ensure every pixel belongs to at most one component; later components in COMPONENTS win."""
    order = [n for n in COMPONENTS if n in masks] + [n for n in masks if n not in COMPONENTS]
    claimed = None
    result: Masks = {}
    for name in reversed(order):
        mask = masks[name].astype(bool)
        if claimed is None:
            claimed = np.zeros_like(mask)
        result[name] = mask & ~claimed
        claimed |= result[name]
    return {n: result[n] for n in order}


def apply_box(masks: Masks, component: str, box: Box, mode: EditMode, shape: tuple[int, int]) -> Masks:
    """Add or erase a rectangle for one component, keeping masks exclusive.

    Adding re-assigns the pixels from whichever component held them.
    """
    height, width = shape
    x0, y0, x1, y1 = box.to_pixels(width, height)
    region = np.zeros((height, width), dtype=bool)
    region[y0:y1, x0:x1] = True

    updated = {n: m.copy() for n, m in masks.items()}
    if mode is EditMode.ADD:
        for name in updated:
            updated[name] &= ~region
        updated[component] = updated.get(component, np.zeros_like(region)) | region
    else:
        if component in updated:
            updated[component] &= ~region
    return {n: m for n, m in updated.items() if m.any()}


def coverage(masks: Masks) -> dict[str, float]:
    return {name: float(mask.mean()) for name, mask in masks.items()}


def render_overlay(
    image: Image.Image,
    masks: Masks,
    highlight: Box | None = None,
    alpha: float = 0.45,
) -> Image.Image:
    """Colour each component and outline it; optionally draw a pending edit box."""
    base = np.asarray(image.convert("RGB")).astype(np.float32)
    out = base.copy()
    for name, mask in masks.items():
        color = np.array(COMPONENTS[name].color if name in COMPONENTS else (200, 200, 200), np.float32)
        out[mask] = (1 - alpha) * base[mask] + alpha * color
    out = out.astype(np.uint8)
    for name, mask in masks.items():
        color = COMPONENTS[name].color if name in COMPONENTS else (200, 200, 200)
        contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, contours, -1, color, 2)
    if highlight is not None:
        h, w = out.shape[:2]
        x0, y0, x1, y1 = highlight.to_pixels(w, h)
        cv2.rectangle(out, (x0, y0), (x1, y1), (255, 255, 255), 3)
        cv2.rectangle(out, (x0, y0), (x1, y1), (0, 0, 0), 1)
    return Image.fromarray(out)
