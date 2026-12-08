import numpy as np
import pytest

from renovation.config import KEEP_EXISTING, MATERIALS
from renovation.rendering import Selection, make_texture, render_design


def test_render_changes_only_selected_regions(house_image, masks):
    design = {
        "Main Walls": Selection("Natural Stone Cladding", "#8C7B6B"),
        "Windows": Selection(KEEP_EXISTING, "#ffffff"),
    }
    original = np.asarray(house_image)
    result = np.asarray(render_design(house_image, masks, design, ppf=10))

    assert result.shape == original.shape
    assert (result[masks["Windows"]] == original[masks["Windows"]]).all()
    assert (result[masks["Main Walls"]] != original[masks["Main Walls"]]).any()
    outside = ~np.logical_or.reduce(list(masks.values()))
    outside[:, :25] = outside[:, -25:] = False  # ignore feathered edges
    assert (result[outside] == original[outside]).all()


def test_render_is_deterministic(house_image, masks):
    design = {"Main Walls": Selection("Texture Finish", "#C9B79C")}
    first = np.asarray(render_design(house_image, masks, design, ppf=10))
    second = np.asarray(render_design(house_image, masks, design, ppf=10))
    assert (first == second).all()


@pytest.mark.parametrize("pattern", sorted({m.pattern for m in MATERIALS.values()}))
def test_every_pattern_renders(pattern):
    texture, alpha = make_texture(pattern, "#808080", (60, 80), ppf=10)
    assert texture.shape == (60, 80, 3) and alpha.shape == (60, 80)
    assert texture.min() >= 0 and texture.max() <= 1
