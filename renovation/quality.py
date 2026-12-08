"""Image loading and usability checks (requirement 5.1)."""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from renovation import config


class InvalidImageError(ValueError):
    pass


@dataclass(frozen=True)
class QualityReport:
    width: int
    height: int
    sharpness: float
    brightness: float
    contrast: float
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def load_image(data: bytes, max_side: int = config.MAX_IMAGE_SIDE) -> Image.Image:
    """Decode bytes into an upright RGB image no larger than ``max_side``."""
    try:
        image = Image.open(io.BytesIO(data))
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise InvalidImageError("The file is not a readable image.") from exc
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return image


def assess_quality(image: Image.Image) -> QualityReport:
    gray = np.asarray(image.convert("L"))
    width, height = image.size
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    contrast = float(gray.std())

    errors: list[str] = []
    warnings: list[str] = []
    if min(width, height) < config.MIN_IMAGE_SIDE:
        errors.append(
            f"Resolution is too low ({width}x{height}). Use a photo at least "
            f"{config.MIN_IMAGE_SIDE}px on the shorter side."
        )
    if sharpness < config.MIN_SHARPNESS:
        errors.append("The photo is blurry. Hold the camera steady and tap to focus on the house.")
    elif sharpness < config.WARN_SHARPNESS:
        warnings.append("The photo is slightly soft; fine details may be missed.")
    if brightness < config.MIN_BRIGHTNESS:
        errors.append("The photo is too dark. Retake it in daylight.")
    elif brightness > config.MAX_BRIGHTNESS:
        errors.append("The photo is over-exposed. Avoid shooting against direct sun.")
    if contrast < config.MIN_CONTRAST:
        errors.append("The photo has very low contrast (fog, glare or haze). Retake in clear light.")

    return QualityReport(width, height, sharpness, brightness, contrast, errors, warnings)


PHOTO_GUIDELINES = (
    "Stand across the road and capture the full front of the house, including the roof line.",
    "Face the house as straight-on as possible (front elevation).",
    "Shoot in daylight; avoid strong backlight, night shots and heavy shadows.",
    "Keep trees, cars and people out of the frame where possible.",
)
