"""Pydantic data models for Faultline controller."""

from typing import Literal

from pydantic import BaseModel, Field


class ServiceNode(BaseModel):
    id: str
    name: str
    host_port: int | None = None
    chaos_enabled: bool = False
    calls: list[str] = Field(default_factory=list)


class TopologyEdge(BaseModel):
    source: str
    target: str


class Topology(BaseModel):
    project: str
    nodes: list[ServiceNode]
    edges: list[TopologyEdge]


AttackType = Literal["kill", "pause", "latency"]
ServiceState = Literal["healthy", "degraded", "down"]


class ServiceStatus(BaseModel):
    service: str
    state: ServiceState
    latency_ms: int
    ts: str


class AttackRequest(BaseModel):
    type: AttackType
    target: str
    duration_s: int = Field(default=15, ge=1, le=30)


class ExperimentPlan(BaseModel):
    type: AttackType
    target: str
    duration_s: int = Field(default=15, ge=1, le=30)
    hypothesis: str = ""
    predicted_impact: list[str] = Field(default_factory=list)
    source: Literal["llm", "fallback"] | None = None


class RunExperimentRequest(BaseModel):
    type: AttackType
    target: str
    duration_s: int = Field(default=15, ge=1, le=30)
    hypothesis: str = ""
    predicted_impact: list[str] = Field(default_factory=list)


class FixConfig(BaseModel):
    dependency: Literal["payments", "inventory"]
    timeout_ms: int = Field(default=800, gt=0)
    fallback: bool = True


class ExperimentReport(BaseModel):
    summary: str = ""
    root_cause: str = ""
    evidence: list[str] = Field(default_factory=list)
    fix: FixConfig | None = None
    source: Literal["llm", "fallback"] | None = None


class ExperimentResult(BaseModel):
    id: str
    plan: ExperimentPlan
    observed_impact: list[str] = Field(default_factory=list)
    prediction_score: float = 1.0
    recovered: bool = False
    report: ExperimentReport = Field(default_factory=ExperimentReport)
    created_at: str = ""


class FixVerificationResult(BaseModel):
    fix_applied: FixConfig
    before: ExperimentResult
    after: ExperimentResult
    improved: bool
    summary: str
