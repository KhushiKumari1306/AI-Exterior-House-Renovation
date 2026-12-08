"""Step 2: review detected regions and correct them."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from renovation.config import COMPONENTS
from renovation.regions import Box, EditMode, apply_box, coverage, render_overlay
from ui import state


def _pending_box() -> Box:
    x0, x1 = st.session_state["w:edit_x"]
    y0, y1 = st.session_state["w:edit_y"]
    return Box(x0 / 100, y0 / 100, x1 / 100, y1 / 100)


def _apply_edit() -> None:
    image = st.session_state.image
    masks = apply_box(
        st.session_state.masks,
        st.session_state["w:edit_component"],
        _pending_box(),
        EditMode(st.session_state["w:edit_mode"]),
        (image.height, image.width),
    )
    state.set_masks(masks)


def _reset_to_ai() -> None:
    state.set_masks({n: m.copy() for n, m in st.session_state.auto_masks.items()})


def render() -> None:
    if not state.has_masks():
        st.info("Run structure detection in step 1 first.")
        return

    st.subheader("Review detected structure")
    st.caption("Coloured regions are what the AI found. Use the editor to add missed areas or erase mistakes.")

    masks = st.session_state.masks
    col_img, col_tools = st.columns([2, 1])

    with col_tools:
        st.markdown("**Correct a region**")
        st.selectbox("Component", list(COMPONENTS), key="w:edit_component")
        st.radio("Action", [m.value for m in EditMode], key="w:edit_mode", horizontal=True)
        st.slider("Horizontal extent (% of width)", 0, 100, (40, 60), key="w:edit_x")
        st.slider("Vertical extent (% of height)", 0, 100, (40, 60), key="w:edit_y")
        st.caption("The white box on the image previews the area.")
        c1, c2 = st.columns(2)
        c1.button("Apply", type="primary", on_click=_apply_edit, width="stretch")
        c2.button("Reset to AI result", on_click=_reset_to_ai, width="stretch")

    with col_img:
        st.image(render_overlay(st.session_state.image, masks, highlight=_pending_box()), width="stretch")

    shares = coverage(masks)
    legend = pd.DataFrame([
        {"Colour": "#{:02x}{:02x}{:02x}".format(*COMPONENTS[n].color), "Component": n,
         "Image share": f"{shares[n]:.1%}", "Measured as": COMPONENTS[n].basis.value,
         "Note": COMPONENTS[n].note}
        for n in COMPONENTS if n in masks
    ])
    st.dataframe(
        legend.style.apply(lambda col: [f"background-color: {c}; color: {c}" for c in col], subset=["Colour"]),
        hide_index=True,
        width="stretch",
    )
