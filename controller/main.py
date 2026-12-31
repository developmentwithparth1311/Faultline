"""Faultline chaos controller FastAPI application."""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import docker
import httpx
from docker.errors import DockerException
from fastapi import Body, FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from controller.attacker import (
    ALLOWED_TARGETS,
    COMPOSE_PROJECT,
    AttackConflictError,
    AttackEngine,
    AttackNotAllowedError,
)
from controller.discovery import discover_topology, parse_compose_yaml
from controller.duel import DuelConflictError, DuelOrchestrator
from controller.llm import LLMClient
from controller.models import (
    AnalyzeComposeRequest,
    AuditResult,
    ComposeAnalysisResult,
    DuelStartRequest,
    DuelState,
    ExperimentPlan,
    ExperimentResult,
    FixConfig,
    FixVerificationResult,
    GradeLetter,
    PlanRequest,
    RunExperimentRequest,
    Scorecard,
    ServiceInspect,
    SREStatus,
    Topology,
    TrafficStartRequest,
    TrafficStatus,
)
from controller.monitor import ServiceMonitor, compute_prediction_score
from controller.planner import analyze_compose_risks, generate_plan
from controller.reporter import build_postmortem_markdown, generate_report
from controller.sre import SRETracker
from controller.store import ExperimentStore
from controller.traffic import TrafficGenerator

ORDERS_ADMIN_URL = os.getenv("ORDERS_ADMIN_URL", "http://localhost:8101")

attack_engine = AttackEngine()
monitor = ServiceMonitor()
store = ExperimentStore()
sre_tracker = SRETracker()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def emit_war_room(
    severity: str,
    actor: str,
    message: str,
    mttr_s: float | None = None,
) -> None:
    """Broadcast a structured War Room incident feed event over WebSocket."""
    await monitor.broadcast(
        {
            "event": "war_room_event",
            "severity": severity,
            "actor": actor,
            "message": message,
            "mttr_s": mttr_s,
            "ts": _now_iso(),
        }
    )


async def _on_traffic_outcome(outcome: str, latency_ms: int) -> None:
    failed = outcome == "failed"
    sre = sre_tracker.record_sample(failed=failed)
    await monitor.broadcast({"event": "sre_update", **sre.model_dump(), "ts": _now_iso()})
    if failed and sre_tracker.mark_incident_start():
        await emit_war_room(
            severity="alert",
            actor="SRE-Monitor",
            message=(
                f"P1 ALERT: Checkout failed ({latency_ms}ms) — 99.9% SLA burning at "
                f"{sre.burn_rate:.0f}x!"
            ),
        )


traffic_generator = TrafficGenerator(
    broadcast=monitor.broadcast,
    on_outcome=_on_traffic_outcome,
)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Revert leftover faults and start background monitor on startup; clean up on shutdown."""
    await attack_engine.revert_all()
    await monitor.start()
    try:
        yield
    finally:
        await duel_orchestrator.stop()
        await traffic_generator.stop()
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
        await emit_war_room(
            severity="action",
            actor="Red-Team",
            message=f"Injected {plan.type} fault on {plan.target} for {plan.duration_s}s.",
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
    timeline = monitor.get_recorded_timeline()
    recovered = await monitor.wait_for_recovery(timeout_s=20.0)
    prediction_score = compute_prediction_score(plan.predicted_impact, observed_impact)

    # Update SRE tracker when an attack degrades upstream services even if traffic is off
    if observed_impact:
        sre = sre_tracker.record_sample(failed=True)
        await monitor.broadcast({"event": "sre_update", **sre.model_dump(), "ts": _now_iso()})
        if sre_tracker.mark_incident_start():
            await emit_war_room(
                severity="alert",
                actor="SRE-Monitor",
                message=(
                    f"P1 ALERT: Cascading degradation on {', '.join(observed_impact)} — "
                    f"99.9% SLA burning at {sre.burn_rate:.0f}x!"
                ),
            )
    else:
        sre = sre_tracker.record_sample(failed=False)
        await monitor.broadcast({"event": "sre_update", **sre.model_dump(), "ts": _now_iso()})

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
        timeline=timeline,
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
    await emit_war_room(
        severity="info",
        actor="Faultline-AI",
        message=(
            f"Report ready ({round(prediction_score * 100)}% prediction accuracy): "
            f"{report.summary}"
        ),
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


def _inspect_container_sync(service: str) -> ServiceInspect:
    """Read live Docker container status, CPU %, memory MB, uptime, and last 25 log lines."""
    topology = discover_topology()
    known_services = {node.id for node in topology.nodes} | {"toxiproxy"}
    if service not in known_services:
        raise HTTPException(status_code=404, detail=f"Unknown service '{service}'")

    try:
        client = docker.from_env()
        containers = client.containers.list(
            all=True,
            filters={
                "label": [
                    f"com.docker.compose.project={COMPOSE_PROJECT}",
                    f"com.docker.compose.service={service}",
                ]
            },
        )
        if not containers:
            return ServiceInspect(
                service=service,
                status="not_found",
                error=f"No container found for service '{service}'",
            )

        container = containers[0]
        container.reload()
        status = str(container.status or "unknown")

        # Uptime from State.StartedAt
        uptime_s = 0
        state_info = (container.attrs or {}).get("State") or {}
        started_at = state_info.get("StartedAt")
        if status == "running" and isinstance(started_at, str) and not started_at.startswith("0001-"):
            try:
                # Trim sub-microsecond nanoseconds for Python 3.11 fromisoformat
                clean_ts = started_at.replace("Z", "+00:00")
                if "." in clean_ts:
                    prefix, rest = clean_ts.split(".", 1)
                    tz_idx = max(rest.find("+"), rest.find("-"))
                    if tz_idx != -1:
                        frac = rest[:tz_idx][:6]
                        tz = rest[tz_idx:]
                        clean_ts = f"{prefix}.{frac}{tz}"
                dt = datetime.fromisoformat(clean_ts)
                uptime_s = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
            except ValueError:
                uptime_s = 0

        # Logs (available even if stopped/exited)
        logs: list[str] = []
        try:
            raw_logs = container.logs(tail=25, timestamps=True)
            decoded = raw_logs.decode("utf-8", errors="replace") if isinstance(raw_logs, bytes) else str(raw_logs)
            logs = [line for line in decoded.splitlines() if line.strip()][-25:]
        except Exception:
            logs = []

        cpu_percent = 0.0
        memory_mb = 0.0
        memory_limit_mb = 0.0

        if status == "running":
            try:
                stats = container.stats(stream=False)
                cpu_stats = stats.get("cpu_stats") or {}
                precpu_stats = stats.get("precpu_stats") or {}
                cpu_delta = (cpu_stats.get("cpu_usage") or {}).get("total_usage", 0) - (
                    precpu_stats.get("cpu_usage") or {}
                ).get("total_usage", 0)
                sys_delta = cpu_stats.get("system_cpu_usage", 0) - precpu_stats.get(
                    "system_cpu_usage", 0
                )
                online_cpus = cpu_stats.get("online_cpus") or len(
                    (cpu_stats.get("cpu_usage") or {}).get("percpu_usage") or []
                ) or 1
                if sys_delta > 0 and cpu_delta >= 0:
                    cpu_percent = round((cpu_delta / sys_delta) * online_cpus * 100.0, 2)

                mem_stats = stats.get("memory_stats") or {}
                usage = mem_stats.get("usage", 0) or 0
                cache = (mem_stats.get("stats") or {}).get("inactive_file", 0) or 0
                limit = mem_stats.get("limit", 0) or 0
                memory_mb = round(max(0, usage - cache) / (1024 * 1024), 2)
                memory_limit_mb = round(limit / (1024 * 1024), 2)
            except Exception as exc:
                return ServiceInspect(
                    service=service,
                    status=status,
                    uptime_s=uptime_s,
                    logs=logs,
                    error=f"Stats temporarily unavailable: {exc}",
                )

        return ServiceInspect(
            service=service,
            status=status,
            cpu_percent=cpu_percent,
            memory_mb=memory_mb,
            memory_limit_mb=memory_limit_mb,
            uptime_s=uptime_s,
            logs=logs,
        )
    except HTTPException:
        raise
    except DockerException as exc:
        return ServiceInspect(
            service=service,
            status="unavailable",
            error=f"Docker unavailable: {exc}",
        )


@app.get("/api/services/{service}/inspect", response_model=ServiceInspect)
async def inspect_service(service: str) -> ServiceInspect:
    """Return live Docker container metrics and recent logs for a shop service (read-only)."""
    return await asyncio.to_thread(_inspect_container_sync, service)


@app.post("/api/analyze-compose", response_model=ComposeAnalysisResult)
async def analyze_compose(req: AnalyzeComposeRequest) -> ComposeAnalysisResult:
    """Parse an arbitrary docker-compose.yml and predict its top 3 failure risks (read-only)."""
    try:
        topology = parse_compose_yaml(req.yaml_content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await analyze_compose_risks(topology, llm_client=LLMClient())


@app.post("/api/plan", response_model=ExperimentPlan)
async def create_plan(
    req: PlanRequest | None = Body(default=None),
) -> ExperimentPlan:
    """Ask the AI planner (with rule-based fallback) to suggest an experiment."""
    topology = discover_topology()
    plan = await generate_plan(
        topology=topology,
        probe_states=monitor.states,
        llm_client=LLMClient(),
        prompt=req.prompt if req else None,
    )
    await emit_war_room(
        severity="info",
        actor="Faultline-AI",
        message=f"Planned {plan.type} on {plan.target} ({plan.duration_s}s): {plan.hypothesis}",
    )
    return plan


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


@app.get("/api/experiments/{experiment_id}/postmortem")
async def export_postmortem(experiment_id: str) -> Response:
    """Download a formatted Markdown post-mortem report for an experiment."""
    result = store.get_experiment(experiment_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    verification = store.get_verification(experiment_id)
    markdown = build_postmortem_markdown(result, verification=verification)
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="postmortem-{experiment_id}.md"'
        },
    )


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
            updated_resilience = resp.json()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to apply fix on orders: {exc}") from exc

    await monitor.broadcast(
        {
            "event": "resilience_updated",
            "resilience": updated_resilience,
            "ts": _now_iso(),
        }
    )
    await emit_war_room(
        severity="action",
        actor="Blue-Team",
        message=(
            f"Deployed resilience switch on orders ({fix.dependency}: "
            f"timeout={fix.timeout_ms}ms, fallback={fix.fallback}). Running verification..."
        ),
    )

    # After applying the fix, expected cascading impact is empty
    verify_plan = before.plan.model_copy(update={"predicted_impact": []})
    after = await _execute_experiment(verify_plan)

    improved = len(after.observed_impact) < len(before.observed_impact) or (
        len(after.observed_impact) == 0 and after.recovered
    )
    if improved:
        mttr_s = sre_tracker.mark_incident_resolved()
        sre = sre_tracker.status()
        await monitor.broadcast({"event": "sre_update", **sre.model_dump(), "ts": _now_iso()})
        await emit_war_room(
            severity="resolved",
            actor="Blue-Team",
            message=(
                f"Incident resolved! {fix.dependency} fallback held under {before.plan.type} "
                f"with {len(after.observed_impact)} impacted service(s)."
            ),
            mttr_s=mttr_s,
        )
    before_desc = ", ".join(before.observed_impact) if before.observed_impact else "none"
    after_desc = ", ".join(after.observed_impact) if after.observed_impact else "none"
    summary = (
        f"Applied {fix.dependency} fix (timeout={fix.timeout_ms}ms, fallback={fix.fallback}). "
        f"Before: impacted [{before_desc}]. After: impacted [{after_desc}]."
    )

    verification = FixVerificationResult(
        fix_applied=fix,
        before=before,
        after=after,
        improved=improved,
        summary=summary,
    )
    store.save_verification(experiment_id, verification)
    return verification


async def _fetch_resilience_state() -> dict[str, dict]:
    """Query orders /admin/resilience and return per-dependency resilience settings."""
    default_state = {
        "inventory": {"timeout_ms": None, "fallback": False},
        "payments": {"timeout_ms": None, "fallback": False},
    }
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{ORDERS_ADMIN_URL}/admin/resilience")
            if resp.status_code != 200:
                return default_state
            data = resp.json()
            if isinstance(data, dict):
                return data
            return default_state
    except Exception:
        return default_state


async def _fetch_hardened_dependencies() -> list[str]:
    """Query orders /admin/resilience to find dependencies with timeout + fallback enabled."""
    data = await _fetch_resilience_state()
    hardened: list[str] = []
    for dep in sorted(ALLOWED_TARGETS):
        cfg = data.get(dep) or {}
        if cfg.get("fallback") is True and cfg.get("timeout_ms") is not None:
            hardened.append(dep)
    return hardened


@app.get("/api/resilience/state")
async def get_resilience_state() -> dict[str, dict]:
    """Return current timeout/fallback resilience settings for downstream dependencies."""
    return await _fetch_resilience_state()


def compute_scorecard(
    experiments: list[ExperimentResult],
    hardened_dependencies: list[str],
) -> Scorecard:
    """Compute deterministic resilience grade (F to A+) from experiment history and fixes."""
    total = len(experiments)
    if total == 0:
        avg_pred = 0.0
        recovery_rate = 1.0
    else:
        avg_pred = round(sum(e.prediction_score for e in experiments) / total, 4)
        recovery_rate = round(sum(1 for e in experiments if e.recovered) / total, 4)

    # experiments are ordered newest-first from store.list_experiments()
    latest_by_target: dict[str, ExperimentResult] = {}
    for exp in experiments:
        if exp.plan.target not in latest_by_target:
            latest_by_target[exp.plan.target] = exp

    hardened_set = set(hardened_dependencies)

    def _is_verified_clean(target: str) -> bool:
        latest = latest_by_target.get(target)
        return (
            target in hardened_set
            and latest is not None
            and len(latest.observed_impact) == 0
            and latest.recovered
        )

    all_targets = sorted(ALLOWED_TARGETS)
    grade: GradeLetter
    if all(_is_verified_clean(t) for t in all_targets):
        grade = "A+" if avg_pred >= 0.7 else "A"
    elif all(t in hardened_set for t in all_targets):
        grade = "A"
    elif len(hardened_set) >= 1:
        grade = "B"
    elif total == 0:
        grade = "C"
    elif recovery_rate < 0.5:
        grade = "F"
    else:
        grade = "D"

    return Scorecard(
        grade=grade,
        avg_prediction_score=avg_pred,
        recovery_rate=recovery_rate,
        total_experiments=total,
        hardened_dependencies=sorted(hardened_set),
    )


@app.get("/api/sre/status", response_model=SREStatus)
async def get_sre_status() -> SREStatus:
    """Return rolling 60s Google SRE error budget burn rate and MTTR status."""
    return sre_tracker.status()


@app.get("/api/scorecard", response_model=Scorecard)
async def get_scorecard() -> Scorecard:
    """Return the overall resilience grade and prediction accuracy scorecard."""
    experiments = store.list_experiments(limit=50)
    hardened = await _fetch_hardened_dependencies()
    return compute_scorecard(experiments, hardened)


@app.post("/api/audit", response_model=AuditResult)
async def run_full_audit() -> AuditResult:
    """Sequentially test all chaos-enabled targets and return an updated scorecard."""
    audit_id = str(uuid.uuid4())
    audit_plans = [
        ExperimentPlan(
            type="latency",
            target="payments",
            duration_s=10,
            hypothesis="Audit: slow payments will degrade orders and gateway unless hardened.",
            predicted_impact=["orders", "gateway"],
            source="fallback",
        ),
        ExperimentPlan(
            type="latency",
            target="inventory",
            duration_s=10,
            hypothesis="Audit: slow inventory will degrade orders and gateway unless hardened.",
            predicted_impact=["orders", "gateway"],
            source="fallback",
        ),
    ]

    results: list[ExperimentResult] = []
    total_steps = len(audit_plans)
    for idx, plan in enumerate(audit_plans, start=1):
        await monitor.broadcast(
            {
                "event": "audit_progress",
                "audit_id": audit_id,
                "step": idx,
                "total_steps": total_steps,
                "target": plan.target,
                "status": "running",
                "ts": _now_iso(),
            }
        )
        res = await _execute_experiment(plan)
        results.append(res)

    await monitor.broadcast(
        {
            "event": "audit_progress",
            "audit_id": audit_id,
            "step": total_steps,
            "total_steps": total_steps,
            "target": audit_plans[-1].target,
            "status": "completed",
            "ts": _now_iso(),
        }
    )

    hardened = await _fetch_hardened_dependencies()
    scorecard = compute_scorecard(store.list_experiments(limit=50), hardened)
    return AuditResult(
        audit_id=audit_id,
        experiment_ids=[r.id for r in results],
        results=results,
        scorecard=scorecard,
    )


@app.post("/api/traffic/start", response_model=TrafficStatus)
async def start_traffic(
    req: TrafficStartRequest | None = Body(default=None),
) -> TrafficStatus:
    """Start live background checkout traffic against the shop gateway."""
    cfg = req or TrafficStartRequest()
    return await traffic_generator.start(
        interval_ms=cfg.interval_ms,
        order_value_usd=cfg.order_value_usd,
    )


@app.post("/api/traffic/stop", response_model=TrafficStatus)
async def stop_traffic() -> TrafficStatus:
    """Stop live background checkout traffic."""
    return await traffic_generator.stop()


@app.get("/api/traffic/status", response_model=TrafficStatus)
async def get_traffic_status() -> TrafficStatus:
    """Return live checkout traffic status and revenue-at-risk counters."""
    return traffic_generator.status()


@app.post("/api/reset")
async def reset_system() -> dict:
    """Revert all active faults, stop any duel, reset orders resilience, SRE window, and traffic."""
    await duel_orchestrator.stop()
    await attack_engine.revert_all()
    traffic_status = traffic_generator.reset_counters()
    sre_status = sre_tracker.reset()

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

    await monitor.broadcast(
        {
            "event": "resilience_updated",
            "resilience": resilience_state,
            "ts": _now_iso(),
        }
    )
    await monitor.broadcast({"event": "sre_update", **sre_status.model_dump(), "ts": _now_iso()})
    await monitor.broadcast({"event": "reset", "ts": _now_iso()})
    return {
        "status": "reset",
        "resilience": resilience_state,
        "traffic": traffic_status.model_dump(),
        "sre": sre_status.model_dump(),
    }


async def _apply_resilience_fix(fix: FixConfig) -> dict:
    """Apply a resilience switch on orders and broadcast resilience_updated."""
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(
            f"{ORDERS_ADMIN_URL}/admin/resilience",
            json=fix.model_dump(),
        )
        resp.raise_for_status()
        updated = resp.json()
    await monitor.broadcast(
        {
            "event": "resilience_updated",
            "resilience": updated,
            "ts": _now_iso(),
        }
    )
    return updated


duel_orchestrator = DuelOrchestrator(
    execute_experiment=_execute_experiment,
    apply_fix=_apply_resilience_fix,
    get_hardened=_fetch_hardened_dependencies,
    get_scorecard=get_scorecard,
    get_topology=discover_topology,
    broadcast=monitor.broadcast,
    emit_war_room=emit_war_room,
    mark_resolved=sre_tracker.mark_incident_resolved,
    revert_all=attack_engine.revert_all,
    is_attack_locked=lambda: attack_engine.active_attack is not None,
)


@app.post("/api/duel/start", response_model=DuelState)
async def start_duel(
    req: DuelStartRequest | None = Body(default=None),
) -> DuelState:
    """Start an autonomous multi-round Red Team vs. Blue Team duel."""
    cfg = req or DuelStartRequest()
    try:
        return await duel_orchestrator.start(
            rounds=cfg.rounds,
            round_duration_s=cfg.round_duration_s,
        )
    except DuelConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/duel/stop")
async def stop_duel() -> dict:
    """Safely abort an active duel and revert any active faults."""
    state = await duel_orchestrator.stop()
    if state is None:
        return {"status": "idle"}
    return state.model_dump()


@app.get("/api/duel/{duel_id}", response_model=DuelState)
async def get_duel(duel_id: str) -> DuelState:
    """Retrieve the current or final state of a duel by ID."""
    state = duel_orchestrator.get_duel(duel_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Duel not found")
    return state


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
