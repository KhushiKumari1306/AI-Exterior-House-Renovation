from renovation.regions import Box, EditMode, apply_box, make_exclusive, render_overlay
from tests.conftest import H, W, box_mask


def test_make_exclusive_later_components_win():
    walls = box_mask(0, 100, 0, 100)
    windows = box_mask(20, 40, 20, 40)
    result = make_exclusive({"Windows": windows, "Main Walls": walls})
    assert result["Windows"][30, 30] and not result["Main Walls"][30, 30]
    assert list(result) == ["Main Walls", "Windows"]


def test_add_box_reassigns_pixels(masks):
    edited = apply_box(masks, "Pillars", Box(0.1, 0.3, 0.2, 0.9), EditMode.ADD, (H, W))
    y, x = int(0.5 * H), int(0.15 * W)
    assert edited["Pillars"][y, x]
    assert not edited["Main Walls"][y, x]


def test_erase_box_only_affects_target(masks):
    edited = apply_box(masks, "Windows", Box(0, 0, 1, 1), EditMode.ERASE, (H, W))
    assert "Windows" not in edited
    assert (edited["Main Walls"] == masks["Main Walls"]).all()


def test_overlay_keeps_image_size(house_image, masks):
    assert render_overlay(house_image, masks, highlight=Box(0.1, 0.1, 0.5, 0.5)).size == house_image.size
