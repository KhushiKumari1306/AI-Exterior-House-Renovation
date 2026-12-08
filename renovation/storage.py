"""Project persistence (NFR: save and re-edit projects, multiple users).

SQLite in WAL mode supports concurrent readers and serialised writers, which is
sufficient for a single-server deployment. Each Streamlit session holds its own
state; nothing is written to shared files except this database.
"""

from __future__ import annotations

import io
import json
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from renovation.regions import Masks

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    image       BLOB NOT NULL,
    masks       BLOB NOT NULL,
    state       TEXT NOT NULL
)
"""


@dataclass
class Project:
    name: str
    image: Image.Image
    masks: Masks
    state: dict[str, Any]  # JSON-serialisable UI state (designs, scale, rates, overrides)
    id: str | None = None
    updated_at: str | None = None


@dataclass(frozen=True)
class ProjectSummary:
    id: str
    name: str
    updated_at: str


def _encode_image(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=92)
    return buffer.getvalue()


def _encode_masks(masks: Masks) -> bytes:
    buffer = io.BytesIO()
    np.savez_compressed(buffer, **{name: mask.astype(bool) for name, mask in masks.items()})
    return buffer.getvalue()


def _decode_masks(blob: bytes) -> Masks:
    with np.load(io.BytesIO(blob)) as data:
        return {name: data[name].astype(bool) for name in data.files}


class ProjectStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def save(self, project: Project) -> str:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        project_id = project.id or uuid.uuid4().hex
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO projects (id, name, created_at, updated_at, image, masks, state)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name, updated_at = excluded.updated_at,
                    image = excluded.image, masks = excluded.masks, state = excluded.state
                """,
                (project_id, project.name, now, now, _encode_image(project.image),
                 _encode_masks(project.masks), json.dumps(project.state)),
            )
        project.id, project.updated_at = project_id, now
        return project_id

    def list(self) -> list[ProjectSummary]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT id, name, updated_at FROM projects ORDER BY updated_at DESC").fetchall()
        return [ProjectSummary(*row) for row in rows]

    def load(self, project_id: str) -> Project:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT name, image, masks, state, updated_at FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        if row is None:
            raise KeyError(project_id)
        name, image, masks, state, updated_at = row
        return Project(
            name=name,
            image=Image.open(io.BytesIO(image)).convert("RGB"),
            masks=_decode_masks(masks),
            state=json.loads(state),
            id=project_id,
            updated_at=updated_at,
        )

    def delete(self, project_id: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
