"""Sidebar: save, load and delete projects."""

from __future__ import annotations

import streamlit as st

from ui import state


def _save() -> None:
    project = state.to_project()
    state.get_store().save(project)
    st.session_state.project_id = project.id
    st.toast(f"Saved '{project.name}'.")


def _load() -> None:
    project_id = st.session_state.get("sb:project")
    if project_id:
        state.load_project(state.get_store().load(project_id))
        st.toast("Project loaded.")


def _delete() -> None:
    project_id = st.session_state.get("sb:project")
    if project_id:
        state.get_store().delete(project_id)
        if project_id == st.session_state.project_id:
            st.session_state.project_id = None


def render() -> None:
    st.header("Project")
    st.text_input("Project name", key="project_name")
    st.button("Save project", type="primary", on_click=_save, disabled=not state.has_masks(),
              width="stretch", help="Saves photo, regions, designs, measurements and rates.")
    st.button("New project", on_click=state.reset_project, width="stretch")

    projects = state.get_store().list()
    if projects:
        st.divider()
        labels = {p.id: f"{p.name} ({p.updated_at[:16].replace('T', ' ')})" for p in projects}
        st.selectbox("Saved projects", list(labels), format_func=labels.get, key="sb:project")
        c1, c2 = st.columns(2)
        c1.button("Open", on_click=_load, width="stretch")
        c2.button("Delete", on_click=_delete, width="stretch")
