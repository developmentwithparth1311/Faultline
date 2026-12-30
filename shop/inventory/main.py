"""Inventory service: manages item stock in Redis."""

import os

import redis
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
DEFAULT_STOCK = 1000

app = FastAPI(title="Shop Inventory")

redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    decode_responses=True,
    socket_connect_timeout=2,
    socket_timeout=2,
)


class ReserveRequest(BaseModel):
    item: str = Field(..., min_length=1)
    qty: int = Field(..., gt=0)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness check only; never calls dependencies."""
    return {"status": "ok", "service": "inventory"}


@app.get("/probe")
async def probe() -> dict[str, str]:
    """Read-only dependency probe against Redis."""
    try:
        if not redis_client.ping():
            raise HTTPException(status_code=503, detail="redis ping returned false")
        return {"status": "ok", "service": "inventory"}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"redis unreachable: {exc}") from exc


@app.post("/reserve")
async def reserve(req: ReserveRequest) -> dict:
    """Reserve stock for an item in Redis."""
    key = f"stock:{req.item}"
    try:
        redis_client.setnx(key, DEFAULT_STOCK)
        remaining = redis_client.decrby(key, req.qty)
        if remaining < 0:
            redis_client.incrby(key, req.qty)
            raise HTTPException(status_code=409, detail=f"insufficient stock for {req.item}")
        return {
            "reserved": True,
            "item": req.item,
            "qty": req.qty,
            "remaining": int(remaining),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"redis error: {exc}") from exc
