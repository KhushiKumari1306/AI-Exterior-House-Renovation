"""Streamlit entry point: `streamlit run app.py`."""

import logging

import streamlit as st

from ui import design, estimate, projects, report, review, state, upload

logging.basicConfig(level=logging.INFO)

st.set_page_config(page_title="Exterior Renovation Planner", page_icon="🏠", layout="wide")
state.init()

st.title("🏠 Exterior Renovation Planner")
st.caption("See your house redesigned, then get material quantities and a transparent cost estimate "
           "before construction begins.")

tabs = st.tabs(["1. Photo", "2. Structure", "3. Design", "4. Estimate", "5. Report"])
with tabs[0]:
    upload.render()
with tabs[1]:
    review.render()
with tabs[2]:
    design.render()
with tabs[3]:
    result = estimate.render()
with tabs[4]:
    report.render(result)

# Rendered last so steps above can reset state before sidebar widgets are created.
with st.sidebar:
    projects.render()
    st.divider()
    st.caption("Estimates are advisory. Verify measurements on site and confirm rates locally.")
