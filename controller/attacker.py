"""Chaos attack engine using Docker SDK and Toxiproxy."""

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from typing import Any

import docker
import httpx
from docker.errors import DockerException, NotFound
from docker.models.containers import Container

logger = logging.getLogger(__name__)

COMPOSE_PROJECT = "shop"
ALLOWED_TARGETS = frozenset({"inventory", "payments"})
TOXIPROXY_ATTACK_TYPES = frozenset({"latency", "jitter", "reset_peer", "bandwidth"})
ALLOWED_ATTACK_TYPES = frozenset({"kill", "pause", "latency", "jitter", "reset_peer", "bandwidth"})
DEFAULT_DURATION_S = 15
MAX_DURATION_S = 30
LATENCY_MS = 3000
TOXIC_NAME = "faultline_latency"
DEFAULT_TOXIPROXY_URL = os.getenv("TOXIPROXY_URL", "http://localhost:8474")

TOXIC_SPECS: dict[str, dict[str, Any]] = {
    "latency": {
        "name": TOXIC_NAME,
        "type": "latency",
        "stream": "downstream",
        "toxicity": 1.0,
        "attributes": {"latency": LATENCY_MS},
    },
    "jitter": {
        "name": "faultline_jitter",
        "type": "latency",
        "stream": "downstream",
        "toxicity": 1.0,
        "attributes": {"latency": 1500, "jitter": 1200},
    },
    "reset_peer": {
        "name": "faultline_reset_peer",
        "type": "reset_peer",
        "stream": "downstream",
        "toxicity": 1.0,
        "attributes": {"timeout": 200},
    },
    "bandwidth": {
        "name": "faultline_bandwidth",
        "type": "bandwidth",
        "stream": "downstream",
        "toxicity": 1.0,
        "attributes": {"rate": 1},
    },
}


class AttackNotAllowedError(ValueError):
    """Raised when an attack target, type, or duration violates safety rules."""


class AttackConflictError(RuntimeError):
    """Raised when an attack is requested while another attack is already running."""


Callback = Callable[[], Awaitable[None] | None]


class AttackEngine:
    """Executes and reverts controlled faults against allowlisted shop services."""

    def __init__(
        self,
        docker_client: docker.DockerClient | None = None,
        toxiproxy_url: str = DEFAULT_TOXIPROXY_URL,
    ) -> None:
        self._docker_client = docker_client
        self._toxiproxy_url = toxiproxy_url.rstrip("/")
        self._lock = asyncio.Lock()
        self._active_attack: dict[str, Any] | None = None

    @property
    def active_attack(self) -> dict[str, Any] | None:
        return self._active_attack

    def _get_docker(self) -> docker.DockerClient:
        if self._docker_client is None:
            self._docker_client = docker.from_env()
        return self._docker_client

    def _validate_request(self, attack_type: str, target: str, duration_s: float) -> None:
        if attack_type not in ALLOWED_ATTACK_TYPES:
            raise AttackNotAllowedError(
                f"Attack type '{attack_type}' is not allowed. Allowed: {sorted(ALLOWED_ATTACK_TYPES)}"
            )
        if target not in ALLOWED_TARGETS:
            raise AttackNotAllowedError(
                f"Target '{target}' is not in the allowlist. Allowed: {sorted(ALLOWED_TARGETS)}"
            )
        if duration_s <= 0 or duration_s > MAX_DURATION_S:
            raise AttackNotAllowedError(
                f"Duration must be between 1 and {MAX_DURATION_S} seconds, got {duration_s}"
            )

    def _find_target_container(self, target: str) -> Container:
        if target not in ALLOWED_TARGETS:
            raise AttackNotAllowedError(f"Target '{target}' is not in the allowlist")

        client = self._get_docker()
        containers = client.containers.list(
            all=True,
            filters={
                "label": [
                    f"com.docker.compose.project={COMPOSE_PROJECT}",
                    f"com.docker.compose.service={target}",
                ]
            },
        )
        if not containers:
            raise AttackNotAllowedError(
                f"No container found for service '{target}' in Compose project '{COMPOSE_PROJECT}'"
            )

        container = containers[0]
        labels = container.labels or {}
        if labels.get("com.docker.compose.project") != COMPOSE_PROJECT:
            raise AttackNotAllowedError(
                f"Container '{container.name}' is not in Compose project '{COMPOSE_PROJECT}'"
            )
        if labels.get("chaos.enabled", "").lower() != "true":
            raise AttackNotAllowedError(
                f"Container '{container.name}' is not labelled chaos.enabled=true"
            )
        return container

    async def _add_toxic(self, target: str, attack_type: str) -> None:
        spec = TOXIC_SPECS[attack_type]
        toxic_name = spec["name"]
        async with httpx.AsyncClient(timeout=5.0) as client:
            # Remove any stale toxic with the same name first
            await client.delete(f"{self._toxiproxy_url}/proxies/{target}/toxics/{toxic_name}")
            resp = await client.post(
                f"{self._toxiproxy_url}/proxies/{target}/toxics",
                json=spec,
            )
            resp.raise_for_status()

    async def _remove_toxic(self, target: str, attack_type: str) -> None:
        toxic_name = TOXIC_SPECS[attack_type]["name"]
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.delete(
                f"{self._toxiproxy_url}/proxies/{target}/toxics/{toxic_name}"
            )
            if resp.status_code not in (200, 204, 404):
                resp.raise_for_status()

    async def _apply_fault(self, attack_type: str, target: str) -> Container | None:
        container = await asyncio.to_thread(self._find_target_container, target)
        if attack_type == "kill":
            await asyncio.to_thread(container.kill)
            return container
        if attack_type == "pause":
            await asyncio.to_thread(container.pause)
            return container
        if attack_type in TOXIPROXY_ATTACK_TYPES:
            await self._add_toxic(target, attack_type)
            return container
        raise AttackNotAllowedError(f"Unsupported attack type: {attack_type}")

    async def _revert_fault(
        self, attack_type: str, target: str, container: Container | None
    ) -> None:
        if attack_type == "kill" and container is not None:
            def _start_if_stopped() -> None:
                container.reload()
                if container.status != "running":
                    container.start()

            await asyncio.to_thread(_start_if_stopped)
        elif attack_type == "pause" and container is not None:
            def _unpause_if_paused() -> None:
                container.reload()
                if container.status == "paused":
                    container.unpause()

            await asyncio.to_thread(_unpause_if_paused)
        elif attack_type in TOXIPROXY_ATTACK_TYPES:
            await self._remove_toxic(target, attack_type)

    async def _invoke_callback(self, cb: Callback | None) -> None:
        if cb is None:
            return
        result = cb()
        if asyncio.iscoroutine(result):
            await result

    async def run_attack(
        self,
        attack_type: str,
        target: str,
        duration_s: float = DEFAULT_DURATION_S,
        on_started: Callback | None = None,
        on_stopped: Callback | None = None,
    ) -> dict[str, Any]:
        """Run a single allowlisted attack for duration_s and guarantee revert in finally."""
        self._validate_request(attack_type, target, duration_s)

        if self._lock.locked():
            raise AttackConflictError("Another attack is already in progress")

        async with self._lock:
            container: Container | None = None
            self._active_attack = {
                "type": attack_type,
                "target": target,
                "duration_s": duration_s,
            }
            try:
                container = await self._apply_fault(attack_type, target)
                await self._invoke_callback(on_started)
                await asyncio.sleep(duration_s)
            finally:
                try:
                    await self._revert_fault(attack_type, target, container)
                finally:
                    self._active_attack = None
                    await self._invoke_callback(on_stopped)

            return {
                "type": attack_type,
                "target": target,
                "duration_s": duration_s,
                "reverted": True,
            }

    async def revert_all(self) -> None:
        """Best-effort revert of any active faults on all allowlisted targets."""
        for target in sorted(ALLOWED_TARGETS):
            # 1. Restore container state if paused or stopped
            try:
                container = await asyncio.to_thread(self._find_target_container, target)

                def _restore(c: Container) -> None:
                    c.reload()
                    if c.status == "paused":
                        c.unpause()
                    elif c.status != "running":
                        c.start()

                await asyncio.to_thread(_restore, container)
            except (AttackNotAllowedError, DockerException, NotFound) as exc:
                logger.warning("Skipping container revert for %s: %s", target, exc)

            # 2. Remove any toxics on the Toxiproxy proxy
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(f"{self._toxiproxy_url}/proxies/{target}/toxics")
                    if resp.status_code == 200:
                        for toxic in resp.json():
                            name = toxic.get("name")
                            if name:
                                await client.delete(
                                    f"{self._toxiproxy_url}/proxies/{target}/toxics/{name}"
                                )
            except httpx.HTTPError as exc:
                logger.warning("Skipping Toxiproxy revert for %s: %s", target, exc)
