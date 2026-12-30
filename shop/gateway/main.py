"""Gateway service: entry point for checkout requests."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

ORDERS_URL = os.getenv("ORDERS_URL", "http://orders:8000")

http_client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    global http_client
    http_client = httpx.AsyncClient(timeout=30.0)
    try:
        yield
    finally:
        await http_client.aclose()
        http_client = None


app = FastAPI(title="Shop Gateway", lifespan=lifespan)


class CheckoutRequest(BaseModel):
    item: str = Field(..., min_length=1)
    qty: int = Field(..., gt=0)


def _client() -> httpx.AsyncClient:
    assert http_client is not None
    return http_client


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness check only; never calls dependencies."""
    return {"status": "ok", "service": "gateway"}


@app.get("/probe")
async def probe() -> dict[str, str]:
    """Read-only dependency probe against orders."""
    try:
        resp = await _client().get(f"{ORDERS_URL}/probe", timeout=30.0)
        if resp.status_code != 200:
            raise HTTPException(status_code=503, detail="orders probe failed")
        return {"status": "ok", "service": "gateway"}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"orders unreachable: {exc}") from exc


@app.post("/checkout")
async def checkout(req: CheckoutRequest) -> dict:
    """Forward checkout request to orders service."""
    try:
        resp = await _client().post(
            f"{ORDERS_URL}/orders",
            json={"item": req.item, "qty": req.qty},
            timeout=30.0,
        )
        if resp.status_code != 200:
            raise HTTPException(status_code=503, detail="orders service failed")
        return resp.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"checkout failed: {exc}") from exc
