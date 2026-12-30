"""Faultline chaos controller FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from controller.attacker import AttackEngine
from controller.discovery import discover_topology
from controller.models import Topology

attack_engine = AttackEngine()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Revert any leftover faults on controller startup and shutdown."""
    await attack_engine.revert_all()
    try:
        yield
    finally:
        await attack_engine.revert_all()


app = FastAPI(title="Faultline Controller", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness endpoint for the controller."""
    return {"status": "ok"}


@app.get("/api/topology", response_model=Topology)
async def get_topology() -> Topology:
    """Return discovered service nodes and call edges."""
    return discover_topology()
