"""Integration and safety tests for the chaos attack engine."""

import asyncio
import time

import docker
import httpx
import pytest

from controller.attacker import (
    TOXIC_NAME,
    AttackConflictError,
    AttackEngine,
    AttackNotAllowedError,
)


def _wait_for_http_ok(url: str, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(url, timeout=1.5)
            if resp.status_code == 200:
                return
        except Exception as exc:
            last_err = exc
        time.sleep(0.3)
    raise AssertionError(f"{url} did not return 200 within {timeout_s}s (last error: {last_err})")


def test_reject_attack_on_gateway_and_non_allowlisted_targets() -> None:
    engine = AttackEngine()
    for forbidden_target in ("gateway", "orders", "redis", "toxiproxy"):
        with pytest.raises(AttackNotAllowedError):
            asyncio.run(engine.run_attack("kill", forbidden_target, duration_s=1))


def test_reject_invalid_type_and_excessive_duration() -> None:
    engine = AttackEngine()
    with pytest.raises(AttackNotAllowedError):
        asyncio.run(engine.run_attack("restart", "payments", duration_s=1))
    with pytest.raises(AttackNotAllowedError):
        asyncio.run(engine.run_attack("latency", "payments", duration_s=31))
    with pytest.raises(AttackNotAllowedError):
        asyncio.run(engine.run_attack("latency", "payments", duration_s=0))


def test_concurrent_attack_is_rejected() -> None:
    engine = AttackEngine()

    async def _run() -> None:
        started = asyncio.Event()

        async def _on_started() -> None:
            started.set()

        first = asyncio.create_task(
            engine.run_attack("latency", "payments", duration_s=2, on_started=_on_started)
        )
        await started.wait()

        with pytest.raises(AttackConflictError):
            await engine.run_attack("latency", "inventory", duration_s=1)

        await first

    asyncio.run(_run())


def test_kill_payments_effect_and_recovery() -> None:
    engine = AttackEngine()
    docker_client = docker.from_env()
    observed_down = False

    async def _on_started() -> None:
        nonlocal observed_down
        # Wait briefly for process termination to complete
        await asyncio.sleep(0.3)
        container = docker_client.containers.list(
            all=True,
            filters={
                "label": [
                    "com.docker.compose.project=shop",
                    "com.docker.compose.service=payments",
                ]
            },
        )[0]
        container.reload()
        assert container.status != "running"
        with pytest.raises(httpx.HTTPError):
            httpx.get("http://localhost:8103/health", timeout=1.0)
        observed_down = True

    result = asyncio.run(
        engine.run_attack("kill", "payments", duration_s=1, on_started=_on_started)
    )
    assert observed_down is True
    assert result["reverted"] is True

    _wait_for_http_ok("http://localhost:8103/health", timeout_s=15.0)
    _wait_for_http_ok("http://localhost:8100/probe", timeout_s=15.0)


def test_pause_payments_effect_and_recovery() -> None:
    engine = AttackEngine()
    docker_client = docker.from_env()
    observed_paused = False

    async def _on_started() -> None:
        nonlocal observed_paused
        container = docker_client.containers.list(
            all=True,
            filters={
                "label": [
                    "com.docker.compose.project=shop",
                    "com.docker.compose.service=payments",
                ]
            },
        )[0]
        container.reload()
        assert container.status == "paused"
        observed_paused = True

    result = asyncio.run(
        engine.run_attack("pause", "payments", duration_s=1, on_started=_on_started)
    )
    assert observed_paused is True
    assert result["reverted"] is True

    _wait_for_http_ok("http://localhost:8103/health", timeout_s=10.0)
    _wait_for_http_ok("http://localhost:8100/probe", timeout_s=10.0)


def test_latency_payments_effect_and_recovery() -> None:
    engine = AttackEngine()
    observed_latency = False

    async def _on_started() -> None:
        nonlocal observed_latency
        toxics = httpx.get("http://localhost:8474/proxies/payments/toxics", timeout=2.0).json()
        assert any(t["name"] == TOXIC_NAME and t["attributes"]["latency"] == 3000 for t in toxics)

        # Confirm orders /probe is slowed past 1.5s by the 3000ms toxic
        with pytest.raises(httpx.ReadTimeout):
            httpx.get("http://localhost:8101/probe", timeout=1.5)
        observed_latency = True

    result = asyncio.run(
        engine.run_attack("latency", "payments", duration_s=1, on_started=_on_started)
    )
    assert observed_latency is True
    assert result["reverted"] is True

    # Toxic should be removed and orders /probe fast again
    toxics_after = httpx.get("http://localhost:8474/proxies/payments/toxics", timeout=2.0).json()
    assert toxics_after == []

    start = time.monotonic()
    resp = httpx.get("http://localhost:8101/probe", timeout=2.0)
    elapsed = time.monotonic() - start
    assert resp.status_code == 200
    assert elapsed < 1.0
