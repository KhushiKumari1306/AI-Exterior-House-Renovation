import pytest

from renovation.costing import Rate, default_rates, estimate_costs
from renovation.estimation import QuantityLine


def _line(component: str, material: str, surface: float, quantity: int, unit: str) -> QuantityLine:
    return QuantityLine(component, material, surface, "sq ft", 1, 0, 1, quantity, unit)


LINES = [
    _line("Main Walls", "Exterior Emulsion Paint", 500, 11, "litre"),
    _line("Parapet", "Exterior Emulsion Paint", 50, 2, "litre"),
]


def test_material_on_quantity_labour_on_surface():
    estimate = estimate_costs(LINES, {"Exterior Emulsion Paint": Rate(400, 15)})
    walls = estimate.lines[0]
    assert walls.material_cost == 11 * 400
    assert walls.labour_cost == 500 * 15
    assert walls.total == 4400 + 7500


def test_totals_and_categories():
    estimate = estimate_costs(LINES, {"Exterior Emulsion Paint": Rate(400, 15)})
    assert estimate.material_total == 13 * 400
    assert estimate.labour_total == 550 * 15
    assert estimate.grand_total == estimate.material_total + estimate.labour_total
    assert estimate.by_component() == {"Main Walls": 11900, "Parapet": 1550}


def test_missing_rates_fall_back_to_catalogue_defaults():
    default = default_rates()["Exterior Emulsion Paint"]
    estimate = estimate_costs(LINES[:1], {})
    assert estimate.lines[0].material_rate == default.material
    assert estimate.grand_total == pytest.approx(11 * default.material + 500 * default.labour)
