"""Step 1: upload a photo, validate it and run structure detection."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from renovation import config
from renovation.quality import PHOTO_GUIDELINES, InvalidImageError, load_image
from ui import state

SAMPLE_IMAGE = Path(__file__).resolve().parent.parent / "assets" / "sample_house.jpg"
SAMPLE_STOREYS = 3  # ground + 2 floors


def _use_sample() -> None:
    state.set_image(load_image(SAMPLE_IMAGE.read_bytes()), SAMPLE_IMAGE.name)
    st.session_state.storeys = SAMPLE_STOREYS


def _detect() -> None:
    detection = state.get_detector().detect(st.session_state.image)
    state.set_masks(detection.masks, from_ai=True)
    st.session_state.facade_coverage = detection.facade_coverage


def render() -> None:
    st.subheader("Upload a photo of your house")
    with st.expander("How to take a good photo"):
        for tip in PHOTO_GUIDELINES:
            st.markdown(f"- {tip}")

    col_upload, col_sample = st.columns([3, 1], vertical_alignment="bottom")
    uploaded = col_upload.file_uploader("House exterior photo", type=["jpg", "jpeg", "png", "webp"])
    col_sample.button("Try the sample house", on_click=_use_sample, width="stretch")

    if uploaded is not None and uploaded.file_id != st.session_state.get("uploaded_file_id"):
        try:
            state.set_image(load_image(uploaded.getvalue()), uploaded.name)
            st.session_state.uploaded_file_id = uploaded.file_id
        except InvalidImageError as exc:
            st.error(str(exc))
            return

    image = st.session_state.image
    if image is None:
        st.info("Upload a photo or try the sample house to begin.")
        return

    quality = st.session_state.quality
    col_img, col_q = st.columns([2, 1])
    col_img.image(image, caption=st.session_state.image_name, width="stretch")
    with col_q:
        st.markdown("**Photo check**")
        st.metric("Resolution", f"{quality.width} x {quality.height}")
        st.metric("Sharpness", f"{quality.sharpness:.0f}", help=f"Minimum {config.MIN_SHARPNESS:g}")
        st.metric("Brightness", f"{quality.brightness:.0f} / 255")
        for message in quality.errors:
            st.error(message)
        for message in quality.warnings:
            st.warning(message)

        if not quality.ok:
            st.info("Please retake the photo following the tips above.")
            return
        st.success("Photo is usable.")
        label = "Re-run detection" if state.has_masks() else "Detect structure"
        if st.button(label, type="primary", width="stretch"):
            with st.spinner("Identifying walls, windows, doors, balconies..."):
                try:
                    _detect()
                except OSError as exc:  # model download / cache failure
                    st.error(f"Could not load the AI models: {exc}")

    if state.has_masks():
        coverage = st.session_state.get("facade_coverage", 1.0)
        if coverage < config.MIN_FACADE_COVERAGE:
            st.warning(
                f"The house fills only {coverage:.0%} of the photo. Move closer or crop so the "
                "house fills most of the frame for better accuracy."
            )
        st.success(f"Detected {len(st.session_state.masks)} components. Review them in step 2.")
