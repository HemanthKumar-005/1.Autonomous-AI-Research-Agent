"""SQLite persistence. Each run is one JSON document: simple, and enough at this size."""
import sqlite3
from contextlib import closing

from .models import Run


class Store:
    def __init__(self, path: str):
        self.path = path
        with closing(self._connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created_at TEXT, data TEXT)")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def save(self, run: Run) -> None:
        with closing(self._connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO runs VALUES (?, ?, ?)",
                       (run.id, run.created_at.isoformat(), run.model_dump_json()))

    def get(self, run_id: str) -> Run | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT data FROM runs WHERE id = ?", (run_id,)).fetchone()
        return Run.model_validate_json(row[0]) if row else None

    def claim_for_execution(self, run_id: str) -> Run | None:
        """Move planned -> running atomically, so a run cannot be started twice."""
        with closing(self._connect()) as db:
            db.isolation_level = None
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT data FROM runs WHERE id = ?", (run_id,)).fetchone()
            run = Run.model_validate_json(row[0]) if row else None
            if run and run.status == "planned":
                run.status = "running"
                db.execute("UPDATE runs SET data = ? WHERE id = ?", (run.model_dump_json(), run_id))
            else:
                run = None
            db.execute("COMMIT")
        return run

    def recent(self, limit: int = 20) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT data FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        runs = [Run.model_validate_json(r[0]) for r in rows]
        return [{"id": r.id, "question": r.request.question, "status": r.status} for r in runs]
