"""End-to-end integration tests for fix, rerun verification, and reset endpoints."""

import time

import httpx
from fastapi.testclient import TestClient

from controller.main import app


def test_fix_and_verify_latency_on_payments_and_reset() -> None:
    """Done-when check: latency on payments degrades checkout before the fix,
    and after the fix checkout returns 'pending' in under 1.5 s."""
    with TestClient(app) as client:
        # 1. Start from a clean weak state
        reset_resp = client.post("/api/reset")
        assert reset_resp.status_code == 200
        assert reset_resp.json()["resilience"]["payments"] == {
            "timeout_ms": None,
            "fallback": False,
        }

        # Give monitor a moment to register baseline healthy state
        time.sleep(1.0)

        # 2. Run latency attack on payments BEFORE fix
        exp_resp = client.post(
            "/api/experiments",
            json={
                "type": "latency",
                "target": "payments",
                "duration_s": 4,
                "hypothesis": "If payments is slow, checkout will hang.",
                "predicted_impact": ["orders", "gateway"],
            },
        )
        assert exp_resp.status_code == 200
        before = exp_resp.json()
        assert set(before["observed_impact"]) == {"gateway", "orders"}
        assert before["prediction_score"] == 1.0
        assert before["recovered"] is True
        assert before["report"]["fix"]["dependency"] == "payments"

        # 3. Apply fix and rerun the exact same plan
        fix_resp = client.post(f"/api/experiments/{before['id']}/fix")
        assert fix_resp.status_code == 200
        verification = fix_resp.json()
        assert verification["improved"] is True
        assert verification["after"]["observed_impact"] == []
        assert verification["after"]["recovered"] is True

        # 4. Verify live checkout under 3000ms latency on payments returns 'pending' in < 1.5s
        toxic_resp = httpx.post(
            "http://localhost:8474/proxies/payments/toxics",
            json={
                "name": "verify_checkout_latency",
                "type": "latency",
                "stream": "downstream",
                "toxicity": 1.0,
                "attributes": {"latency": 3000},
            },
            timeout=5.0,
        )
        toxic_resp.raise_for_status()
        try:
            t0 = time.monotonic()
            checkout_resp = httpx.post(
                "http://localhost:8100/checkout",
                json={"item": "book", "qty": 1},
                timeout=5.0,
            )
            elapsed = time.monotonic() - t0
            assert checkout_resp.status_code == 200
            assert checkout_resp.json()["status"] == "pending"
            assert elapsed < 1.5
        finally:
            httpx.delete(
                "http://localhost:8474/proxies/payments/toxics/verify_checkout_latency",
                timeout=5.0,
            )

        # 5. Reset restores weak state and confirmed checkout
        final_reset = client.post("/api/reset")
        assert final_reset.status_code == 200
        assert final_reset.json()["resilience"]["payments"] == {
            "timeout_ms": None,
            "fallback": False,
        }

        normal_checkout = httpx.post(
            "http://localhost:8100/checkout",
            json={"item": "book", "qty": 1},
            timeout=5.0,
        )
        assert normal_checkout.status_code == 200
        assert normal_checkout.json()["status"] == "confirmed"
