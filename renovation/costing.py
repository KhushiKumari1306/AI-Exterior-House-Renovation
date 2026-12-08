"""Cost estimation (requirement 5.7).

material cost = purchase quantity x material rate   (wastage included in quantity)
labour cost   = measured surface x labour rate      (labour is paid on net surface)
"""

from __future__ import annotations

from dataclasses import dataclass

from renovation.config import MATERIALS
from renovation.estimation import QuantityLine


@dataclass(frozen=True)
class Rate:
    material: float  # INR per purchase unit
    labour: float  # INR per sq ft / rft


@dataclass(frozen=True)
class CostLine:
    component: str
    material: str
    quantity: int
    unit: str
    surface: float
    surface_unit: str
    material_rate: float
    material_cost: float
    labour_rate: float
    labour_cost: float

    @property
    def total(self) -> float:
        return self.material_cost + self.labour_cost


@dataclass(frozen=True)
class CostEstimate:
    lines: list[CostLine]

    @property
    def material_total(self) -> float:
        return round(sum(line.material_cost for line in self.lines), 2)

    @property
    def labour_total(self) -> float:
        return round(sum(line.labour_cost for line in self.lines), 2)

    @property
    def grand_total(self) -> float:
        return round(self.material_total + self.labour_total, 2)

    def by_component(self) -> dict[str, float]:
        totals: dict[str, float] = {}
        for line in self.lines:
            totals[line.component] = round(totals.get(line.component, 0.0) + line.total, 2)
        return totals


def default_rates() -> dict[str, Rate]:
    return {name: Rate(m.material_rate, m.labour_rate) for name, m in MATERIALS.items()}


def estimate_costs(lines: list[QuantityLine], rates: dict[str, Rate]) -> CostEstimate:
    defaults = default_rates()
    cost_lines = []
    for q in lines:
        rate = rates.get(q.material, defaults[q.material])
        cost_lines.append(CostLine(
            component=q.component,
            material=q.material,
            quantity=q.quantity,
            unit=q.unit,
            surface=q.surface,
            surface_unit=q.surface_unit,
            material_rate=rate.material,
            material_cost=round(q.quantity * rate.material, 2),
            labour_rate=rate.labour,
            labour_cost=round(q.surface * rate.labour, 2),
        ))
    return CostEstimate(cost_lines)
