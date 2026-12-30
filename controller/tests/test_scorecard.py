"""Tests for resilience scorecard grading and full audit autopilot."""

from pathlib import Path

from fastapi.testclient import TestClient

from controller import main as controller_main
from controller.models import ExperimentPlan, ExperimentReport, ExperimentResult
from controller.store import ExperimentStore


def _make_exp(
    exp_id: str,
    target: str,
    observed: list[str],
    score: float = 1.0,
    recovered: bool = True,
) -> ExperimentResult:
    return ExperimentResult(
        id=exp_id,
        plan=ExperimentPlan(
            type="latency",
            target=target,
            duration_s=10,
            hypothesis="test",
            predicted_impact=["orders", "gateway"],
        ),
        observed_impact=observed,
        prediction_score=score,
        recovered=recovered,
        report=ExperimentReport(),
    )


def test_scorecard_grading_progression() -> None:
    # Untested baseline -> C
    c = controller_main.compute_scorecard([], [])
    assert c.grade == "C"

    # Tested and degraded without fix -> D
    d = controller_main.compute_scorecard(
        [_make_exp("e1", "payments", ["gateway", "orders"], score=1.0, recovered=True)],
        [],
    )
    assert d.grade == "D"
    assert d.avg_prediction_score == 1.0

    # Poor recovery -> F
    f = controller_main.compute_scorecard(
        [_make_exp("e1", "payments", ["gateway", "orders"], score=1.0, recovered=False)],
        [],
    )
    assert f.grade == "F"

    # One dependency hardened -> B
    b = controller_main.compute_scorecard(
        [_make_exp("e2", "payments", [], score=1.0, recovered=True)],
        ["payments"],
    )
    assert b.grade == "B"

    # Both dependencies hardened and verified clean -> A+
    a_plus = controller_main.compute_scorecard(
        [
            _make_exp("e3", "inventory", [], score=0.9, recovered=True),
            _make_exp("e2", "payments", [], score=1.0, recovered=True),
        ],
        ["inventory", "payments"],
    )
    assert a_plus.grade == "A+"
    assert a_plus.hardened_dependencies == ["inventory", "payments"]


def test_audit_endpoint_runs_both_targets_and_returns_scorecard(
    tmp_path: Path, monkeypatch
) -> None:
    test_store = ExperimentStore(db_path=tmp_path / "audit.db")
    monkeypatch.setattr(controller_main, "store", test_store)

    targets_run: list[str] = []

    async def _fake_execute(plan: ExperimentPlan) -> ExperimentResult:
        targets_run.append(plan.target)
        res = _make_exp(
            f"audit-{plan.target}",
            target=plan.target,
            observed=[],
            score=1.0,
            recovered=True,
        )
        return test_store.save_experiment(res)

    async def _fake_hardened() -> list[str]:
        return ["inventory", "payments"]

    monkeypatch.setattr(controller_main, "_execute_experiment", _fake_execute)
    monkeypatch.setattr(controller_main, "_fetch_hardened_dependencies", _fake_hardened)

    client = TestClient(controller_main.app)
    resp = client.post("/api/audit")
    assert resp.status_code == 200
    data = resp.json()
    assert targets_run == ["payments", "inventory"]
    assert len(data["experiment_ids"]) == 2
    assert data["scorecard"]["grade"] == "A+"
    assert data["scorecard"]["total_experiments"] == 2

    sc_resp = client.get("/api/scorecard")
    assert sc_resp.status_code == 200
    assert sc_resp.json()["grade"] == "A+"
