"""Step 5: generate the downloadable PDF report."""

from __future__ import annotations

import re

import streamlit as st

from renovation.regions import render_overlay
from renovation.report import ReportData, build_report
from ui import state
from ui.estimate import EstimateResult


def render(estimate: EstimateResult | None) -> None:
    if estimate is None or not estimate.quantities:
        st.info("Complete steps 1-4 (detect, choose materials, estimate) to generate a report.")
        return

    active = st.session_state.active_design
    st.subheader("Renovation report")
    st.write(
        f"A PDF for **{active}** with the original and redesigned images, detected structure, "
        "materials, measurements, quantities, cost breakdown and assumptions."
    )

    if st.button("Generate PDF report", type="primary"):
        with st.spinner("Building report..."):
            data = ReportData(
                project_name=st.session_state.project_name.strip() or "Untitled",
                design_name=active,
                original=st.session_state.image,
                redesigned=state.render(active),
                overlay=render_overlay(st.session_state.image, st.session_state.masks),
                design=state.design(active),
                scale=estimate.scale,
                view_angle_deg=float(st.session_state.view_angle),
                measurements=estimate.measurements,
                surfaces=estimate.surfaces,
                quantities=estimate.quantities,
                costs=estimate.costs,
            )
            st.session_state.report_pdf = build_report(data)

    if st.session_state.report_pdf:
        slug = re.sub(r"[^A-Za-z0-9]+", "_", f"{st.session_state.project_name}_{active}").strip("_")
        st.download_button("Download PDF", st.session_state.report_pdf, file_name=f"{slug}.pdf",
                           mime="application/pdf")
        st.caption("Regenerate after changing materials, measurements or rates.")
