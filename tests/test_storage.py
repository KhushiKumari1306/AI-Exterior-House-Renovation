import pytest

from renovation.storage import Project, ProjectStore


def test_save_list_load_delete_roundtrip(tmp_path, house_image, masks):
    store = ProjectStore(tmp_path / "projects.db")
    project = Project("Villa", house_image, masks, {"designs": {"A": {}}, "storeys": 2})
    project_id = store.save(project)

    assert [p.name for p in store.list()] == ["Villa"]
    loaded = store.load(project_id)
    assert loaded.name == "Villa" and loaded.state == project.state
    assert loaded.image.size == house_image.size
    assert set(loaded.masks) == set(masks)
    assert all((loaded.masks[n] == masks[n]).all() for n in masks)

    store.delete(project_id)
    assert store.list() == []
    with pytest.raises(KeyError):
        store.load(project_id)


def test_save_updates_existing_project(tmp_path, house_image, masks):
    store = ProjectStore(tmp_path / "projects.db")
    project = Project("Villa", house_image, masks, {})
    first_id = store.save(project)
    project.name = "Villa v2"
    assert store.save(project) == first_id
    assert [p.name for p in store.list()] == ["Villa v2"]
