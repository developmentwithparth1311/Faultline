"""Service health/probe monitor and WebSocket broadcaster."""

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import WebSocket

from controller.discovery import discover_topology
from controller.models import ServiceState, ServiceStatus, TimelineEvent

logger = logging.getLogger(__name__)

POLL_INTERVAL_S = 0.5
PROBE_TIMEOUT_S = 2.0
HEALTH_TIMEOUT_S = 1.5
DEGRADED_LATENCY_MS = 1000


def compute_prediction_score(predicted: list[str], observed: list[str]) -> float:
    """Compute Jaccard similarity between predicted and observed impact sets."""
    pred_set = set(predicted)
    obs_set = set(observed)
    union = pred_set | obs_set
    if not union:
        return 1.0
    return round(len(pred_set & obs_set) / len(union), 4)


class ServiceMonitor:
    """Polls shop services every 500 ms and broadcasts live status over WebSocket."""

    def __init__(
        self,
        services: dict[str, int] | None = None,
        poll_interval_s: float = POLL_INTERVAL_S,
        probe_timeout_s: float = PROBE_TIMEOUT_S,
    ) -> None:
        if services is not None:
            self._services = dict(services)
        else:
            topology = discover_topology()
            self._services = {
                node.id: node.host_port
                for node in topology.nodes
                if node.host_port is not None
            }
        self._poll_interval_s = poll_interval_s
        self._probe_timeout_s = probe_timeout_s
        self._states: dict[str, ServiceStatus] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._running = False
        self._clients: set[WebSocket] = set()

        # Active experiment impact & timeline recording
        self._recording = False
        self._record_start: float = 0.0
        self._recorded_degraded: set[str] = set()
        self._recorded_events: list[dict[str, Any]] = []
        self._timeline: list[TimelineEvent] = []
        self._last_timeline_state: dict[str, ServiceState] = {}
        self._last_timeline_offset_ms: dict[str, int] = {}

    @property
    def services(self) -> dict[str, int]:
        return dict(self._services)

    @property
    def states(self) -> dict[str, ServiceStatus]:
        return dict(self._states)

    async def start(self) -> None:
        """Start background polling loops for all HTTP services."""
        if self._running:
            return
        self._running = True
        self._tasks = [
            asyncio.create_task(self._poll_loop(service, port), name=f"monitor-{service}")
            for service, port in self._services.items()
        ]

    async def stop(self) -> None:
        """Stop all background polling loops."""
        self._running = False
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []

    async def connect(self, websocket: WebSocket) -> None:
        """Register a WebSocket client and send current service states."""
        await websocket.accept()
        self._clients.add(websocket)
        for status in self._states.values():
            await self._send_safe(
                websocket,
                {
                    "event": "status",
                    "service": status.service,
                    "state": status.state,
                    "latency_ms": status.latency_ms,
                    "ts": status.ts,
                },
            )

    def disconnect(self, websocket: WebSocket) -> None:
        """Unregister a WebSocket client."""
        self._clients.discard(websocket)

    async def _send_safe(self, websocket: WebSocket, payload: dict[str, Any]) -> bool:
        try:
            await websocket.send_json(payload)
            return True
        except Exception:
            return False

    async def broadcast(self, payload: dict[str, Any]) -> None:
        """Broadcast an event payload to all connected WebSocket clients."""
        if not self._clients:
            return
        clients = list(self._clients)
        results = await asyncio.gather(
            *(self._send_safe(ws, payload) for ws in clients),
            return_exceptions=True,
        )
        for ws, ok in zip(clients, results):
            if ok is not True:
                self._clients.discard(ws)

    def start_recording(self) -> None:
        """Begin recording services that leave healthy and capture cascade timeline events."""
        self._recorded_degraded = set()
        self._recorded_events = []
        self._timeline = []
        self._last_timeline_state = {}
        self._last_timeline_offset_ms = {}
        self._record_start = time.monotonic()

        # Capture baseline t=0ms snapshot for all known services
        for svc, st in sorted(self._states.items()):
            self._timeline.append(
                TimelineEvent(
                    offset_ms=0,
                    service=svc,
                    state=st.state,
                    latency_ms=st.latency_ms,
                    ts=st.ts,
                )
            )
            self._last_timeline_state[svc] = st.state
            self._last_timeline_offset_ms[svc] = 0

        self._recording = True

    def stop_recording(self, target: str) -> tuple[list[str], list[dict[str, Any]]]:
        """Stop recording and return (observed_impact excluding target, recorded events)."""
        self._recording = False
        observed = sorted(svc for svc in self._recorded_degraded if svc != target)
        return observed, list(self._recorded_events)

    def get_recorded_timeline(self) -> list[TimelineEvent]:
        """Return the chronological cascade timeline captured during the last recording."""
        return list(self._timeline)

    async def poll_once(self, service: str, port: int) -> ServiceStatus:
        """Check /health then /probe for one service and classify its state."""
        base_url = f"http://localhost:{port}"
        ts = datetime.now(timezone.utc).isoformat()
        state: ServiceState = "down"
        latency_ms = 0

        async with httpx.AsyncClient() as client:
            health_start = time.monotonic()
            try:
                health_resp = await client.get(f"{base_url}/health", timeout=HEALTH_TIMEOUT_S)
                health_ok = health_resp.status_code == 200
            except Exception:
                health_ok = False
            health_ms = int((time.monotonic() - health_start) * 1000)

            if not health_ok:
                state = "down"
                latency_ms = health_ms
            else:
                probe_start = time.monotonic()
                try:
                    probe_resp = await client.get(
                        f"{base_url}/probe", timeout=self._probe_timeout_s
                    )
                    probe_ms = int((time.monotonic() - probe_start) * 1000)
                    if probe_resp.status_code == 200 and probe_ms < DEGRADED_LATENCY_MS:
                        state = "healthy"
                    else:
                        state = "degraded"
                    latency_ms = probe_ms
                except Exception:
                    probe_ms = int((time.monotonic() - probe_start) * 1000)
                    state = "degraded"
                    latency_ms = probe_ms

        status = ServiceStatus(
            service=service,
            state=state,
            latency_ms=latency_ms,
            ts=ts,
        )
        self._states[service] = status

        event = {
            "event": "status",
            "service": status.service,
            "state": status.state,
            "latency_ms": status.latency_ms,
            "ts": status.ts,
        }

        if self._recording:
            offset_ms = max(0, int((time.monotonic() - self._record_start) * 1000))
            prev_state = self._last_timeline_state.get(service)
            prev_offset = self._last_timeline_offset_ms.get(service, -1000)
            if prev_state != state or (offset_ms - prev_offset) >= 1000:
                self._timeline.append(
                    TimelineEvent(
                        offset_ms=offset_ms,
                        service=service,
                        state=state,
                        latency_ms=latency_ms,
                        ts=ts,
                    )
                )
                self._last_timeline_state[service] = state
                self._last_timeline_offset_ms[service] = offset_ms

            if state != "healthy":
                self._recorded_degraded.add(service)
                self._recorded_events.append(event)

        await self.broadcast(event)
        return status

    async def _poll_loop(self, service: str, port: int) -> None:
        while self._running:
            tick_start = time.monotonic()
            try:
                await self.poll_once(service, port)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Monitor poll error for %s: %s", service, exc)
            elapsed = time.monotonic() - tick_start
            sleep_for = max(0.0, self._poll_interval_s - elapsed)
            await asyncio.sleep(sleep_for)

    async def wait_for_recovery(self, timeout_s: float = 20.0) -> bool:
        """Wait until all monitored services report healthy within timeout_s."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if len(self._states) == len(self._services) and all(
                self._states[svc].state == "healthy" for svc in self._services
            ):
                return True
            await asyncio.sleep(0.25)
        return False
