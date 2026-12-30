"""Faultline chaos controller FastAPI application."""

from fastapi import FastAPI

app = FastAPI(title="Faultline Controller")


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness endpoint for the controller."""
    return {"status": "ok"}
