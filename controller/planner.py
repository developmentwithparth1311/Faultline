"""AI and rule-based chaos experiment planner."""

import json
import logging
import re
from typing import Any

from pydantic import ValidationError

from controller.attacker import (
    ALLOWED_ATTACK_TYPES,
    ALLOWED_TARGETS,
    DEFAULT_DURATION_S,
    MAX_DURATION_S,
)
from controller.llm import LLMClient
from controller.models import (
    ArchitectureRisk,
    ComposeAnalysisResult,
    ExperimentPlan,
    RiskSeverity,
    ServiceStatus,
    Topology,
)

logger = logging.getLogger(__name__)

SERVICE_DESCRIPTIONS: dict[str, str] = {
    "gateway": "Public checkout entry point; forwards POST /checkout to orders.",
    "orders": "Orchestrates checkout by reserving stock in inventory and charging via payments; initially has no timeouts or fallbacks.",
    "inventory": "Manages item stock levels stored in Redis.",
    "payments": "Simulates payment charging for orders.",
    "redis": "In-memory datastore backing inventory stock.",
}

PLANNER_SYSTEM_PROMPT = (
    "You are a chaos engineering planner. Given a microservice topology, service descriptions, "
    "and current probe states, suggest ONE focused chaos experiment to uncover resilience weaknesses. "
    "Respond with a single JSON object matching this exact schema: "
    '{"type": "latency"|"jitter"|"reset_peer"|"bandwidth"|"kill"|"pause", "target": "payments"|"inventory", '
    '"duration_s": 15, "hypothesis": "short prediction", "predicted_impact": ["orders", "gateway"]}. '
    "Rules: target MUST be one of [\"payments\", \"inventory\"]; type MUST be one of "
    "[\"latency\", \"jitter\", \"reset_peer\", \"bandwidth\", \"kill\", \"pause\"]; "
    "duration_s MUST be an integer between 1 and 30; "
    "predicted_impact MUST list only upstream services that will degrade (exclude the target itself)."
)


def rule_based_plan(
    topology: Topology,
    probe_states: dict[str, ServiceStatus] | None = None,
    prompt: str | None = None,
) -> ExperimentPlan:
    """Deterministic fallback plan when the LLM is unavailable, slow, or invalid."""
    node_ids = {node.id for node in topology.nodes}
    text = (prompt or "").strip().lower()

    # Determine target from prompt keywords, defaulting to payments
    inventory_keywords = ("inventory", "stock", "redis", "warehouse", "catalog")
    payment_keywords = ("payment", "payments", "charge", "billing", "card")
    if any(kw in text for kw in inventory_keywords) and "inventory" in node_ids:
        target = "inventory"
    elif any(kw in text for kw in payment_keywords) and "payments" in node_ids:
        target = "payments"
    else:
        target = "payments" if "payments" in node_ids else "inventory"

    # Determine fault type from prompt keywords using word boundaries, defaulting to latency
    if re.search(r"\b(kill|crash|down|outage|stop|terminate|dead)\b", text):
        attack_type = "kill"
    elif re.search(r"\b(pause|freeze|stall|suspend)\b", text):
        attack_type = "pause"
    elif re.search(r"\b(reset|rst|drop|disconnect)\b", text):
        attack_type = "reset_peer"
    elif re.search(r"\b(bandwidth|throttle|rate|packet)\b", text):
        attack_type = "bandwidth"
    elif re.search(r"\b(jitter|unstable|flaky|spike)\b", text):
        attack_type = "jitter"
    else:
        attack_type = "latency"

    # Compute upstream callers of target from topology edges
    predicted: list[str] = []
    frontier = {target}
    visited = {target}
    while frontier:
        next_frontier: set[str] = set()
        for edge in topology.edges:
            if edge.target in frontier and edge.source not in visited:
                visited.add(edge.source)
                predicted.append(edge.source)
                next_frontier.add(edge.source)
        frontier = next_frontier

    if not predicted:
        predicted = ["orders", "gateway"]

    action_phrase = {
        "latency": f"If {target} is slow, checkout will hang",
        "jitter": f"If {target} experiences erratic jitter, checkout latency will spike",
        "reset_peer": f"If {target} resets TCP connections, checkout requests will fail",
        "bandwidth": f"If {target} is bandwidth-throttled, checkout responses will stall",
        "kill": f"If {target} crashes, checkout requests will fail",
        "pause": f"If {target} freezes, checkout requests will stall",
    }[attack_type]
    hypothesis = f"{action_phrase} because orders has no timeout or fallback."

    return ExperimentPlan(
        type=attack_type,
        target=target,
        duration_s=DEFAULT_DURATION_S,
        hypothesis=hypothesis,
        predicted_impact=predicted,
        source="fallback",
    )


def _validate_llm_plan(raw: dict[str, Any], topology: Topology) -> ExperimentPlan:
    plan = ExperimentPlan.model_validate(raw)

    if plan.type not in ALLOWED_ATTACK_TYPES:
        raise ValueError(f"Disallowed attack type from LLM: {plan.type}")
    if plan.target not in ALLOWED_TARGETS:
        raise ValueError(f"Disallowed target from LLM: {plan.target}")
    if not (1 <= plan.duration_s <= MAX_DURATION_S):
        raise ValueError(f"Disallowed duration_s from LLM: {plan.duration_s}")
    if not plan.hypothesis.strip():
        raise ValueError("LLM plan hypothesis must not be empty")

    valid_services = {node.id for node in topology.nodes}
    cleaned_impact: list[str] = []
    for svc in plan.predicted_impact:
        if svc not in valid_services:
            raise ValueError(f"Unknown service in predicted_impact: {svc}")
        if svc != plan.target and svc not in cleaned_impact:
            cleaned_impact.append(svc)

    return plan.model_copy(
        update={
            "predicted_impact": cleaned_impact,
            "source": "llm",
        }
    )


async def generate_plan(
    topology: Topology,
    probe_states: dict[str, ServiceStatus] | None = None,
    llm_client: LLMClient | None = None,
    prompt: str | None = None,
) -> ExperimentPlan:
    """Generate a chaos experiment plan via LLM, falling back to rule-based logic on failure."""
    client = llm_client or LLMClient()

    prompt_context: dict[str, Any] = {
        "topology": {
            "nodes": [
                {
                    "id": node.id,
                    "chaos_enabled": node.chaos_enabled,
                    "description": SERVICE_DESCRIPTIONS.get(node.id, ""),
                }
                for node in topology.nodes
            ],
            "edges": [edge.model_dump() for edge in topology.edges],
        },
        "probe_data": {
            svc: {"state": st.state, "latency_ms": st.latency_ms}
            for svc, st in (probe_states or {}).items()
        },
        "allowlist": {
            "targets": sorted(ALLOWED_TARGETS),
            "types": sorted(ALLOWED_ATTACK_TYPES),
            "max_duration_s": MAX_DURATION_S,
        },
    }
    if prompt and prompt.strip():
        prompt_context["user_scenario"] = prompt.strip()

    try:
        raw = await client.complete_json(
            system_prompt=PLANNER_SYSTEM_PROMPT,
            user_prompt=json.dumps(prompt_context),
        )
        return _validate_llm_plan(raw, topology)
    except (ValidationError, ValueError, Exception) as exc:
        logger.warning("Planner falling back to rule-based plan: %s", exc)
        return rule_based_plan(topology, probe_states, prompt=prompt)


COMPOSE_ADVISOR_SYSTEM_PROMPT = (
    "You are a distributed systems resilience architect. Given a Docker Compose topology "
    "(nodes and edges), identify the top 3 single points of failure / cascading failure risks. "
    "Respond with a single JSON object matching this exact schema: "
    '{"risks": [{"service": "name", "severity": "high"|"medium"|"low", '
    '"title": "short title", "impact": "1-sentence blast radius", '
    '"affected_services": ["svc1", "svc2"], "recommendation": "concrete resilience pattern"}]}. '
    "Only reference service names that exist in the provided nodes."
)


def _upstream_callers(topology: Topology, target: str) -> list[str]:
    affected: list[str] = []
    frontier = {target}
    visited = {target}
    while frontier:
        next_frontier: set[str] = set()
        for edge in topology.edges:
            if edge.target in frontier and edge.source not in visited:
                visited.add(edge.source)
                affected.append(edge.source)
                next_frontier.add(edge.source)
        frontier = next_frontier
    return affected


def heuristic_compose_risks(topology: Topology) -> list[ArchitectureRisk]:
    """Deterministic fallback identifying the top 3 architectural failure risks."""
    in_degree: dict[str, int] = {node.id: 0 for node in topology.nodes}
    out_degree: dict[str, int] = {node.id: 0 for node in topology.nodes}
    for edge in topology.edges:
        if edge.target in in_degree:
            in_degree[edge.target] += 1
        if edge.source in out_degree:
            out_degree[edge.source] += 1

    scored: list[tuple[int, str, list[str]]] = []
    for node in topology.nodes:
        name_l = node.id.lower()
        upstream = _upstream_callers(topology, node.id)
        score = in_degree[node.id] * 3 + len(upstream) * 2
        if any(k in name_l for k in ("db", "postgres", "mysql", "mongo", "redis", "cache")):
            score += 4
        if any(k in name_l for k in ("pay", "billing", "ledger", "auth", "identity", "sso")):
            score += 4
        if any(k in name_l for k in ("gateway", "api", "proxy", "edge")):
            score += 2
        if out_degree[node.id] >= 2:
            score += 2
        scored.append((score, node.id, upstream))

    scored.sort(key=lambda item: (-item[0], item[1]))
    risks: list[ArchitectureRisk] = []

    for idx, (_score, svc, upstream) in enumerate(scored[:3]):
        name_l = svc.lower()
        severity: RiskSeverity = "high" if idx == 0 else ("medium" if idx == 1 else "low")
        if any(k in name_l for k in ("db", "postgres", "mysql", "mongo", "redis", "cache")):
            title = f"Single-instance datastore bottleneck on {svc}"
            impact = (
                f"Latency or outage in {svc} stalls dependent services"
                + (f" ({', '.join(upstream)})" if upstream else "")
                + " with no fallback."
            )
            recommendation = (
                f"Add connection timeouts, read-through caching, or a replica/failover for {svc}."
            )
        elif any(k in name_l for k in ("pay", "billing", "ledger")):
            title = f"Synchronous payment dependency on {svc}"
            impact = (
                f"Slow responses from {svc} exhaust caller worker threads"
                + (f" across {', '.join(upstream)}" if upstream else "")
                + "."
            )
            recommendation = (
                f"Enforce a strict <1s timeout and async 'pending' queue fallback for {svc} (never blind-retry charges)."
            )
        elif any(k in name_l for k in ("auth", "identity", "sso")):
            title = f"Centralized authentication SPOF on {svc}"
            impact = (
                f"An outage in {svc} blocks all authenticated requests"
                + (f" through {', '.join(upstream)}" if upstream else "")
                + "."
            )
            recommendation = (
                f"Validate stateless JWTs locally with cached JWKS keys and circuit-break calls to {svc}."
            )
        else:
            title = f"Cascading failure fan-in on {svc}"
            impact = (
                f"Faults or latency spikes in {svc} propagate upstream"
                + (f" to {', '.join(upstream)}" if upstream else "")
                + "."
            )
            recommendation = (
                f"Wrap callers of {svc} with bounded timeouts, a circuit breaker, and graceful degradation."
            )

        risks.append(
            ArchitectureRisk(
                service=svc,
                severity=severity,
                title=title,
                impact=impact,
                affected_services=upstream,
                recommendation=recommendation,
            )
        )

    return risks


async def analyze_compose_risks(
    topology: Topology,
    llm_client: LLMClient | None = None,
) -> ComposeAnalysisResult:
    """Analyze an arbitrary Compose topology in read-only advisory mode."""
    client = llm_client or LLMClient()
    valid_services = {node.id for node in topology.nodes}
    context = {
        "project": topology.project,
        "nodes": [
            {"id": n.id, "host_port": n.host_port, "calls": n.calls}
            for n in topology.nodes
        ],
        "edges": [e.model_dump() for e in topology.edges],
    }

    try:
        raw = await client.complete_json(
            system_prompt=COMPOSE_ADVISOR_SYSTEM_PROMPT,
            user_prompt=json.dumps(context),
        )
        raw_risks = raw.get("risks")
        if not isinstance(raw_risks, list) or not raw_risks:
            raise ValueError("LLM returned no risks")
        validated: list[ArchitectureRisk] = []
        for item in raw_risks[:3]:
            risk = ArchitectureRisk.model_validate(item)
            if risk.service not in valid_services:
                raise ValueError(f"Unknown service in risk: {risk.service}")
            risk = risk.model_copy(
                update={
                    "affected_services": [
                        s for s in risk.affected_services if s in valid_services and s != risk.service
                    ]
                }
            )
            validated.append(risk)

        return ComposeAnalysisResult(
            project=topology.project,
            nodes=topology.nodes,
            edges=topology.edges,
            risks=validated,
            source="llm",
        )
    except (ValidationError, ValueError, Exception) as exc:
        logger.warning("Compose advisor falling back to heuristic analysis: %s", exc)
        return ComposeAnalysisResult(
            project=topology.project,
            nodes=topology.nodes,
            edges=topology.edges,
            risks=heuristic_compose_risks(topology),
            source="fallback",
        )
