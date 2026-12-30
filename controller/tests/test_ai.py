"""Tests for LLM client, AI planner, AI reporter, fallbacks, and allowlist validation."""

import asyncio
import os
from typing import Any

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from controller.discovery import discover_topology
from controller.llm import LLMClient, LLMError, LLMTimeoutError
from controller.main import app
from controller.models import ExperimentPlan
from controller.planner import generate_plan
from controller.reporter import generate_report


class _MockLLMClient(LLMClient):
    """Test double for LLMClient returning fixed output or raising an error."""

    def __init__(
        self,
        response: dict[str, Any] | None = None,
        error: Exception | None = None,
        delay_s: float = 0.0,
    ) -> None:
        super().__init__(provider="openai", model="mock", api_key="mock-key", timeout_s=0.1)
        self._response = response
        self._error = error
        self._delay_s = delay_s

    async def complete_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        if self._delay_s > 0:
            await asyncio.sleep(self._delay_s)
        if self._error is not None:
            raise self._error
        assert self._response is not None
        return self._response


def test_planner_valid_llm_response() -> None:
    topology = discover_topology()
    mock = _MockLLMClient(
        response={
            "type": "latency",
            "target": "payments",
            "duration_s": 15,
            "hypothesis": "Slow payments will stall checkout.",
            "predicted_impact": ["orders", "gateway"],
        }
    )
    plan = asyncio.run(generate_plan(topology, llm_client=mock))
    assert plan.source == "llm"
    assert plan.type == "latency"
    assert plan.target == "payments"
    assert plan.duration_s == 15
    assert plan.predicted_impact == ["orders", "gateway"]


def test_planner_invalid_output_falls_back() -> None:
    topology = discover_topology()
    mock = _MockLLMClient(error=LLMError("Invalid JSON from model"))
    plan = asyncio.run(generate_plan(topology, llm_client=mock))
    assert plan.source == "fallback"
    assert plan.target == "payments"
    assert plan.type == "latency"
    assert set(plan.predicted_impact) == {"orders", "gateway"}


def test_planner_rejects_disallowed_target_and_falls_back() -> None:
    topology = discover_topology()
    mock = _MockLLMClient(
        response={
            "type": "kill",
            "target": "gateway",
            "duration_s": 15,
            "hypothesis": "Kill gateway",
            "predicted_impact": [],
        }
    )
    plan = asyncio.run(generate_plan(topology, llm_client=mock))
    assert plan.source == "fallback"
    assert plan.target == "payments"


def test_planner_timeout_falls_back() -> None:
    topology = discover_topology()
    mock = _MockLLMClient(error=LLMTimeoutError("Timed out after 10.0s"))
    plan = asyncio.run(generate_plan(topology, llm_client=mock))
    assert plan.source == "fallback"
    assert plan.target == "payments"


def test_reporter_valid_llm_response() -> None:
    topology = discover_topology()
    plan = ExperimentPlan(
        type="latency",
        target="payments",
        duration_s=15,
        hypothesis="Checkout will hang",
        predicted_impact=["orders", "gateway"],
    )
    mock = _MockLLMClient(
        response={
            "summary": "Payments latency degraded orders and gateway.",
            "root_cause": "Orders has no timeout or fallback on payment calls.",
            "evidence": ["orders probe timed out at 2000ms"],
            "fix": {"dependency": "payments", "timeout_ms": 800, "fallback": True},
        }
    )
    report = asyncio.run(
        generate_report(
            topology=topology,
            plan=plan,
            observed_impact=["gateway", "orders"],
            prediction_score=1.0,
            recovered=True,
            llm_client=mock,
        )
    )
    assert report.source == "llm"
    assert report.fix is not None
    assert report.fix.dependency == "payments"
    assert report.fix.timeout_ms == 800
    assert report.fix.fallback is True


def test_reporter_invalid_fix_falls_back() -> None:
    topology = discover_topology()
    plan = ExperimentPlan(
        type="latency",
        target="payments",
        duration_s=15,
        hypothesis="Checkout will hang",
        predicted_impact=["orders", "gateway"],
    )
    mock = _MockLLMClient(
        response={
            "summary": "Bad fix test",
            "root_cause": "Bad fix target",
            "evidence": [],
            "fix": {"dependency": "gateway", "timeout_ms": 800, "fallback": True},
        }
    )
    report = asyncio.run(
        generate_report(
            topology=topology,
            plan=plan,
            observed_impact=["gateway", "orders"],
            prediction_score=1.0,
            recovered=True,
            llm_client=mock,
        )
    )
    assert report.source == "fallback"
    assert report.fix is not None
    assert report.fix.dependency == "payments"


def test_reporter_timeout_falls_back() -> None:
    topology = discover_topology()
    plan = ExperimentPlan(
        type="latency",
        target="payments",
        duration_s=15,
        hypothesis="Checkout will hang",
        predicted_impact=["orders", "gateway"],
    )
    mock = _MockLLMClient(error=LLMTimeoutError("Timed out after 10.0s"))
    report = asyncio.run(
        generate_report(
            topology=topology,
            plan=plan,
            observed_impact=["gateway", "orders"],
            prediction_score=1.0,
            recovered=True,
            llm_client=mock,
        )
    )
    assert report.source == "fallback"
    assert report.fix is not None
    assert report.fix.dependency == "payments"


def test_api_plan_endpoint_returns_valid_plan() -> None:
    client = TestClient(app)
    resp = client.post("/api/plan")
    assert resp.status_code == 200
    data = resp.json()
    assert data["type"] in {"kill", "pause", "latency"}
    assert data["target"] in {"inventory", "payments"}
    assert 1 <= data["duration_s"] <= 30
    assert data["source"] in {"llm", "fallback"}


def test_scenario_prompt_keyword_fallback() -> None:
    client = TestClient(app)

    r1 = client.post(
        "/api/plan",
        json={"prompt": "Simulate a Black Friday payment gateway slowdown"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["type"] == "latency"
    assert d1["target"] == "payments"

    r2 = client.post("/api/plan", json={"prompt": "Kill inventory"})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["type"] == "kill"
    assert d2["target"] == "inventory"

    r3 = client.post("/api/plan", json={"prompt": "Freeze inventory stock service"})
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["type"] == "pause"
    assert d3["target"] == "inventory"


def test_real_llm_plan_call_when_configured() -> None:
    load_dotenv()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not api_key:
        pytest.skip("Set LLM_API_KEY in .env to run the live LLM verification test")

    topology = discover_topology()
    plan = asyncio.run(generate_plan(topology, llm_client=LLMClient()))
    assert plan.source == "llm"
    assert plan.target in {"inventory", "payments"}
    assert plan.type in {"kill", "pause", "latency"}
