"""SQLite store: which papers were already seen or featured, and episode history.

Prevents the same paper from being featured twice (RSS "replace" entries and
the weekend API lookback both re-surface older papers).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .config import DATA_DIR
from .models import Paper

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS featured (
    paper_id TEXT NOT NULL,
    episode TEXT NOT NULL,
    PRIMARY KEY (paper_id, episode)
);
CREATE TABLE IF NOT EXISTS embeddings (
    model TEXT NOT NULL,
    paper_id TEXT NOT NULL,
    vec BLOB NOT NULL,
    PRIMARY KEY (model, paper_id)
);
CREATE TABLE IF NOT EXISTS episodes (
    episode TEXT PRIMARY KEY,
    created TEXT NOT NULL,
    title TEXT,
    mp3_path TEXT,
    duration_s REAL
);
"""


class Store:
    def __init__(self, path: Path | None = None):
        path = path or DATA_DIR / "ausculta.sqlite"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def add_papers(self, papers: list[Paper]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.conn.executemany(
            "INSERT OR IGNORE INTO papers (id, title, first_seen, data) VALUES (?, ?, ?, ?)",
            [(p.id, p.title, now, p.model_dump_json()) for p in papers],
        )
        self.conn.commit()

    def featured_ids(self, except_episode: str = "") -> set[str]:
        """Papers of earlier episodes (not of `except_episode`, the one being remade)."""
        return {r[0] for r in self.conn.execute(
            "SELECT paper_id FROM featured WHERE episode != ?", (except_episode,))}

    def mark_featured(self, paper_ids: list[str], episode: str) -> None:
        self.conn.executemany(
            "INSERT OR IGNORE INTO featured (paper_id, episode) VALUES (?, ?)",
            [(pid, episode) for pid in paper_ids],
        )
        self.conn.commit()

    def record_episode(self, episode: str, title: str, mp3_path: str, duration_s: float) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO episodes (episode, created, title, mp3_path, duration_s)"
            " VALUES (?, ?, ?, ?, ?)",
            (episode, datetime.now(timezone.utc).isoformat(), title, mp3_path, duration_s),
        )
        self.conn.commit()

    def get_embeddings(self, model: str, ids: list[str]) -> dict[str, np.ndarray]:
        out = {}
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            q = f"SELECT paper_id, vec FROM embeddings WHERE model = ? AND paper_id IN ({','.join('?' * len(chunk))})"
            for pid, blob in self.conn.execute(q, [model, *chunk]):
                out[pid] = np.frombuffer(blob, dtype=np.float32)
        return out

    def put_embeddings(self, model: str, vecs: dict[str, np.ndarray]) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO embeddings (model, paper_id, vec) VALUES (?, ?, ?)",
            [(model, pid, np.asarray(v, dtype=np.float32).tobytes()) for pid, v in vecs.items()],
        )
        self.conn.commit()

    def get_paper(self, paper_id: str) -> Paper | None:
        row = self.conn.execute("SELECT data FROM papers WHERE id = ?", (paper_id,)).fetchone()
        return Paper(**json.loads(row[0])) if row else None
