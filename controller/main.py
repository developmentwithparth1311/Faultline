"""Faultline chaos controller FastAPI application."""

from fastapi import FastAPI

from controller.discovery import discover_topology
from controller.models import Topology

app = FastAPI(title="Faultline Controller")


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness endpoint for the controller."""
    return {"status": "ok"}


@app.get("/api/topology", response_model=Topology)
async def get_topology() -> Topology:
    """Return discovered service nodes and call edges."""
    return discover_topology()
