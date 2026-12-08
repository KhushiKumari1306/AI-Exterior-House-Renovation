"""Step 3: choose materials per component, manage design variants and compare."""

from __future__ import annotations

import copy
import io

import streamlit as st

from renovation.config import COMPONENTS, KEEP_EXISTING, MATERIALS, materials_for
from ui import state


def _add_design() -> None:
    name = st.session_state["w:new_design"].strip()
    designs = st.session_state.designs
    if not name or name in designs:
        st.session_state.design_error = "Enter a new, unique design name."
        return
    designs[name] = copy.deepcopy(designs[st.session_state.active_design])
    st.session_state.active_design = name
    st.session_state["w:active_design"] = name
    st.session_state["w:new_design"] = ""


def _delete_design() -> None:
    designs = st.session_state.designs
    if len(designs) > 1:
        removed = st.session_state.active_design
        designs.pop(removed)
        st.session_state.active_design = next(iter(designs))
        st.session_state["w:active_design"] = st.session_state.active_design
        if "w:compare" in st.session_state:
            st.session_state["w:compare"] = [d for d in st.session_state["w:compare"] if d != removed]


def _material_picker(design_name: str, component: str) -> None:
    selection = st.session_state.designs[design_name][component]
    options = [KEEP_EXISTING, *materials_for(component)]
    mat_key = f"w:mat:{design_name}:{component}"
    if mat_key not in st.session_state:
        st.session_state[mat_key] = selection["material"] if selection["material"] in options else KEEP_EXISTING

    col_mat, col_color = st.columns([4, 1], vertical_alignment="bottom")
    material = col_mat.selectbox(component, options, key=mat_key)
    color = MATERIALS[material].color if material in MATERIALS else selection["color"]
    if material in MATERIALS and MATERIALS[material].tintable:
        color_key = f"w:col:{design_name}:{component}:{material}"
        if color_key not in st.session_state:
            st.session_state[color_key] = selection["color"] if selection["material"] == material else color
        color = col_color.color_picker("Colour", key=color_key, label_visibility="collapsed")

    selection.update(material=material, color=color)
    if material in MATERIALS:
        m = MATERIALS[material]
        st.caption(f"{m.best_for} Durability: {m.durability}. {m.maintenance}")


def render() -> None:
    if not state.has_masks():
        st.info("Run structure detection in step 1 first.")
        return

    designs = st.session_state.designs
    st.subheader("Design your exterior")

    col_pick, col_new, col_del = st.columns([2, 2, 1], vertical_alignment="bottom")
    st.session_state.setdefault("w:active_design", st.session_state.active_design)
    col_pick.selectbox("Active design", list(designs), key="w:active_design")
    st.session_state.active_design = st.session_state["w:active_design"]
    col_new.text_input("New design (copies the active one)", key="w:new_design", placeholder="e.g. Stone & glass")
    col_new.button("Add design", on_click=_add_design)
    col_del.button("Delete", on_click=_delete_design, disabled=len(designs) < 2, width="stretch")
    if error := st.session_state.pop("design_error", None):
        st.warning(error)

    active = st.session_state.active_design
    col_controls, col_view = st.columns([1, 2])
    with col_controls:
        st.markdown(f"**Materials for {active}**")
        for component in COMPONENTS:
            if component in st.session_state.masks:
                _material_picker(active, component)

    with col_view:
        with st.spinner("Rendering..."):
            redesigned = state.render(active)
        before, after = st.columns(2)
        before.image(st.session_state.image, caption="Original", width="stretch")
        after.image(redesigned, caption=active, width="stretch")
        buffer = io.BytesIO()
        redesigned.save(buffer, format="PNG")
        st.download_button("Download redesigned image", buffer.getvalue(),
                           file_name=f"{active.replace(' ', '_')}.png", mime="image/png")

    if len(designs) > 1:
        st.divider()
        st.markdown("**Compare designs**")
        chosen = st.multiselect("Designs to compare", list(designs), default=list(designs)[:3],
                                key="w:compare")
        for col, name in zip(st.columns(max(len(chosen), 1)), chosen, strict=False):
            col.image(state.render(name), caption=name, width="stretch")
