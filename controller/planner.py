"""AI and rule-based chaos experiment planner."""

import json
import logging
from typing import Any

from pydantic import ValidationError

from controller.attacker import (
    ALLOWED_ATTACK_TYPES,
    ALLOWED_TARGETS,
    DEFAULT_DURATION_S,
    MAX_DURATION_S,
)
from controller.llm import LLMClient
from controller.models import ExperimentPlan, ServiceStatus, Topology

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
    '{"type": "latency"|"kill"|"pause", "target": "payments"|"inventory", '
    '"duration_s": 15, "hypothesis": "short prediction", "predicted_impact": ["orders", "gateway"]}. '
    "Rules: target MUST be one of [\"payments\", \"inventory\"]; type MUST be one of "
    "[\"latency\", \"kill\", \"pause\"]; duration_s MUST be an integer between 1 and 30; "
    "predicted_impact MUST list only upstream services that will degrade (exclude the target itself)."
)


def rule_based_plan(
    topology: Topology,
    probe_states: dict[str, ServiceStatus] | None = None,
) -> ExperimentPlan:
    """Deterministic fallback plan when the LLM is unavailable, slow, or invalid."""
    node_ids = {node.id for node in topology.nodes}
    target = "payments" if "payments" in node_ids else "inventory"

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

    hypothesis = (
        "If payments is slow, checkout will hang because orders has no timeout or fallback."
        if target == "payments"
        else "If inventory is slow, checkout will hang because orders has no timeout or fallback."
    )

    return ExperimentPlan(
        type="latency",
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
) -> ExperimentPlan:
    """Generate a chaos experiment plan via LLM, falling back to rule-based logic on failure."""
    client = llm_client or LLMClient()

    prompt_context = {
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

    try:
        raw = await client.complete_json(
            system_prompt=PLANNER_SYSTEM_PROMPT,
            user_prompt=json.dumps(prompt_context),
        )
        return _validate_llm_plan(raw, topology)
    except (ValidationError, ValueError, Exception) as exc:
        logger.warning("Planner falling back to rule-based plan: %s", exc)
        return rule_based_plan(topology, probe_states)
