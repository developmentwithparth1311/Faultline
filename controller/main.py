"""Faultline chaos controller FastAPI application."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect

from controller.attacker import AttackConflictError, AttackEngine, AttackNotAllowedError
from controller.discovery import discover_topology
from controller.llm import LLMClient
from controller.models import (
    ExperimentPlan,
    ExperimentResult,
    RunExperimentRequest,
    Topology,
)
from controller.monitor import ServiceMonitor, compute_prediction_score
from controller.planner import generate_plan
from controller.reporter import generate_report
from controller.store import ExperimentStore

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
    experiment_id = str(uuid.uuid4())
    topology = discover_topology()
    plan = ExperimentPlan(
        type=req.type,
        target=req.target,
        duration_s=req.duration_s,
        hypothesis=req.hypothesis,
        predicted_impact=req.predicted_impact,
    )

    async def _on_started() -> None:
        monitor.start_recording()
        await monitor.broadcast(
            {
                "event": "attack_started",
                "experiment_id": experiment_id,
                "type": req.type,
                "target": req.target,
                "duration_s": req.duration_s,
                "ts": _now_iso(),
            }
        )

    async def _on_stopped() -> None:
        await monitor.broadcast(
            {
                "event": "attack_stopped",
                "experiment_id": experiment_id,
                "type": req.type,
                "target": req.target,
                "ts": _now_iso(),
            }
        )

    try:
        await attack_engine.run_attack(
            attack_type=req.type,
            target=req.target,
            duration_s=req.duration_s,
            on_started=_on_started,
            on_stopped=_on_stopped,
        )
    except AttackNotAllowedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AttackConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    observed_impact, events = monitor.stop_recording(target=req.target)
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
