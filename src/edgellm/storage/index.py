import sqlite3
from contextlib import closing
from pathlib import Path

from edgellm.core.schema import RunManifest


class RunIndex:
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL, profile TEXT NOT NULL,
                    repeat INTEGER NOT NULL, status TEXT NOT NULL, manifest TEXT NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS runs_by_slot ON runs(candidate_id, profile, repeat)")

    def put(self, manifest: RunManifest) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                """INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(run_id) DO UPDATE SET candidate_id=excluded.candidate_id,
                   profile=excluded.profile, repeat=excluded.repeat, status=excluded.status,
                   manifest=excluded.manifest WHERE runs.manifest != excluded.manifest""",
                (manifest.run_id, manifest.spec.candidate_id, manifest.spec.profile,
                 manifest.spec.repeat, manifest.status, manifest.model_dump_json()),
            )

    def manifests(self, candidate_id: str | None = None) -> tuple[RunManifest, ...]:
        with closing(sqlite3.connect(self.path)) as db:
            if candidate_id is None:
                rows = db.execute("SELECT manifest FROM runs")
            else:
                rows = db.execute("SELECT manifest FROM runs WHERE candidate_id = ?", (candidate_id,))
            manifests = (RunManifest.model_validate_json(row[0]) for row in rows)
            return tuple(sorted(manifests, key=lambda item: (item.started_at, item.run_id)))
