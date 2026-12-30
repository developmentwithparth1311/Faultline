"""Payments service: simulates order charging."""

import uuid

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Shop Payments")


class ChargeRequest(BaseModel):
    order_id: str = Field(..., min_length=1)
    amount: float = Field(..., gt=0)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness check only; never calls dependencies."""
    return {"status": "ok", "service": "payments"}


@app.get("/probe")
async def probe() -> dict[str, str]:
    """Read-only probe (payments has no downstream dependencies)."""
    return {"status": "ok", "service": "payments"}


@app.post("/charge")
async def charge(req: ChargeRequest) -> dict:
    """Simulate a payment charge."""
    return {
        "charged": True,
        "order_id": req.order_id,
        "amount": req.amount,
        "transaction_id": str(uuid.uuid4()),
    }
