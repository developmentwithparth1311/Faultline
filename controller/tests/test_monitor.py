"""Tests for service monitor, WebSocket events, SQLite store, and experiment lifecycle."""

import asyncio
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from controller.attacker import AttackEngine
from controller.main import app
from controller.models import ExperimentPlan, ExperimentReport, ExperimentResult, FixConfig
from controller.monitor import ServiceMonitor, compute_prediction_score
from controller.store import ExperimentStore


def test_prediction_score_calculation() -> None:
    assert compute_prediction_score([], []) == 1.0
    assert compute_prediction_score(["orders", "gateway"], ["gateway", "orders"]) == 1.0
    assert compute_prediction_score(["orders", "gateway"], ["orders"]) == 0.5
    assert compute_prediction_score(["orders"], ["inventory"]) == 0.0


def test_sqlite_store_save_and_get(tmp_path: Path) -> None:
    db_file = tmp_path / "test_faultline.db"
    store = ExperimentStore(db_path=db_file)

    exp = ExperimentResult(
        id="exp-123",
        plan=ExperimentPlan(
            type="latency",
            target="payments",
            duration_s=15,
            hypothesis="Checkout will hang",
            predicted_impact=["orders", "gateway"],
        ),
        observed_impact=["gateway", "orders"],
        prediction_score=1.0,
        recovered=True,
        report=ExperimentReport(
            summary="Payments latency degraded checkout",
            root_cause="No timeout or fallback",
            evidence=["orders probe timed out"],
            fix=FixConfig(dependency="payments", timeout_ms=800, fallback=True),
        ),
    )
    saved = store.save_experiment(exp)
    loaded = store.get_experiment("exp-123")

    assert loaded is not None
    assert loaded.id == saved.id
    assert loaded.plan.target == "payments"
    assert loaded.observed_impact == ["gateway", "orders"]
    assert loaded.prediction_score == 1.0
    assert loaded.recovered is True
    assert loaded.report.fix is not None
    assert loaded.report.fix.timeout_ms == 800
    assert store.get_experiment("missing") is None
    assert len(store.list_experiments()) == 1


def test_websocket_streams_status_events() -> None:
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            msg = ws.receive_json()
            assert msg["event"] == "status"
            assert msg["service"] in {"gateway", "orders", "inventory", "payments"}
            assert msg["state"] in {"healthy", "degraded", "down"}
            assert isinstance(msg["latency_ms"], int)
            assert isinstance(msg["ts"], str)


def test_kill_payments_marks_down_and_degraded_then_recovers(tmp_path: Path) -> None:
    """Done-when integration check: killing payments marks payments down, orders & gateway
    degraded, saves the experiment to SQLite, and all services recover within 20s."""
    monitor = ServiceMonitor()
    engine = AttackEngine()
    store = ExperimentStore(db_path=tmp_path / "integration.db")

    observed_states: dict[str, set[str]] = {
        "gateway": set(),
        "orders": set(),
        "inventory": set(),
        "payments": set(),
    }

    async def _run() -> tuple[ExperimentResult, dict[str, set[str]]]:
        await engine.revert_all()
        await monitor.start()
        try:
            # Ensure baseline healthy before attacking
            baseline_ok = await monitor.wait_for_recovery(timeout_s=15.0)
            assert baseline_ok is True

            async def _on_started() -> None:
                monitor.start_recording()

            # Sample states during a 3-second kill attack on payments
            async def _sampler(stop_event: asyncio.Event) -> None:
                while not stop_event.is_set():
                    for svc, st in monitor.states.items():
                        if svc in observed_states:
                            observed_states[svc].add(st.state)
                    await asyncio.sleep(0.2)

            stop_sampling = asyncio.Event()
            sampler_task = asyncio.create_task(_sampler(stop_sampling))

            await engine.run_attack(
                attack_type="kill",
                target="payments",
                duration_s=3,
                on_started=_on_started,
            )

            stop_sampling.set()
            await sampler_task

            observed_impact, _events = monitor.stop_recording(target="payments")
            recovered = await monitor.wait_for_recovery(timeout_s=20.0)

            plan = ExperimentPlan(
                type="kill",
                target="payments",
                duration_s=3,
                hypothesis="Killing payments will degrade orders and gateway",
                predicted_impact=["orders", "gateway"],
            )
            result = ExperimentResult(
                id="kill-payments-check",
                plan=plan,
                observed_impact=observed_impact,
                prediction_score=compute_prediction_score(plan.predicted_impact, observed_impact),
                recovered=recovered,
                report=ExperimentReport(),
            )
            saved = store.save_experiment(result)
            return saved, observed_states
        finally:
            await monitor.stop()
            await engine.revert_all()

    saved, states_seen = asyncio.run(_run())

    assert "down" in states_seen["payments"]
    assert "degraded" in states_seen["orders"]
    assert "degraded" in states_seen["gateway"]
    assert set(saved.observed_impact) == {"gateway", "orders"}
    assert saved.prediction_score == 1.0
    assert saved.recovered is True

    persisted = store.get_experiment("kill-payments-check")
    assert persisted is not None
    assert persisted.recovered is True
    assert set(persisted.observed_impact) == {"gateway", "orders"}
