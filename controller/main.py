"""Faultline chaos controller FastAPI application."""

import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from controller.attacker import (
    ALLOWED_TARGETS,
    AttackConflictError,
    AttackEngine,
    AttackNotAllowedError,
)
from controller.discovery import discover_topology
from controller.llm import LLMClient
from controller.models import (
    ExperimentPlan,
    ExperimentResult,
    FixConfig,
    FixVerificationResult,
    RunExperimentRequest,
    Topology,
)
from controller.monitor import ServiceMonitor, compute_prediction_score
from controller.planner import generate_plan
from controller.reporter import generate_report
from controller.store import ExperimentStore

ORDERS_ADMIN_URL = os.getenv("ORDERS_ADMIN_URL", "http://localhost:8101")

attack_engine = AttackEngine()
monitor = ServiceMonitor()
store = ExperimentStore()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Revert leftover faults and start background monitor on startup; clean up on shutdown."""
    await attack_engine.revert_all()
    await monitor.start()
    try:
        yield
    finally:
        await monitor.stop()
        await attack_engine.revert_all()


app = FastAPI(title="Faultline Controller", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def _execute_experiment(plan: ExperimentPlan) -> ExperimentResult:
    """Run an experiment plan, observe live impact, generate a report, and persist it."""
    experiment_id = str(uuid.uuid4())
    topology = discover_topology()

    async def _on_started() -> None:
        monitor.start_recording()
        await monitor.broadcast(
            {
                "event": "attack_started",
                "experiment_id": experiment_id,
                "type": plan.type,
                "target": plan.target,
                "duration_s": plan.duration_s,
                "ts": _now_iso(),
            }
        )

    async def _on_stopped() -> None:
        await monitor.broadcast(
            {
                "event": "attack_stopped",
                "experiment_id": experiment_id,
                "type": plan.type,
                "target": plan.target,
                "ts": _now_iso(),
            }
        )

    try:
        await attack_engine.run_attack(
            attack_type=plan.type,
            target=plan.target,
            duration_s=plan.duration_s,
            on_started=_on_started,
            on_stopped=_on_stopped,
        )
    except AttackNotAllowedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AttackConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    observed_impact, events = monitor.stop_recording(target=plan.target)
    recovered = await monitor.wait_for_recovery(timeout_s=20.0)
    prediction_score = compute_prediction_score(plan.predicted_impact, observed_impact)

    report = await generate_report(
        topology=topology,
        plan=plan,
        observed_impact=observed_impact,
        prediction_score=prediction_score,
        recovered=recovered,
        probe_events=events,
        llm_client=LLMClient(),
    )

    result = ExperimentResult(
        id=experiment_id,
        plan=plan,
        observed_impact=observed_impact,
        prediction_score=prediction_score,
        recovered=recovered,
        report=report,
        created_at=_now_iso(),
    )
    stored = store.save_experiment(result)

    await monitor.broadcast(
        {
            "event": "report_ready",
            "experiment_id": stored.id,
            "ts": _now_iso(),
        }
    )
    return stored


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness endpoint for the controller."""
    return {"status": "ok"}


@app.get("/api/topology", response_model=Topology)
async def get_topology() -> Topology:
    """Return discovered service nodes and call edges."""
    return discover_topology()


@app.post("/api/plan", response_model=ExperimentPlan)
async def create_plan() -> ExperimentPlan:
    """Ask the AI planner (with rule-based fallback) to suggest an experiment."""
    topology = discover_topology()
    return await generate_plan(
        topology=topology,
        probe_states=monitor.states,
        llm_client=LLMClient(),
    )


@app.post("/api/experiments", response_model=ExperimentResult)
async def run_experiment(req: RunExperimentRequest) -> ExperimentResult:
    """Run an allowlisted chaos experiment, record impact, generate report, and persist."""
    plan = ExperimentPlan(
        type=req.type,
        target=req.target,
        duration_s=req.duration_s,
        hypothesis=req.hypothesis,
        predicted_impact=req.predicted_impact,
    )
    return await _execute_experiment(plan)


@app.get("/api/experiments", response_model=list[ExperimentResult])
async def list_experiments() -> list[ExperimentResult]:
    """List recent saved experiments."""
    return store.list_experiments()


@app.get("/api/experiments/{experiment_id}", response_model=ExperimentResult)
async def get_experiment(experiment_id: str) -> ExperimentResult:
    """Retrieve a single experiment result and report by ID."""
    result = store.get_experiment(experiment_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return result


@app.post("/api/experiments/{experiment_id}/fix", response_model=FixVerificationResult)
async def apply_fix_and_rerun(experiment_id: str) -> FixVerificationResult:
    """Apply the recommended resilience fix on orders and rerun the same experiment plan."""
    before = store.get_experiment(experiment_id)
    if before is None:
        raise HTTPException(status_code=404, detail="Experiment not found")

    fix = before.report.fix
    if fix is None:
        if before.plan.target not in ALLOWED_TARGETS:
            raise HTTPException(status_code=400, detail="Experiment target is not fixable")
        fix = FixConfig(dependency=before.plan.target, timeout_ms=800, fallback=True)

    if fix.dependency not in ALLOWED_TARGETS:
        raise HTTPException(status_code=400, detail=f"Disallowed fix dependency: {fix.dependency}")

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                f"{ORDERS_ADMIN_URL}/admin/resilience",
                json=fix.model_dump(),
            )
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to apply fix on orders: {exc}") from exc

    after = await _execute_experiment(before.plan)

    improved = len(after.observed_impact) < len(before.observed_impact) or (
        len(after.observed_impact) == 0 and after.recovered
    )
    before_desc = ", ".join(before.observed_impact) if before.observed_impact else "none"
    after_desc = ", ".join(after.observed_impact) if after.observed_impact else "none"
    summary = (
        f"Applied {fix.dependency} fix (timeout={fix.timeout_ms}ms, fallback={fix.fallback}). "
        f"Before: impacted [{before_desc}]. After: impacted [{after_desc}]."
    )

    return FixVerificationResult(
        fix_applied=fix,
        before=before,
        after=after,
        improved=improved,
        summary=summary,
    )


@app.post("/api/reset")
async def reset_system() -> dict:
    """Revert all active faults and reset orders resilience switches to weak state."""
    await attack_engine.revert_all()

    resilience_state: dict = {}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(f"{ORDERS_ADMIN_URL}/admin/reset")
            resp.raise_for_status()
            resilience_state = resp.json()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"Failed to reset orders resilience: {exc}"
        ) from exc

    await monitor.broadcast({"event": "reset", "ts": _now_iso()})
    return {"status": "reset", "resilience": resilience_state}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Stream live service status and experiment lifecycle events."""
    await monitor.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        monitor.disconnect(websocket)
    except Exception:
        monitor.disconnect(websocket)
