"""AI and template-based chaos experiment reporter."""

import json
import logging
from typing import Any

from pydantic import ValidationError

from controller.attacker import ALLOWED_TARGETS
from controller.llm import LLMClient
from controller.models import (
    ExperimentPlan,
    ExperimentReport,
    FixConfig,
    Topology,
)
from controller.planner import SERVICE_DESCRIPTIONS

logger = logging.getLogger(__name__)

REPORTER_SYSTEM_PROMPT = (
    "You are a chaos engineering analyst. Given a service topology, the executed chaos experiment, "
    "observed impact, prediction score, recovery status, and probe evidence, produce a concise "
    "post-experiment report as a single JSON object with this exact schema: "
    '{"summary": "...", "root_cause": "...", "evidence": ["..."], '
    '"fix": {"dependency": "payments"|"inventory", "timeout_ms": 800, "fallback": true}}. '
    "Rules: fix.dependency MUST be one of [\"payments\", \"inventory\"]; fix.timeout_ms MUST be "
    "an integer between 100 and 5000; fix.fallback MUST be a boolean. Never recommend retrying "
    "payment charges because of double-charge risk."
)


def template_report(
    plan: ExperimentPlan,
    observed_impact: list[str],
    prediction_score: float,
    recovered: bool,
    probe_events: list[dict[str, Any]] | None = None,
) -> ExperimentReport:
    """Deterministic template report used when the LLM fails, times out, or returns invalid output."""
    dependency = plan.target if plan.target in ALLOWED_TARGETS else "payments"
    recovery_note = (
        "All services returned to healthy after the fault was reverted."
        if recovered
        else "One or more services did not recover within the recovery window."
    )

    if observed_impact:
        impacted_str = ", ".join(observed_impact)
        summary = (
            f"Injecting {plan.type} on {plan.target} for {plan.duration_s}s degraded "
            f"{impacted_str}. {recovery_note}"
        )
        root_cause = (
            f"orders calls {plan.target} with no timeout and no fallback, so faults in "
            f"{plan.target} block or fail upstream requests and cascade to gateway."
        )
    else:
        summary = (
            f"Injecting {plan.type} on {plan.target} for {plan.duration_s}s caused no "
            f"cascading impact on upstream services. {recovery_note}"
        )
        root_cause = (
            f"Resilience controls on orders (timeout and fallback for {plan.target}) "
            f"contained the fault and prevented upstream degradation."
        )

    evidence: list[str] = [
        f"Attack: {plan.type} on {plan.target} for {plan.duration_s}s",
        f"Observed impact (excluding target): {observed_impact or ['none']}",
        f"Prediction score: {prediction_score:.2f}",
        f"Recovered: {recovered}",
    ]
    for ev in (probe_events or [])[:4]:
        svc = ev.get("service")
        state = ev.get("state")
        lat = ev.get("latency_ms")
        if svc and state:
            evidence.append(f"Probe observed {svc}={state} ({lat} ms)")

    return ExperimentReport(
        summary=summary,
        root_cause=root_cause,
        evidence=evidence,
        fix=FixConfig(dependency=dependency, timeout_ms=800, fallback=True),
        source="fallback",
    )


def _validate_llm_report(raw: dict[str, Any], default_dependency: str) -> ExperimentReport:
    report = ExperimentReport.model_validate(raw)

    if not report.summary.strip() or not report.root_cause.strip():
        raise ValueError("LLM report summary and root_cause must not be empty")

    if report.fix is not None:
        if report.fix.dependency not in ALLOWED_TARGETS:
            raise ValueError(f"Disallowed fix dependency from LLM: {report.fix.dependency}")
        if not (100 <= report.fix.timeout_ms <= 5000):
            raise ValueError(f"Disallowed fix timeout_ms from LLM: {report.fix.timeout_ms}")
    else:
        dep = default_dependency if default_dependency in ALLOWED_TARGETS else "payments"
        report = report.model_copy(
            update={"fix": FixConfig(dependency=dep, timeout_ms=800, fallback=True)}
        )

    return report.model_copy(update={"source": "llm"})


async def generate_report(
    topology: Topology,
    plan: ExperimentPlan,
    observed_impact: list[str],
    prediction_score: float,
    recovered: bool,
    probe_events: list[dict[str, Any]] | None = None,
    llm_client: LLMClient | None = None,
) -> ExperimentReport:
    """Generate a post-experiment report via LLM, falling back to template report on failure."""
    client = llm_client or LLMClient()

    prompt_context = {
        "topology": {
            "nodes": [
                {"id": node.id, "description": SERVICE_DESCRIPTIONS.get(node.id, "")}
                for node in topology.nodes
            ],
            "edges": [edge.model_dump() for edge in topology.edges],
        },
        "experiment": {
            "type": plan.type,
            "target": plan.target,
            "duration_s": plan.duration_s,
            "hypothesis": plan.hypothesis,
            "predicted_impact": plan.predicted_impact,
            "observed_impact": observed_impact,
            "prediction_score": prediction_score,
            "recovered": recovered,
        },
        "probe_evidence": (probe_events or [])[:10],
        "allowed_fix_dependencies": sorted(ALLOWED_TARGETS),
    }

    try:
        raw = await client.complete_json(
            system_prompt=REPORTER_SYSTEM_PROMPT,
            user_prompt=json.dumps(prompt_context),
        )
        return _validate_llm_report(raw, default_dependency=plan.target)
    except (ValidationError, ValueError, Exception) as exc:
        logger.warning("Reporter falling back to template report: %s", exc)
        return template_report(
            plan=plan,
            observed_impact=observed_impact,
            prediction_score=prediction_score,
            recovered=recovered,
            probe_events=probe_events,
        )
