import math

import pytest

from renovation.config import KEEP_EXISTING, Basis
from renovation.estimation import (
    Scale,
    ScaleMethod,
    measure,
    quantities,
    required_quantity,
    resolve_scale,
    scale_from_components,
    scale_from_storeys,
    scale_from_width,
)
from renovation.rendering import Selection
from tests.conftest import box_mask


def test_storey_scale_uses_facade_height(masks):
    # facade rows 40..199 -> 160 px for 1 storey (10 ft) + parapet (3 ft)
    scale = scale_from_storeys(masks, storeys=1)
    assert scale.pixels_per_foot == pytest.approx(160 / 13)


def test_width_scale_uses_facade_width(masks):
    assert scale_from_width(masks, 26).pixels_per_foot == pytest.approx(260 / 26)


def test_auto_scale_prefers_a_plausible_door(masks):
    scale = scale_from_components(masks)  # door 70 px tall = 7 ft -> 10 px/ft -> facade 16 ft
    assert scale.pixels_per_foot == pytest.approx(10)
    assert "Door" in scale.detail


def test_auto_scale_must_agree_with_storey_count(masks):
    # door and windows both imply a 16 ft facade
    assert scale_from_components(masks, expected_height_ft=16) is not None
    assert scale_from_components(masks, expected_height_ft=33) is None


def test_auto_scale_rejects_implausible_reference_and_falls_back(masks):
    masks = {**masks, "Doors": box_mask(190, 200, 130, 134)}  # tiny "door"
    masks.pop("Windows")
    assert scale_from_components(masks) is None
    scale = resolve_scale(masks, ScaleMethod.AUTO, storeys=1)
    assert "No reliable" in scale.detail


def test_measure_area_length_and_angle(masks):
    scale = Scale(10.0, "test", "")
    straight = measure(masks, scale)
    assert straight["Windows"].value == pytest.approx(2 * 40 * 40 / 100)
    assert straight["Windows"].basis is Basis.AREA
    assert straight["Railings"].value == pytest.approx(100 / 10)  # 100 px run
    assert straight["Railings"].basis is Basis.LENGTH

    angled = measure(masks, scale, view_angle_deg=60)
    assert angled["Windows"].value == pytest.approx(straight["Windows"].value / math.cos(math.radians(60)), rel=1e-2)


def test_pillar_surface_factor_applied():
    scale = Scale(10.0, "test", "")
    pillars = {"Pillars": box_mask(0, 100, 0, 10)}
    assert measure(pillars, scale)["Pillars"].value == pytest.approx(10 * 3.0)


@pytest.mark.parametrize(
    ("material", "surface", "expected"),
    [
        ("Exterior Emulsion Paint", 1000, 21),  # 1000 x 2 coats x 1.05 / 100
        ("Exterior Wall Tiles (2x1 ft)", 100, 54),  # 100 x 1.08 / 2 sq ft per tile
        ("ACP Panels (8x4 ft)", 100, 4),  # 100 x 1.12 / 32 -> 3.5 -> 4 sheets
        ("Glass Railing (12 mm)", 20, 21),  # 20 x 1.03 -> 20.6 -> 21 rft
    ],
)
def test_required_quantity(material, surface, expected):
    assert required_quantity(surface, material) == expected


def test_quantities_skip_unselected_and_zero_surfaces():
    design = {
        "Main Walls": Selection("Exterior Emulsion Paint", "#ffffff"),
        "Windows": Selection(KEEP_EXISTING, "#ffffff"),
        "Doors": Selection("Enamel Paint (Metal/Wood)", "#000000"),
    }
    lines = quantities({"Main Walls": 500, "Windows": 50, "Doors": 0}, design)
    assert [line.component for line in lines] == ["Main Walls"]
    assert lines[0].quantity == 11 and lines[0].unit == "litre"
