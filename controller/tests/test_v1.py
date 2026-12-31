"""Tests for expanded Toxiproxy fault modes (jitter, reset_peer, bandwidth) and container inspector."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from controller.attacker import TOXIC_SPECS, AttackEngine
from controller.main import app


@pytest.mark.parametrize("attack_type", ["jitter", "reset_peer", "bandwidth"])
def test_expanded_toxiproxy_faults_inject_and_revert(attack_type: str) -> None:
    engine = AttackEngine()
    expected_name = TOXIC_SPECS[attack_type]["name"]
    expected_type = TOXIC_SPECS[attack_type]["type"]
    observed = False

    async def _on_started() -> None:
        nonlocal observed
        toxics = httpx.get("http://localhost:8474/proxies/payments/toxics", timeout=2.0).json()
        assert any(t["name"] == expected_name and t["type"] == expected_type for t in toxics)
        observed = True

    result = asyncio.run(
        engine.run_attack(attack_type, "payments", duration_s=1, on_started=_on_started)
    )
    assert observed is True
    assert result["reverted"] is True

    toxics_after = httpx.get("http://localhost:8474/proxies/payments/toxics", timeout=2.0).json()
    assert toxics_after == []


def test_inspect_service_returns_live_metrics_and_logs() -> None:
    client = TestClient(app)

    for svc in ("orders", "payments"):
        resp = client.get(f"/api/services/{svc}/inspect")
        assert resp.status_code == 200
        data = resp.json()
        assert data["service"] == svc
        assert data["status"] == "running"
        assert isinstance(data["cpu_percent"], float)
        assert data["memory_mb"] > 0
        assert data["memory_limit_mb"] > 0
        assert data["uptime_s"] >= 0
        assert isinstance(data["logs"], list)

    missing = client.get("/api/services/nonexistent/inspect")
    assert missing.status_code == 404


def test_resilience_state_endpoint_returns_payments_and_inventory() -> None:
    client = TestClient(app)
    resp = client.get("/api/resilience/state")
    assert resp.status_code == 200
    data = resp.json()
    assert "payments" in data
    assert "inventory" in data
    assert "fallback" in data["payments"]
    assert "timeout_ms" in data["payments"]
