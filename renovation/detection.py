"""Exterior structure identification (requirement 5.2).

Two pretrained models are combined because no single public model covers every
component a renovation needs:

* SegFormer-B2 (ADE20K) gives a crisp building envelope against sky / trees and
  generic classes such as fence, railing and column. ADE20K labels windows and
  doors on facades as "building", so it cannot separate them on its own.
* CLIPSeg (open vocabulary) localises facade parts from text prompts
  ("a window", "a metal gate", ...).

Parapet and roof edge have no detector and are derived geometrically from the
top boundary of the envelope. All post-processing is pure NumPy/OpenCV so it can
be unit-tested without the models.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from renovation import config
from renovation.regions import make_exclusive

log = logging.getLogger(__name__)

FACADE_LABELS = frozenset({"wall", "building", "house"})
SCENE_PART_LABELS: dict[str, frozenset[str]] = {
    "Railings": frozenset({"railing", "bannister"}),
    "Pillars": frozenset({"column"}),
    "Gate": frozenset({"fence"}),
}
PROMPTS: dict[str, tuple[str, ...]] = {
    "Windows": ("a window", "glass windows of a house"),
    "Doors": ("a door", "the front door of a house"),
    "Gate": ("a metal gate", "a compound gate"),
    "Balconies": ("a balcony",),
    "Pillars": ("a pillar", "a column"),
    "Railings": ("a balcony railing", "a railing"),
}
PROMPT_THRESHOLD: dict[str, float] = {
    "Windows": 0.40, "Doors": 0.45, "Gate": 0.45,
    "Balconies": 0.45, "Pillars": 0.45, "Railings": 0.40,
}
# CLIPSeg works at 352 px, which merges neighbouring windows; these prompts are
# also run on overlapping 2x2 tiles and averaged with the full-frame result.
TILED_PROMPTS = frozenset({"Windows"})
RECTANGULAR = frozenset({"Windows", "Doors", "Gate"})
MIN_RECT_FILL = 0.6  # blob/bbox ratio above which a blob is snapped to its bbox
MIN_PILLAR_ASPECT = 2.0  # pillars are tall: bbox height / width
MIN_COMPONENT_FRACTION = 0.0005  # drop specks smaller than 0.05 % of the image
# Real doors and pillars are much larger than specks; smaller hits are false positives.
MIN_FRACTION_BY_COMPONENT = {"Doors": 0.003, "Pillars": 0.003}


@dataclass
class Detection:
    masks: dict[str, np.ndarray]  # component name -> bool mask (H, W)
    facade_coverage: float  # fraction of the frame occupied by the building


# ---------------------------------------------------------------------------
# Pure post-processing
# ---------------------------------------------------------------------------

def remove_small(mask: np.ndarray, min_pixels: int) -> np.ndarray:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    keep = np.zeros(count, dtype=bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= min_pixels
    return keep[labels]


def snap_to_rectangles(mask: np.ndarray, min_fill: float = MIN_RECT_FILL) -> np.ndarray:
    """Replace compact blobs by their bounding boxes (windows, doors and gates are rectangular)."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    out = mask.copy()
    for i in range(1, count):
        x, y, w, h, area = stats[i]
        if area / float(w * h) >= min_fill:
            out[y:y + h, x:x + w] = True
    return out


def keep_tall(mask: np.ndarray, min_aspect: float) -> np.ndarray:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    keep = np.zeros(count, dtype=bool)
    keep[1:] = stats[1:, cv2.CC_STAT_HEIGHT] >= min_aspect * stats[1:, cv2.CC_STAT_WIDTH]
    return keep[labels]


def drop_overlapping(mask: np.ndarray, occluder: np.ndarray, max_overlap: float = 0.5) -> np.ndarray:
    """Remove regions of ``mask`` that lie mostly inside ``occluder`` (e.g. 'doors' found on a gate)."""
    count, labels = cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)
    if count <= 1 or not occluder.any():
        return mask
    sizes = np.bincount(labels.ravel(), minlength=count)
    inside = np.bincount(labels[occluder].ravel(), minlength=count)
    keep = inside <= max_overlap * np.maximum(sizes, 1)
    keep[0] = False
    return keep[labels]


def top_boundary(envelope: np.ndarray) -> np.ndarray:
    """Row index of the first envelope pixel per column, -1 where the column is empty."""
    has = envelope.any(axis=0)
    top = np.argmax(envelope, axis=0)
    return np.where(has, top, -1)


def derive_roof_regions(envelope: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (parapet, roof_edge) masks from the top boundary of the building envelope.

    Columns where the building touches the top of the frame are skipped because
    the roof line is not visible there.
    """
    height, width = envelope.shape
    parapet = np.zeros_like(envelope)
    roof_edge = np.zeros_like(envelope)
    rows = np.where(envelope.any(axis=1))[0]
    if rows.size == 0:
        return parapet, roof_edge

    band = max(3, int(config.PARAPET_FRACTION_OF_FACADE * (rows[-1] - rows[0] + 1)))
    edge = max(2, int(0.012 * height))
    top = top_boundary(envelope)
    y = np.arange(height)[:, None]
    visible = (top > 0)[None, :]
    parapet = visible & (y >= top[None, :]) & (y < top[None, :] + band) & envelope
    roof_edge = visible & (y >= top[None, :]) & (y < top[None, :] + edge) & envelope
    return parapet, roof_edge


def combine_predictions(
    scene_labels: np.ndarray,
    id2label: dict[int, str],
    prompt_probs: dict[str, np.ndarray],
) -> Detection:
    """Fuse scene segmentation and prompt probabilities into exclusive component masks."""
    height, width = scene_labels.shape
    min_pixels = max(1, int(MIN_COMPONENT_FRACTION * height * width))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))

    def label_mask(names: frozenset[str]) -> np.ndarray:
        ids = [i for i, label in id2label.items() if label.strip() in names]
        return np.isin(scene_labels, ids)

    facade = label_mask(FACADE_LABELS)
    facade = cv2.morphologyEx(facade.astype(np.uint8), cv2.MORPH_CLOSE, kernel).astype(bool)
    facade = remove_small(facade, 20 * min_pixels)

    scene_parts = {name: label_mask(labels) for name, labels in SCENE_PART_LABELS.items()}

    # Search region for parts: the building plus scene-detected parts, holes filled,
    # with a margin because gates and railings often sit just outside the envelope.
    margin = max(5, int(0.03 * max(height, width)))
    region = facade | np.logical_or.reduce(list(scene_parts.values()))
    region = cv2.dilate(region.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_RECT, (margin, margin)))
    contours, _ = cv2.findContours(region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    near_facade = cv2.drawContours(np.zeros_like(region), contours, -1, 1, cv2.FILLED).astype(bool)

    # Each pixel goes to the strongest prompt that clears its own threshold.
    parts: dict[str, np.ndarray] = {}
    if prompt_probs:
        names = list(prompt_probs)
        stack = np.stack([prompt_probs[n] for n in names])
        winner = stack.argmax(axis=0)
        for idx, name in enumerate(names):
            parts[name] = (winner == idx) & (stack[idx] >= PROMPT_THRESHOLD.get(name, 0.4))

    for name, mask in scene_parts.items():
        parts[name] = parts.get(name, np.zeros_like(facade)) | mask

    for name, mask in parts.items():
        mask = mask & near_facade
        mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, kernel).astype(bool)
        fraction = MIN_FRACTION_BY_COMPONENT.get(name, MIN_COMPONENT_FRACTION)
        mask = remove_small(mask, max(min_pixels, int(fraction * height * width)))
        if name in RECTANGULAR:
            mask = snap_to_rectangles(mask)
        if name == "Pillars":
            mask = keep_tall(mask, MIN_PILLAR_ASPECT)
        parts[name] = mask
    if "Doors" in parts:
        parts["Doors"] = drop_overlapping(parts["Doors"], parts["Gate"])

    envelope = facade.copy()
    for name, mask in parts.items():
        if name != "Gate":
            envelope |= mask
    parapet, roof_edge = derive_roof_regions(envelope)

    masks = {"Main Walls": envelope, "Parapet": parapet, "Roof Edge": roof_edge, **parts}
    masks = make_exclusive(masks)
    masks = {n: m for n, m in masks.items() if m.sum() >= min_pixels}
    return Detection(masks=masks, facade_coverage=float(envelope.mean()))


# ---------------------------------------------------------------------------
# Model wrapper
# ---------------------------------------------------------------------------

def _from_pretrained(cls, model_id: str):
    """Prefer the local cache so the app starts offline once models are downloaded."""
    try:
        return cls.from_pretrained(model_id, local_files_only=True)
    except OSError:
        log.info("Downloading %s", model_id)
        return cls.from_pretrained(model_id)


class StructureDetector:
    def __init__(
        self,
        scene_model_id: str = config.SCENE_MODEL_ID,
        prompt_model_id: str = config.PROMPT_MODEL_ID,
    ) -> None:
        import torch
        from transformers import CLIPSegForImageSegmentation, CLIPSegProcessor, SegformerForSemanticSegmentation

        try:  # transformers >= 5 without torchvision
            from transformers import SegformerImageProcessorPil as SegformerImageProcessor
        except ImportError:
            from transformers import SegformerImageProcessor

        self._torch = torch
        self._scene_processor = _from_pretrained(SegformerImageProcessor, scene_model_id)
        self._scene_model = _from_pretrained(SegformerForSemanticSegmentation, scene_model_id).eval()
        self._prompt_processor = _from_pretrained(CLIPSegProcessor, prompt_model_id)
        self._prompt_model = _from_pretrained(CLIPSegForImageSegmentation, prompt_model_id).eval()

    def _scene_labels(self, image: Image.Image) -> np.ndarray:
        torch = self._torch
        inputs = self._scene_processor(images=image, return_tensors="pt")
        with torch.inference_mode():
            logits = self._scene_model(**inputs).logits
        logits = torch.nn.functional.interpolate(
            logits, size=(image.height, image.width), mode="bilinear", align_corners=False
        )
        return logits.argmax(dim=1)[0].numpy()

    def _prompt_probabilities(
        self, image: Image.Image, prompts: dict[str, tuple[str, ...]]
    ) -> dict[str, np.ndarray]:
        """Per-component probability map: max over that component's prompts."""
        torch = self._torch
        texts = [t for group in prompts.values() for t in group]
        inputs = self._prompt_processor(
            text=texts, images=[image] * len(texts), padding=True, return_tensors="pt"
        )
        with torch.inference_mode():
            logits = self._prompt_model(**inputs).logits
        probs = torch.sigmoid(logits.reshape(len(texts), *logits.shape[-2:]))
        probs = torch.nn.functional.interpolate(
            probs[:, None], size=(image.height, image.width), mode="bilinear", align_corners=False
        )[:, 0].numpy()

        result, i = {}, 0
        for name, group in prompts.items():
            result[name] = probs[i:i + len(group)].max(axis=0)
            i += len(group)
        return result

    def _tiled_probabilities(
        self, image: Image.Image, prompts: dict[str, tuple[str, ...]], overlap: float = 0.3
    ) -> dict[str, np.ndarray]:
        width, height = image.size
        tile_w, tile_h = int(width / (2 - overlap)), int(height / (2 - overlap))
        acc = {name: np.zeros((height, width), np.float32) for name in prompts}
        hits = np.zeros((height, width), np.float32)
        for y in (0, height - tile_h):
            for x in (0, width - tile_w):
                tile = self._prompt_probabilities(image.crop((x, y, x + tile_w, y + tile_h)), prompts)
                for name in prompts:
                    acc[name][y:y + tile_h, x:x + tile_w] += tile[name]
                hits[y:y + tile_h, x:x + tile_w] += 1
        return {name: a / hits for name, a in acc.items()}

    def detect(self, image: Image.Image) -> Detection:
        image = image.convert("RGB")
        probs = self._prompt_probabilities(image, PROMPTS)
        tiled = self._tiled_probabilities(image, {n: PROMPTS[n] for n in TILED_PROMPTS})
        for name, tile_probs in tiled.items():
            probs[name] = (probs[name] + tile_probs) / 2
        return combine_predictions(self._scene_labels(image), self._scene_model.config.id2label, probs)
