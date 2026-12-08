"""End-to-end UI flow with Streamlit's AppTest (AI detector replaced by a fake for speed)."""

import os
from pathlib import Path

import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

import ui.state
from renovation.detection import Detection
from renovation.storage import ProjectStore

APP = str(Path(__file__).resolve().parent.parent / "app.py")


class FakeDetector:
    def detect(self, image):
        h, w = image.height, image.width
        walls = np.zeros((h, w), bool)
        walls[h // 10:, w // 10: -w // 10] = True
        door = np.zeros_like(walls)
        door[int(h * 0.7):, int(w * 0.45):int(w * 0.55)] = True
        parapet = np.zeros_like(walls)
        parapet[h // 10: h // 10 + h // 20, w // 10: -w // 10] = True
        return Detection({"Main Walls": walls & ~door & ~parapet, "Parapet": parapet, "Doors": door}, 0.8)


@pytest.fixture
def app(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path / "projects.db")
    monkeypatch.setattr(ui.state, "get_detector", lambda: FakeDetector())
    monkeypatch.setattr(ui.state, "get_store", lambda: store)
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    return at


def _button(at: AppTest, label: str):
    return next(b for b in at.button if b.label == label)


def test_full_workflow_produces_estimate_and_report(app):
    _button(app, "Try the sample house").click().run()
    assert app.session_state.quality.ok
    _button(app, "Detect structure").click().run()
    assert not app.exception
    assert set(app.session_state.masks) == {"Main Walls", "Parapet", "Doors"}

    metrics = {m.label: m.value for m in app.metric}
    assert metrics["Grand total"].startswith("₹")

    _button(app, "Generate PDF report").click().run()
    assert not app.exception
    assert app.session_state.report_pdf.startswith(b"%PDF")


def test_region_edit_design_variants_and_rate_change(app):
    _button(app, "Try the sample house").click().run()
    _button(app, "Detect structure").click().run()

    app.selectbox(key="w:edit_component").select("Pillars").run()
    _button(app, "Apply").click().run()
    assert "Pillars" in app.session_state.masks

    app.text_input(key="w:new_design").input("Stone").run()
    _button(app, "Add design").click().run()
    assert set(app.session_state.designs) == {"Design A", "Stone"}
    app.selectbox(key="w:mat:Stone:Main Walls").select("Natural Stone Cladding").run()
    assert app.session_state.designs["Stone"]["Main Walls"]["material"] == "Natural Stone Cladding"
    assert app.session_state.designs["Design A"]["Main Walls"]["material"] == "Exterior Emulsion Paint"
    assert not app.exception


def test_save_and_reopen_project(app):
    _button(app, "Try the sample house").click().run()
    _button(app, "Detect structure").click().run()
    app.sidebar.text_input(key="project_name").input("Sample villa").run()
    app.number_input(key="storeys").set_value(2).run()
    _button(app, "Save project").click().run()
    assert app.session_state.project_id

    _button(app, "New project").click().run()
    assert app.session_state.masks is None

    _button(app, "Open").click().run()
    assert not app.exception
    assert app.session_state.project_name == "Sample villa"
    assert app.session_state.storeys == 2
    assert "Main Walls" in app.session_state.masks


@pytest.mark.skipif(not os.getenv("RUN_MODEL_TESTS"), reason="set RUN_MODEL_TESTS=1 to run real AI models")
def test_real_detector_on_sample_house():
    from renovation.detection import StructureDetector
    from renovation.quality import load_image

    image = load_image((Path(APP).parent / "assets" / "sample_house.jpg").read_bytes())
    detection = StructureDetector().detect(image)
    assert {"Main Walls", "Windows", "Gate", "Parapet", "Roof Edge"} <= set(detection.masks)
    assert detection.facade_coverage > 0.5
