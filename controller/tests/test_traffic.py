"""Unit and API tests for live checkout traffic generator and revenue-at-risk counters."""

import asyncio
from typing import Any

import httpx
from fastapi.testclient import TestClient

from controller.main import app
from controller.traffic import TrafficGenerator


def _make_mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_traffic_state_transitions_confirmed_pending_failed() -> None:
    events: list[dict[str, Any]] = []

    async def _broadcast(ev: dict[str, Any]) -> None:
        events.append(ev)

    gen = TrafficGenerator(
        checkout_url="http://shop.test/checkout",
        broadcast=_broadcast,
        timeout_s=2.5,
    )

    responses = [
        httpx.Response(200, json={"status": "confirmed"}),
        httpx.Response(200, json={"status": "pending"}),
        httpx.Response(200, json={"status": "pending_stock_check"}),
        httpx.Response(503, json={"detail": "orders failed"}),
    ]
    idx = 0

    def _handler(_req: httpx.Request) -> httpx.Response:
        nonlocal idx
        if idx < len(responses):
            resp = responses[idx]
            idx += 1
            return resp
        raise httpx.ReadTimeout("checkout timed out")

    async def _run() -> None:
        async with _make_mock_client(_handler) as client:
            for _ in range(5):
                await gen.send_once(client=client)

    asyncio.run(_run())

    st = gen.status()
    assert st.total == 5
    assert st.confirmed == 1
    assert st.pending == 2
    assert st.failed == 2
    assert st.revenue_at_risk_usd == 100.0

    assert len(events) == 5
    assert [e["status"] for e in events] == [
        "confirmed",
        "pending",
        "pending",
        "failed",
        "failed",
    ]
    assert events[-1]["event"] == "traffic_tick"
    assert events[-1]["revenue_at_risk_usd"] == 100.0

    reset = gen.reset_counters()
    assert reset.total == 0
    assert reset.confirmed == 0
    assert reset.pending == 0
    assert reset.failed == 0
    assert reset.revenue_at_risk_usd == 0.0


def test_traffic_api_start_status_stop_and_reset() -> None:
    with TestClient(app) as client:
        st0 = client.get("/api/traffic/status")
        assert st0.status_code == 200
        assert st0.json()["running"] is False

        started = client.post(
            "/api/traffic/start",
            json={"interval_ms": 500, "order_value_usd": 50},
        )
        assert started.status_code == 200
        assert started.json()["running"] is True

        stopped = client.post("/api/traffic/stop")
        assert stopped.status_code == 200
        assert stopped.json()["running"] is False

        reset = client.post("/api/reset")
        assert reset.status_code == 200
        assert reset.json()["traffic"]["total"] == 0
        assert reset.json()["traffic"]["revenue_at_risk_usd"] == 0.0
