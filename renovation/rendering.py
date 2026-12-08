"""Material visualisation (requirement 5.4).

Each material is rendered as a procedural texture sized in real-world feet
(using the image scale), then modulated by the original photo's luminance so
shadows, mouldings and depth cues are preserved. Mask edges are feathered.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from renovation.config import COMPONENTS, KEEP_EXISTING, MATERIALS
from renovation.regions import Masks

SHADING_STRENGTH = 0.85  # 0 = flat colour, 1 = full original shading
SEED = 7  # deterministic textures so re-renders are identical


@dataclass(frozen=True)
class Selection:
    material: str
    color: str  # hex


Design = dict[str, Selection]


def hex_to_rgb(color: str) -> np.ndarray:
    color = color.lstrip("#")
    return np.array([int(color[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0


def _grain(shape: tuple[int, int], sigma: float, rng: np.random.Generator) -> np.ndarray:
    noise = rng.standard_normal(shape).astype(np.float32)
    noise = cv2.GaussianBlur(noise, (0, 0), max(sigma, 0.5))
    return noise / (noise.std() + 1e-6)


def make_texture(pattern: str, color: str, shape: tuple[int, int], ppf: float) -> tuple[np.ndarray, np.ndarray]:
    """Return (rgb texture in 0..1, per-pixel opacity in 0..1) for a pattern."""
    height, width = shape
    rng = np.random.default_rng(SEED)
    base = hex_to_rgb(color)
    tex = np.broadcast_to(base, (height, width, 3)).copy()
    alpha = np.ones((height, width), np.float32)
    y, x = np.mgrid[0:height, 0:width]
    line = max(1, int(ppf * 0.03))

    if pattern == "texture":
        tex *= (1 + 0.06 * _grain(shape, ppf * 0.04, rng))[..., None]
    elif pattern == "tiles":  # 2 x 1 ft tiles with grout
        tw, th = max(4, int(2 * ppf)), max(3, int(ppf))
        jitter = rng.uniform(0.94, 1.06, (height // th + 2, width // tw + 2)).astype(np.float32)
        tex *= jitter[y // th, x // tw][..., None]
        grout = (x % tw < line) | (y % th < line)
        tex[grout] = tex[grout] * 0.75 + 0.2
    elif pattern == "stone":  # random ashlar courses
        course = max(4, int(0.6 * ppf))
        rows = y // course
        offsets = rng.integers(0, max(2, int(1.5 * ppf)), height // course + 2)
        block_w = max(6, int(1.2 * ppf))
        cols = (x + offsets[rows]) // block_w
        shade = rng.uniform(0.75, 1.2, (height // course + 2, width // block_w + 4)).astype(np.float32)
        tex *= shade[rows, cols][..., None]
        tex *= (1 + 0.08 * _grain(shape, ppf * 0.05, rng))[..., None]
        joints = (y % course < line) | ((x + offsets[rows]) % block_w < line)
        tex[joints] *= 0.45
    elif pattern == "panels":  # 4 ft wide sheets with grooves
        pw = max(6, int(4 * ppf))
        tex *= (0.96 + 0.08 * (x % pw) / pw)[..., None]
        tex[(x % pw) < line * 2] *= 0.55
    elif pattern == "wood":  # horizontal planks with grain
        ph = max(3, int(0.5 * ppf))
        planks = rng.uniform(0.85, 1.12, height // ph + 2).astype(np.float32)
        streak = cv2.GaussianBlur(rng.standard_normal((height, 1)).astype(np.float32), (0, 0), 1.5)
        grain = 1 + 0.10 * np.sin(x / max(ppf * 0.15, 1) + 6 * streak)
        tex *= (planks[y // ph] * grain)[..., None]
        tex[y % ph < line] *= 0.5
    elif pattern == "glass":
        alpha[:] = 0.55
        tex *= (1 + 0.25 * (1 - y / max(height, 1)))[..., None]  # sky reflection gradient
    elif pattern == "glass_railing":
        alpha[:] = 0.45
        alpha[(y % max(4, int(3.5 * ppf))) < line * 3] = 1.0  # handrail
    elif pattern == "metal_railing":
        gap = max(4, int(0.4 * ppf))
        bars = (x % gap) < max(2, line * 2)
        alpha[:] = 0.0
        alpha[bars] = 1.0
        alpha[(y % max(4, int(3.5 * ppf))) < line * 3] = 1.0
    return np.clip(tex, 0, 1), alpha


def apply_material(
    photo: np.ndarray, mask: np.ndarray, texture: np.ndarray, alpha: np.ndarray
) -> np.ndarray:
    """Blend a texture into ``photo`` (float 0..1) inside ``mask`` while keeping the photo's shading."""
    if not mask.any():
        return photo
    lum = photo @ np.array([0.299, 0.587, 0.114], np.float32)
    reference = float(np.median(lum[mask])) or 0.5
    shade = np.clip(lum / reference, 0.25, 1.6)
    shade = 1 + SHADING_STRENGTH * (shade - 1)
    shaded = np.clip(texture * shade[..., None], 0, 1)

    soft = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 1.2) * mask.astype(np.float32)
    soft = np.maximum(soft, mask * 0.85)  # feather only the outer edge
    weight = (soft * alpha)[..., None]
    return photo * (1 - weight) + shaded * weight


def render_design(image: Image.Image, masks: Masks, design: Design, ppf: float) -> Image.Image:
    photo = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
    shape = photo.shape[:2]
    for component in COMPONENTS:
        selection = design.get(component)
        if component not in masks or selection is None or selection.material == KEEP_EXISTING:
            continue
        material = MATERIALS[selection.material]
        texture, alpha = make_texture(material.pattern, selection.color, shape, ppf)
        photo = apply_material(photo, masks[component], texture, alpha)
    return Image.fromarray((np.clip(photo, 0, 1) * 255).astype(np.uint8))
