"""Downloadable PDF report for contractor discussions (requirement 5.8)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
)
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from renovation.config import KEEP_EXISTING, MATERIALS
from renovation.costing import CostEstimate
from renovation.estimation import Measurement, QuantityLine, Scale
from renovation.rendering import Design

BRAND = colors.HexColor("#1F3A5F")
PAGE_W = A4[0] - 30 * mm

ASSUMPTIONS = (
    "Areas come from AI segmentation of a single photo, scaled by the stated reference; "
    "accuracy is typically within 10-20% for a straight-on, unobstructed photo.",
    "Purchase quantities include coats and the stated wastage and are rounded up to whole units.",
    "Labour is charged on net measured surface; scaffolding, surface repair, taxes and transport are excluded.",
    "Rates are indicative and editable; confirm with local suppliers before ordering.",
    "The redesigned image is a visual preview, not an architectural or structural drawing.",
    "This estimate is advisory and not legally binding. Verify measurements on site.",
)


@dataclass
class ReportData:
    project_name: str
    design_name: str
    original: Image.Image
    redesigned: Image.Image
    overlay: Image.Image
    design: Design
    scale: Scale
    view_angle_deg: float
    measurements: dict[str, Measurement]
    surfaces: dict[str, float]  # values actually used (after user overrides)
    quantities: list[QuantityLine]
    costs: CostEstimate


def _image(image: Image.Image, max_w: float, max_h: float) -> RLImage:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=88)
    buffer.seek(0)
    ratio = min(max_w / image.width, max_h / image.height)
    return RLImage(buffer, width=image.width * ratio, height=image.height * ratio)


def _table(rows: list[list], widths: list[float], extra: list | None = None) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B0B7C3")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F5F9")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        *(extra or []),
    ]))
    return table


def _inr(value: float) -> str:
    return f"Rs. {value:,.0f}"


def build_report(data: ReportData) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"Renovation estimate - {data.project_name}")
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], textColor=BRAND, fontSize=18)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=BRAND, spaceBefore=10)
    body = styles["BodyText"]
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=10)

    story: list = [
        Paragraph("Exterior Renovation Plan &amp; Cost Estimate", h1),
        Paragraph(f"<b>Project:</b> {data.project_name} &nbsp;&nbsp; <b>Design:</b> {data.design_name} "
                  f"&nbsp;&nbsp; <b>Date:</b> {datetime.now():%d %b %Y}", body),
        Spacer(1, 6),
    ]

    totals = _table(
        [["Material", "Labour", "Grand total"],
         [_inr(data.costs.material_total), _inr(data.costs.labour_total), _inr(data.costs.grand_total)]],
        [PAGE_W / 3] * 3,
        [("FONTSIZE", (0, 1), (-1, 1), 12), ("FONTNAME", (2, 1), (2, 1), "Helvetica-Bold")],
    )
    story += [totals, Spacer(1, 6)]

    half = PAGE_W / 2 - 3 * mm
    story += [
        Paragraph("1. Before and after", h2),
        Table([[_image(data.original, half, 95 * mm), _image(data.redesigned, half, 95 * mm)],
               ["Original", f"Redesigned ({data.design_name})"]],
              colWidths=[PAGE_W / 2] * 2,
              style=[("ALIGN", (0, 0), (-1, -1), "CENTER"), ("FONTSIZE", (0, 1), (-1, 1), 8)]),
    ]

    material_rows = [["Component", "Material", "Colour", "Durability", "Maintenance"]]
    swatches = []
    for i, (component, sel) in enumerate(
        ((c, s) for c, s in data.design.items() if s.material != KEEP_EXISTING and c in data.measurements),
        start=1,
    ):
        m = MATERIALS[sel.material]
        material_rows.append([component, Paragraph(m.name, small), "", m.durability, Paragraph(m.maintenance, small)])
        swatches.append(("BACKGROUND", (2, i), (2, i), colors.HexColor(sel.color)))
    story += [
        Paragraph("2. Selected materials", h2),
        _table(material_rows, [28 * mm, 45 * mm, 15 * mm, 22 * mm, PAGE_W - 110 * mm], swatches),
    ]

    story += [
        KeepTogether([
            Paragraph("3. Detected structure and measurements", h2),
            _image(data.overlay, PAGE_W, 90 * mm),
            Paragraph(f"<b>Scale:</b> {data.scale.detail} ({data.scale.pixels_per_foot:.1f} px/ft). "
                      f"<b>Camera angle correction:</b> {data.view_angle_deg:g} deg.", small),
        ]),
        Spacer(1, 4),
        _table(
            [["Component", "AI estimate", "Used for costing", "Unit"]]
            + [[name, f"{m.value:,.1f}", f"{data.surfaces.get(name, 0):,.1f}", m.basis.value]
               for name, m in data.measurements.items()],
            [50 * mm, 40 * mm, 40 * mm, PAGE_W - 130 * mm],
        ),
    ]

    story += [
        Paragraph("4. Material quantities", h2),
        _table(
            [["Component", "Material", "Surface", "Coats", "Wastage", "Coverage / unit", "Quantity"]]
            + [[q.component, Paragraph(q.material, small), f"{q.surface:,.1f} {q.surface_unit}", q.coats,
                f"{q.wastage_pct:g}%", f"{q.coverage:g} {q.surface_unit}", f"{q.quantity:,} {q.unit}"]
               for q in data.quantities],
            [25 * mm, 42 * mm, 25 * mm, 13 * mm, 17 * mm, 28 * mm, PAGE_W - 150 * mm],
        ),
    ]

    cost_rows = [["Component", "Material", "Qty", "Rate", "Material", "Labour rate", "Labour", "Total"]]
    for c in data.costs.lines:
        cost_rows.append([c.component, Paragraph(c.material, small), f"{c.quantity:,} {c.unit}",
                          f"{c.material_rate:,.0f}", f"{c.material_cost:,.0f}",
                          f"{c.labour_rate:,.0f}/{c.surface_unit}", f"{c.labour_cost:,.0f}", f"{c.total:,.0f}"])
    cost_rows.append(["Total", "", "", "", f"{data.costs.material_total:,.0f}", "",
                      f"{data.costs.labour_total:,.0f}", f"{data.costs.grand_total:,.0f}"])
    story += [
        Paragraph("5. Cost breakdown (INR)", h2),
        _table(cost_rows, [22 * mm, 40 * mm, 20 * mm, 16 * mm, 20 * mm, 22 * mm, 18 * mm, PAGE_W - 158 * mm],
               [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("ALIGN", (2, 1), (-1, -1), "RIGHT")]),
        Spacer(1, 4),
        _table([["Category", "Subtotal (INR)"]]
               + [[k, f"{v:,.0f}"] for k, v in data.costs.by_component().items()],
               [60 * mm, 40 * mm], [("ALIGN", (1, 1), (1, -1), "RIGHT")]),
    ]

    story += [Paragraph("6. Assumptions and limitations", h2)]
    story += [Paragraph(f"&bull; {text}", small) for text in ASSUMPTIONS]

    doc.build(story)
    return buffer.getvalue()
