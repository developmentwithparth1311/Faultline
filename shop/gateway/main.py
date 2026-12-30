"""Gateway service: entry point for checkout requests."""

import os

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

ORDERS_URL = os.getenv("ORDERS_URL", "http://orders:8000")

app = FastAPI(title="Shop Gateway")


class CheckoutRequest(BaseModel):
    item: str = Field(..., min_length=1)
    qty: int = Field(..., gt=0)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness check only; never calls dependencies."""
    return {"status": "ok", "service": "gateway"}


@app.get("/probe")
async def probe() -> dict[str, str]:
    """Read-only dependency probe against orders."""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(f"{ORDERS_URL}/probe")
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
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{ORDERS_URL}/orders",
                json={"item": req.item, "qty": req.qty},
            )
        if resp.status_code != 200:
            raise HTTPException(status_code=503, detail="orders service failed")
        return resp.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"checkout failed: {exc}") from exc
