"""Background live checkout traffic generator and revenue-at-risk tracker."""

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any, Literal

import httpx

from controller.models import TrafficStatus

logger = logging.getLogger(__name__)

DEFAULT_CHECKOUT_URL = os.getenv("GATEWAY_CHECKOUT_URL", "http://localhost:8100/checkout")
CHECKOUT_TIMEOUT_S = 2.5
DEFAULT_INTERVAL_MS = 1000
DEFAULT_ORDER_VALUE_USD = 50.0

TickOutcome = Literal["confirmed", "pending", "failed"]
BroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]
OnOutcomeFn = Callable[[TickOutcome, int], Awaitable[None]]


class TrafficGenerator:
    """Sends periodic checkout requests and tracks confirmed, pending, failed, and revenue at risk."""

    def __init__(
        self,
        checkout_url: str = DEFAULT_CHECKOUT_URL,
        broadcast: BroadcastFn | None = None,
        on_outcome: OnOutcomeFn | None = None,
        timeout_s: float = CHECKOUT_TIMEOUT_S,
    ) -> None:
        self._checkout_url = checkout_url
        self._broadcast = broadcast
        self._on_outcome = on_outcome
        self._timeout_s = timeout_s

        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._interval_ms = DEFAULT_INTERVAL_MS
        self._order_value_usd = DEFAULT_ORDER_VALUE_USD

        self._total = 0
        self._confirmed = 0
        self._pending = 0
        self._failed = 0
        self._revenue_at_risk_usd = 0.0

    def status(self) -> TrafficStatus:
        return TrafficStatus(
            running=self._running,
            total=self._total,
            confirmed=self._confirmed,
            pending=self._pending,
            failed=self._failed,
            revenue_at_risk_usd=round(self._revenue_at_risk_usd, 2),
        )

    def reset_counters(self) -> TrafficStatus:
        """Reset all traffic counters and revenue-at-risk back to zero."""
        self._total = 0
        self._confirmed = 0
        self._pending = 0
        self._failed = 0
        self._revenue_at_risk_usd = 0.0
        return self.status()

    def record_outcome(self, outcome: TickOutcome, latency_ms: int) -> dict[str, Any]:
        """Update counters for a single checkout tick and build the WebSocket event payload."""
        self._total += 1
        if outcome == "confirmed":
            self._confirmed += 1
        elif outcome == "pending":
            self._pending += 1
        else:
            self._failed += 1
            self._revenue_at_risk_usd += self._order_value_usd

        return {
            "event": "traffic_tick",
            "status": outcome,
            "latency_ms": latency_ms,
            "revenue_at_risk_usd": round(self._revenue_at_risk_usd, 2),
            "total": self._total,
            "confirmed": self._confirmed,
            "pending": self._pending,
            "failed": self._failed,
            "ts": datetime.now(timezone.utc).isoformat(),
        }

    async def send_once(self, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
        """Send one POST /checkout request, classify outcome, update counters, and broadcast."""
        owns_client = client is None
        http = client or httpx.AsyncClient()
        start = time.monotonic()
        outcome: TickOutcome = "failed"
        try:
            resp = await http.post(
                self._checkout_url,
                json={"item": "book", "qty": 1},
                timeout=self._timeout_s,
            )
            if resp.status_code == 200:
                body = resp.json()
                order_status = body.get("status")
                if order_status == "confirmed":
                    outcome = "confirmed"
                elif order_status in ("pending", "pending_stock_check"):
                    outcome = "pending"
                else:
                    outcome = "failed"
            else:
                outcome = "failed"
        except Exception:
            outcome = "failed"
        finally:
            if owns_client:
                await http.aclose()

        latency_ms = int((time.monotonic() - start) * 1000)
        event = self.record_outcome(outcome, latency_ms)

        if self._broadcast is not None:
            try:
                await self._broadcast(event)
            except Exception as exc:
                logger.warning("Failed to broadcast traffic_tick: %s", exc)
        if self._on_outcome is not None:
            try:
                await self._on_outcome(outcome, latency_ms)
            except Exception as exc:
                logger.warning("Traffic outcome hook error: %s", exc)
        return event

    async def _loop(self) -> None:
        async with httpx.AsyncClient() as client:
            while self._running:
                tick_start = time.monotonic()
                try:
                    await self.send_once(client=client)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Traffic tick error: %s", exc)
                elapsed = time.monotonic() - tick_start
                sleep_s = max(0.0, (self._interval_ms / 1000.0) - elapsed)
                await asyncio.sleep(sleep_s)

    async def start(
        self,
        interval_ms: int = DEFAULT_INTERVAL_MS,
        order_value_usd: float = DEFAULT_ORDER_VALUE_USD,
    ) -> TrafficStatus:
        """Start the background checkout traffic loop."""
        self._interval_ms = max(200, interval_ms)
        self._order_value_usd = max(0.0, float(order_value_usd))
        if self._running:
            return self.status()
        self._running = True
        self._task = asyncio.create_task(self._loop(), name="faultline-traffic")
        return self.status()

    async def stop(self) -> TrafficStatus:
        """Stop the background checkout traffic loop."""
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        return self.status()
