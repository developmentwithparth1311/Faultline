"""Tests for cascade timeline persistence and GET /api/experiments/{id} timeline."""

from pathlib import Path

from fastapi.testclient import TestClient

from controller import main as controller_main
from controller.models import (
    ExperimentPlan,
    ExperimentReport,
    ExperimentResult,
    ServiceStatus,
    TimelineEvent,
)
from controller.monitor import ServiceMonitor
from controller.store import ExperimentStore


def test_store_persists_and_returns_timeline_in_order(
    tmp_path: Path, monkeypatch
) -> None:
    test_store = ExperimentStore(db_path=tmp_path / "replay.db")
    monkeypatch.setattr(controller_main, "store", test_store)

    timeline = [
        TimelineEvent(
            offset_ms=0,
            service="orders",
            state="healthy",
            latency_ms=12,
            ts="2026-12-30T18:00:00Z",
        ),
        TimelineEvent(
            offset_ms=1500,
            service="orders",
            state="degraded",
            latency_ms=2001,
            ts="2026-12-30T18:00:01Z",
        ),
        TimelineEvent(
            offset_ms=2100,
            service="gateway",
            state="degraded",
            latency_ms=2004,
            ts="2026-12-30T18:00:02Z",
        ),
    ]
    exp = ExperimentResult(
        id="exp-replay-1",
        plan=ExperimentPlan(
            type="latency",
            target="payments",
            duration_s=15,
            hypothesis="Cascade test",
            predicted_impact=["orders", "gateway"],
        ),
        observed_impact=["gateway", "orders"],
        prediction_score=1.0,
        recovered=True,
        report=ExperimentReport(),
        timeline=timeline,
    )
    test_store.save_experiment(exp)

    client = TestClient(controller_main.app)
    resp = client.get("/api/experiments/exp-replay-1")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["timeline"]) == 3
    assert [e["offset_ms"] for e in data["timeline"]] == [0, 1500, 2100]
    assert data["timeline"][1]["service"] == "orders"
    assert data["timeline"][1]["state"] == "degraded"
    assert data["timeline"][2]["service"] == "gateway"


def test_monitor_captures_baseline_snapshot_on_start_recording() -> None:
    mon = ServiceMonitor(services={"orders": 8101, "gateway": 8100})
    mon._states["orders"] = ServiceStatus(
        service="orders", state="healthy", latency_ms=10, ts="2026-12-30T18:00:00Z"
    )
    mon._states["gateway"] = ServiceStatus(
        service="gateway", state="healthy", latency_ms=15, ts="2026-12-30T18:00:00Z"
    )
    mon.start_recording()
    mon.stop_recording(target="payments")

    tl = mon.get_recorded_timeline()
    assert len(tl) == 2
    assert all(ev.offset_ms == 0 for ev in tl)
    assert {ev.service for ev in tl} == {"orders", "gateway"}
