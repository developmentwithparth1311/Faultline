"""Tests for code_patch diffs and Markdown post-mortem export."""

from pathlib import Path

from fastapi.testclient import TestClient

from controller import main as controller_main
from controller.models import (
    ExperimentPlan,
    ExperimentResult,
    FixConfig,
    FixVerificationResult,
)
from controller.reporter import default_code_patch, template_report
from controller.store import ExperimentStore


def test_template_report_includes_code_patch_for_payments_and_inventory() -> None:
    pay_plan = ExperimentPlan(
        type="latency",
        target="payments",
        duration_s=15,
        hypothesis="Slow payments will stall checkout.",
        predicted_impact=["orders", "gateway"],
    )
    pay_report = template_report(
        plan=pay_plan,
        observed_impact=["gateway", "orders"],
        prediction_score=1.0,
        recovered=True,
    )
    assert pay_report.code_patch is not None
    assert pay_report.code_patch.file == "shop/orders/main.py"
    assert "timeout=0.8" in pay_report.code_patch.diff
    assert "pending" in pay_report.code_patch.diff

    inv_plan = ExperimentPlan(
        type="kill",
        target="inventory",
        duration_s=15,
        hypothesis="Killing inventory will break stock checks.",
        predicted_impact=["orders", "gateway"],
    )
    inv_report = template_report(
        plan=inv_plan,
        observed_impact=["gateway", "orders"],
        prediction_score=1.0,
        recovered=True,
    )
    assert inv_report.code_patch is not None
    assert "pending_stock_check" in inv_report.code_patch.diff


def test_export_postmortem_markdown_endpoint(tmp_path: Path, monkeypatch) -> None:
    test_store = ExperimentStore(db_path=tmp_path / "postmortem.db")
    monkeypatch.setattr(controller_main, "store", test_store)

    plan = ExperimentPlan(
        type="latency",
        target="payments",
        duration_s=15,
        hypothesis="If payments is slow, checkout will hang.",
        predicted_impact=["orders", "gateway"],
    )
    report = template_report(
        plan=plan,
        observed_impact=["gateway", "orders"],
        prediction_score=1.0,
        recovered=True,
    )
    before = ExperimentResult(
        id="exp-pm-1",
        plan=plan,
        observed_impact=["gateway", "orders"],
        prediction_score=1.0,
        recovered=True,
        report=report,
        created_at="2026-12-30T18:00:00+00:00",
    )
    after = ExperimentResult(
        id="exp-pm-2",
        plan=plan,
        observed_impact=[],
        prediction_score=0.0,
        recovered=True,
        report=template_report(
            plan=plan,
            observed_impact=[],
            prediction_score=0.0,
            recovered=True,
        ),
        created_at="2026-12-30T18:01:00+00:00",
    )
    test_store.save_experiment(before)
    test_store.save_experiment(after)
    test_store.save_verification(
        before.id,
        FixVerificationResult(
            fix_applied=FixConfig(dependency="payments", timeout_ms=800, fallback=True),
            before=before,
            after=after,
            improved=True,
            summary="Before: [gateway, orders]. After: [none].",
        ),
    )

    client = TestClient(controller_main.app)
    resp = client.get("/api/experiments/exp-pm-1/postmortem")
    assert resp.status_code == 200
    assert "text/markdown" in resp.headers["content-type"]
    assert 'filename="postmortem-exp-pm-1.md"' in resp.headers["content-disposition"]

    md = resp.text
    assert "# Faultline Post-Mortem: `exp-pm-1`" in md
    assert "If payments is slow, checkout will hang." in md
    assert "100%" in md
    assert "```diff" in md
    assert default_code_patch("payments", 800).diff in md
    assert "## Before / After Verification" in md
    assert "Verified Improved" in md

    missing = client.get("/api/experiments/does-not-exist/postmortem")
    assert missing.status_code == 404
