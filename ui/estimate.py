"""Step 4: scale calibration, measurements, quantities and costs."""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd
import streamlit as st

from renovation.config import MATERIALS
from renovation.costing import CostEstimate, estimate_costs
from renovation.estimation import Measurement, QuantityLine, Scale, ScaleMethod, measure, quantities
from ui import state


@dataclass
class EstimateResult:
    scale: Scale
    measurements: dict[str, Measurement]
    surfaces: dict[str, float]
    quantities: list[QuantityLine]
    costs: CostEstimate


def _scale_controls() -> Scale:
    st.markdown("**1. Scale**")
    c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
    c1.radio("How should we size the house?", [m.value for m in ScaleMethod], key="scale_method")
    c2.number_input("Storeys", min_value=1, max_value=4, step=1, key="storeys",
                    help="Used by the storey method and as fallback when no door/window is found.")
    c3.number_input("Facade width (ft)", min_value=5.0, max_value=200.0, step=1.0, key="facade_width",
                    help="E.g. 30 for a 30x40 plot.")
    c4.slider("Camera angle (deg)", 0, 60, step=5, key="view_angle",
              help="0 if the photo faces the house straight on.")
    scale = state.current_scale()
    st.caption(f"Scale: {scale.detail} -> {scale.pixels_per_foot:.1f} pixels per foot.")
    return scale


def _measurement_editor(measurements: dict[str, Measurement]) -> dict[str, float]:
    st.markdown("**2. Measurements** (enter your own value to override the estimate)")
    base = st.session_state.base_overrides
    df = pd.DataFrame([
        {"Component": n, "Estimated": m.value, "Unit": m.basis.value,
         "Your measurement": float(base.get(n, math.nan))}
        for n, m in measurements.items()
    ])
    edited = st.data_editor(
        df, key="w:overrides", hide_index=True, width="stretch",
        disabled=["Component", "Estimated", "Unit"],
        column_config={"Your measurement": st.column_config.NumberColumn(min_value=0.0, format="%.1f")},
    )
    overrides = {
        row["Component"]: float(row["Your measurement"])
        for row in edited.to_dict("records")
        if pd.notna(row["Your measurement"])
    }
    st.session_state.overrides = overrides
    return {n: overrides.get(n, m.value) for n, m in measurements.items()}


def _rates_editor() -> None:
    with st.expander("Edit material and labour rates (INR)"):
        df = pd.DataFrame([
            {"Material": n, "Unit": m.unit, "Material rate": v[0],
             "Labour rate": v[1], "Labour per": m.basis.value}
            for n, v in st.session_state.base_rates.items() if (m := MATERIALS.get(n))
        ])
        edited = st.data_editor(
            df, key="w:rates", hide_index=True, width="stretch",
            disabled=["Material", "Unit", "Labour per"],
            column_config={
                "Material rate": st.column_config.NumberColumn(min_value=0.0, format="%.0f"),
                "Labour rate": st.column_config.NumberColumn(min_value=0.0, format="%.0f"),
            },
        )
        st.session_state.rates = {
            r["Material"]: [float(r["Material rate"] or 0), float(r["Labour rate"] or 0)]
            for r in edited.to_dict("records")
        }


def _cost_table(costs: CostEstimate) -> pd.DataFrame:
    return pd.DataFrame([
        {"Component": c.component, "Material": c.material, "Quantity": f"{c.quantity:,} {c.unit}",
         "Material rate": c.material_rate, "Material cost": c.material_cost,
         "Labour": f"{c.surface:,.1f} {c.surface_unit} x {c.labour_rate:,.0f}",
         "Labour cost": c.labour_cost, "Total": c.total}
        for c in costs.lines
    ])


def render() -> EstimateResult | None:
    if not state.has_masks():
        st.info("Run structure detection in step 1 first.")
        return None

    active = st.session_state.active_design
    st.subheader(f"Estimate for {active}")
    scale = _scale_controls()
    measurements = measure(st.session_state.masks, scale, float(st.session_state.view_angle))
    surfaces = _measurement_editor(measurements)
    _rates_editor()
    rates = state.current_rates()

    lines = quantities(surfaces, state.design(active))
    costs = estimate_costs(lines, rates)

    st.markdown("**3. Material quantities**")
    if not lines:
        st.info("No materials selected. Choose materials in step 3.")
        return EstimateResult(scale, measurements, surfaces, lines, costs)
    st.dataframe(pd.DataFrame([
        {"Component": q.component, "Material": q.material, "Surface": f"{q.surface:,.1f} {q.surface_unit}",
         "Coats": q.coats, "Wastage": f"{q.wastage_pct:g}%", "Coverage / unit": f"{q.coverage:g} {q.surface_unit}",
         "Quantity": f"{q.quantity:,} {q.unit}"}
        for q in lines
    ]), hide_index=True, width="stretch")

    st.markdown("**4. Cost breakdown**")
    m1, m2, m3 = st.columns(3)
    m1.metric("Material", f"₹{costs.material_total:,.0f}")
    m2.metric("Labour", f"₹{costs.labour_total:,.0f}")
    m3.metric("Grand total", f"₹{costs.grand_total:,.0f}")
    money = st.column_config.NumberColumn(format="₹%.0f")
    st.dataframe(_cost_table(costs), hide_index=True, width="stretch",
                 column_config={k: money for k in ("Material rate", "Material cost", "Labour cost", "Total")})

    col_cat, col_cmp = st.columns(2)
    with col_cat:
        st.markdown("**Cost per category**")
        st.bar_chart(pd.Series(costs.by_component(), name="INR"), horizontal=True)
    if len(st.session_state.designs) > 1:
        with col_cmp:
            st.markdown("**Design comparison**")
            rows = []
            for name in st.session_state.designs:
                est = estimate_costs(quantities(surfaces, state.design(name)), rates)
                rows.append({"Design": name, "Material": est.material_total,
                             "Labour": est.labour_total, "Grand total": est.grand_total})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                         column_config={k: money for k in ("Material", "Labour", "Grand total")})

    return EstimateResult(scale, measurements, surfaces, lines, costs)
