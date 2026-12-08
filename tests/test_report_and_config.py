from renovation.config import COMPONENTS, DEFAULT_DESIGN, KEEP_EXISTING, MATERIALS, materials_for
from renovation.costing import default_rates, estimate_costs
from renovation.estimation import Scale, measure, quantities
from renovation.regions import render_overlay
from renovation.rendering import Selection, render_design
from renovation.report import ReportData, build_report


def test_catalogue_is_consistent():
    for name, component in COMPONENTS.items():
        options = materials_for(name)
        assert len(options) >= 2, name
        assert all(MATERIALS[m].basis is component.basis for m in options), name
    for component, material in DEFAULT_DESIGN.items():
        assert material == KEEP_EXISTING or component in MATERIALS[material].components


def test_report_is_a_pdf(house_image, masks):
    design = {"Main Walls": Selection("Exterior Emulsion Paint", "#E8DCC4"),
              "Railings": Selection("Glass Railing (12 mm)", "#BFE3EE")}
    scale = Scale(10.0, "test", "unit test scale")
    measurements = measure(masks, scale)
    surfaces = {n: m.value for n, m in measurements.items()}
    lines = quantities(surfaces, design)
    pdf = build_report(ReportData(
        project_name="Test & Co", design_name="A", original=house_image,
        redesigned=render_design(house_image, masks, design, 10), overlay=render_overlay(house_image, masks),
        design=design, scale=scale, view_angle_deg=0, measurements=measurements, surfaces=surfaces,
        quantities=lines, costs=estimate_costs(lines, default_rates()),
    ))
    assert pdf.startswith(b"%PDF") and len(pdf) > 5_000
