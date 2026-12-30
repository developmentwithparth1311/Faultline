"""SQLite persistence for experiments and results."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from controller.models import (
    ExperimentPlan,
    ExperimentReport,
    ExperimentResult,
    FixVerificationResult,
    TimelineEvent,
)

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "faultline.db"


class ExperimentStore:
    """Stores and retrieves experiment runs in SQLite."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self._db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS experiments (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    observed_impact_json TEXT NOT NULL,
                    prediction_score REAL NOT NULL,
                    recovered INTEGER NOT NULL,
                    report_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS verifications (
                    experiment_id TEXT PRIMARY KEY,
                    verification_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS experiment_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    experiment_id TEXT NOT NULL,
                    offset_ms INTEGER NOT NULL,
                    service TEXT NOT NULL,
                    state TEXT NOT NULL,
                    latency_ms INTEGER NOT NULL,
                    ts TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_experiment(self, result: ExperimentResult) -> ExperimentResult:
        created_at = result.created_at or datetime.now(timezone.utc).isoformat()
        stored = result.model_copy(update={"created_at": created_at})
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO experiments (
                    id, created_at, plan_json, observed_impact_json,
                    prediction_score, recovered, report_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    stored.id,
                    stored.created_at,
                    stored.plan.model_dump_json(),
                    json.dumps(stored.observed_impact),
                    stored.prediction_score,
                    1 if stored.recovered else 0,
                    stored.report.model_dump_json(),
                ),
            )
            conn.execute(
                "DELETE FROM experiment_events WHERE experiment_id = ?",
                (stored.id,),
            )
            if stored.timeline:
                conn.executemany(
                    """
                    INSERT INTO experiment_events (
                        experiment_id, offset_ms, service, state, latency_ms, ts
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            stored.id,
                            ev.offset_ms,
                            ev.service,
                            ev.state,
                            ev.latency_ms,
                            ev.ts,
                        )
                        for ev in stored.timeline
                    ],
                )
            conn.commit()
        return stored

    def _load_timeline(
        self, conn: sqlite3.Connection, experiment_id: str
    ) -> list[TimelineEvent]:
        rows = conn.execute(
            """
            SELECT offset_ms, service, state, latency_ms, ts
            FROM experiment_events
            WHERE experiment_id = ?
            ORDER BY offset_ms ASC, id ASC
            """,
            (experiment_id,),
        ).fetchall()
        return [
            TimelineEvent(
                offset_ms=int(r["offset_ms"]),
                service=r["service"],
                state=r["state"],
                latency_ms=int(r["latency_ms"]),
                ts=r["ts"],
            )
            for r in rows
        ]

    def _row_to_result(
        self, row: sqlite3.Row, timeline: list[TimelineEvent] | None = None
    ) -> ExperimentResult:
        return ExperimentResult(
            id=row["id"],
            created_at=row["created_at"],
            plan=ExperimentPlan.model_validate_json(row["plan_json"]),
            observed_impact=json.loads(row["observed_impact_json"]),
            prediction_score=float(row["prediction_score"]),
            recovered=bool(row["recovered"]),
            report=ExperimentReport.model_validate_json(row["report_json"]),
            timeline=timeline or [],
        )

    def get_experiment(self, experiment_id: str) -> ExperimentResult | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM experiments WHERE id = ?",
                (experiment_id,),
            ).fetchone()
            if row is None:
                return None
            timeline = self._load_timeline(conn, experiment_id)
        return self._row_to_result(row, timeline=timeline)

    def list_experiments(self, limit: int = 50) -> list[ExperimentResult]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM experiments ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                self._row_to_result(row, timeline=self._load_timeline(conn, row["id"]))
                for row in rows
            ]

    def save_verification(
        self, experiment_id: str, verification: FixVerificationResult
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO verifications (
                    experiment_id, verification_json, created_at
                ) VALUES (?, ?, ?)
                """,
                (experiment_id, verification.model_dump_json(), now),
            )
            conn.commit()

    def get_verification(self, experiment_id: str) -> FixVerificationResult | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT verification_json FROM verifications WHERE experiment_id = ?",
                (experiment_id,),
            ).fetchone()
        if row is None:
            return None
        return FixVerificationResult.model_validate_json(row["verification_json"])
