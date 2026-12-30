"""Orders service: reserves inventory and charges payments, with configurable resilience."""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

INVENTORY_URL = os.getenv("INVENTORY_URL", "http://toxiproxy:9001")
PAYMENTS_URL = os.getenv("PAYMENTS_URL", "http://toxiproxy:9002")

# Default weak timeout (effectively unbounded for 3s latency injection)
WEAK_TIMEOUT_S = 30.0

http_client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    global http_client
    http_client = httpx.AsyncClient(timeout=WEAK_TIMEOUT_S)
    try:
        yield
    finally:
        await http_client.aclose()
        http_client = None


app = FastAPI(title="Shop Orders", lifespan=lifespan)


class ResilienceSetting(BaseModel):
    timeout_ms: int | None = None
    fallback: bool = False


class ResilienceUpdate(BaseModel):
    dependency: Literal["payments", "inventory"]
    timeout_ms: int | None = Field(default=None, gt=0)
    fallback: bool = False


class OrderRequest(BaseModel):
    item: str = Field(..., min_length=1)
    qty: int = Field(..., gt=0)


def _default_resilience() -> dict[str, ResilienceSetting]:
    return {
        "inventory": ResilienceSetting(timeout_ms=None, fallback=False),
        "payments": ResilienceSetting(timeout_ms=None, fallback=False),
    }


resilience_config: dict[str, ResilienceSetting] = _default_resilience()


def _client() -> httpx.AsyncClient:
    assert http_client is not None
    return http_client


def _timeout_for(dependency: str) -> float:
    setting = resilience_config[dependency]
    if setting.timeout_ms is not None:
        return setting.timeout_ms / 1000.0
    return WEAK_TIMEOUT_S


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness check only; never calls dependencies."""
    return {"status": "ok", "service": "orders"}


async def _probe_dependency(name: str, url: str) -> dict[str, str]:
    timeout_s = _timeout_for(name)
    setting = resilience_config[name]
    try:
        resp = await _client().get(f"{url}/probe", timeout=timeout_s)
        if resp.status_code == 200:
            return {"dependency": name, "status": "ok"}
        if setting.fallback:
            return {"dependency": name, "status": "fallback"}
        raise HTTPException(status_code=503, detail=f"{name} probe returned {resp.status_code}")
    except HTTPException:
        raise
    except Exception as exc:
        if setting.fallback:
            return {"dependency": name, "status": "fallback"}
        raise HTTPException(status_code=503, detail=f"{name} probe failed: {exc}") from exc


@app.get("/probe")
async def probe() -> dict:
    """Read-only dependency probe against inventory and payments."""
    results = await asyncio.gather(
        _probe_dependency("inventory", INVENTORY_URL),
        _probe_dependency("payments", PAYMENTS_URL),
    )
    return {"status": "ok", "service": "orders", "dependencies": results}


@app.post("/orders")
async def create_order(req: OrderRequest) -> dict:
    """Reserve stock in inventory, then charge via payments."""
    order_id = str(uuid.uuid4())

    # 1. Reserve inventory
    inv_setting = resilience_config["inventory"]
    inv_timeout = _timeout_for("inventory")
    inventory_status = "reserved"
    try:
        inv_resp = await _client().post(
            f"{INVENTORY_URL}/reserve",
            json={"item": req.item, "qty": req.qty},
            timeout=inv_timeout,
        )
        if inv_resp.status_code != 200:
            if inv_setting.fallback:
                inventory_status = "pending_stock_check"
            else:
                raise HTTPException(status_code=503, detail="inventory reservation failed")
    except HTTPException:
        raise
    except Exception as exc:
        if inv_setting.fallback:
            inventory_status = "pending_stock_check"
        else:
            raise HTTPException(status_code=503, detail=f"inventory error: {exc}") from exc

    # 2. Charge payment (never retry charges to avoid double-charging)
    pay_setting = resilience_config["payments"]
    pay_timeout = _timeout_for("payments")
    payment_status = "charged"
    try:
        pay_resp = await _client().post(
            f"{PAYMENTS_URL}/charge",
            json={"order_id": order_id, "amount": float(req.qty) * 10.0},
            timeout=pay_timeout,
        )
        if pay_resp.status_code != 200:
            if pay_setting.fallback:
                payment_status = "pending"
            else:
                raise HTTPException(status_code=503, detail="payment charge failed")
    except HTTPException:
        raise
    except Exception as exc:
        if pay_setting.fallback:
            payment_status = "pending"
        else:
            raise HTTPException(status_code=503, detail=f"payment error: {exc}") from exc

    if payment_status == "pending":
        overall_status = "pending"
    elif inventory_status == "pending_stock_check":
        overall_status = "pending_stock_check"
    else:
        overall_status = "confirmed"

    return {
        "order_id": order_id,
        "item": req.item,
        "qty": req.qty,
        "status": overall_status,
        "inventory": inventory_status,
        "payment": payment_status,
    }


@app.get("/admin/resilience")
async def get_resilience() -> dict[str, dict]:
    """Return current resilience configuration."""
    return {k: v.model_dump() for k, v in resilience_config.items()}


@app.post("/admin/resilience")
async def set_resilience(update: ResilienceUpdate) -> dict[str, dict]:
    """Enable or update timeout and fallback behaviour for a downstream dependency."""
    resilience_config[update.dependency] = ResilienceSetting(
        timeout_ms=update.timeout_ms,
        fallback=update.fallback,
    )
    return {k: v.model_dump() for k, v in resilience_config.items()}


@app.post("/admin/reset")
async def reset_resilience() -> dict[str, dict]:
    """Restore orders to its initial weak state (no timeout, no fallback)."""
    global resilience_config
    resilience_config = _default_resilience()
    return {k: v.model_dump() for k, v in resilience_config.items()}
