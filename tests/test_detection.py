import numpy as np

from renovation.detection import (
    combine_predictions,
    derive_roof_regions,
    drop_overlapping,
    keep_tall,
    snap_to_rectangles,
)
from tests.conftest import box_mask

ID2LABEL = {0: "sky", 1: "building", 2: "fence", 3: "column"}


def _scene() -> np.ndarray:
    labels = np.zeros((200, 300), dtype=np.int64)
    labels[50:200, 40:260] = 1  # building
    return labels


def test_combine_assigns_prompt_regions_inside_building():
    probs = {"Windows": np.zeros((200, 300), np.float32)}
    probs["Windows"][100:140, 80:120] = 0.9
    result = combine_predictions(_scene(), ID2LABEL, probs)

    assert {"Main Walls", "Windows", "Parapet", "Roof Edge"} <= set(result.masks)
    assert result.masks["Windows"][120, 100]
    assert not result.masks["Main Walls"][120, 100]
    assert 0.5 < result.facade_coverage < 0.6


def test_combined_masks_are_mutually_exclusive():
    probs = {"Windows": np.zeros((200, 300), np.float32), "Doors": np.zeros((200, 300), np.float32)}
    probs["Windows"][100:140, 80:120] = 0.9
    probs["Doors"][150:200, 150:180] = 0.9
    masks = combine_predictions(_scene(), ID2LABEL, probs).masks
    stacked = np.sum([m.astype(int) for m in masks.values()], axis=0)
    assert stacked.max() == 1


def test_prompts_far_from_building_are_ignored():
    probs = {"Windows": np.zeros((200, 300), np.float32)}
    probs["Windows"][0:20, 0:30] = 0.95  # in the sky
    assert "Windows" not in combine_predictions(_scene(), ID2LABEL, probs).masks


def test_scene_classes_feed_components():
    labels = _scene()
    labels[60:190, 60:75] = 3  # tall column
    masks = combine_predictions(labels, ID2LABEL, {}).masks
    assert masks["Pillars"][100, 65]


def test_roof_regions_follow_top_boundary():
    envelope = box_mask(50, 200, 40, 260)
    parapet, roof_edge = derive_roof_regions(envelope)
    assert parapet[50:55, 100].all() and not parapet[150, 100]
    assert roof_edge[50, 100] and roof_edge.sum() < parapet.sum()


def test_roof_regions_skip_columns_touching_frame_top():
    envelope = box_mask(0, 200, 0, 100) | box_mask(50, 200, 100, 300)
    parapet, _ = derive_roof_regions(envelope)
    assert not parapet[:, :100].any()
    assert parapet[52, 200]


def test_snap_to_rectangles_fills_compact_blobs_only():
    blob = box_mask(10, 50, 10, 50)
    blob[10:20, 10:20] = False  # 94 % fill -> snapped
    sparse = np.eye(60, dtype=bool)  # diagonal line -> not snapped
    assert snap_to_rectangles(blob)[15, 15]
    assert snap_to_rectangles(sparse).sum() == sparse.sum()


def test_keep_tall_filters_by_aspect_ratio():
    tall = box_mask(0, 100, 0, 10)
    wide = box_mask(150, 160, 0, 100)
    kept = keep_tall(tall | wide, min_aspect=2.0)
    assert kept[50, 5] and not kept[155, 50]


def test_drop_overlapping_removes_regions_inside_occluder():
    door_on_gate = box_mask(100, 150, 100, 130)
    real_door = box_mask(100, 150, 10, 30)
    gate = box_mask(90, 160, 90, 140)
    kept = drop_overlapping(door_on_gate | real_door, gate)
    assert kept[120, 20] and not kept[120, 110]
