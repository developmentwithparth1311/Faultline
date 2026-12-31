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


AttackType = Literal["kill", "pause", "latency", "jitter", "reset_peer", "bandwidth"]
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


class PlanRequest(BaseModel):
    prompt: str | None = Field(default=None, max_length=500)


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


class CodePatch(BaseModel):
    file: str
    description: str
    diff: str


class ExperimentReport(BaseModel):
    summary: str = ""
    root_cause: str = ""
    evidence: list[str] = Field(default_factory=list)
    fix: FixConfig | None = None
    code_patch: CodePatch | None = None
    source: Literal["llm", "fallback"] | None = None


class TimelineEvent(BaseModel):
    offset_ms: int
    service: str
    state: ServiceState
    latency_ms: int
    ts: str


class ExperimentResult(BaseModel):
    id: str
    plan: ExperimentPlan
    observed_impact: list[str] = Field(default_factory=list)
    prediction_score: float = 1.0
    recovered: bool = False
    report: ExperimentReport = Field(default_factory=ExperimentReport)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    created_at: str = ""


class FixVerificationResult(BaseModel):
    fix_applied: FixConfig
    before: ExperimentResult
    after: ExperimentResult
    improved: bool
    summary: str


class TrafficStartRequest(BaseModel):
    interval_ms: int = Field(default=1000, ge=200, le=10000)
    order_value_usd: float = Field(default=50.0, ge=0.0)


class TrafficStatus(BaseModel):
    running: bool
    total: int
    confirmed: int
    pending: int
    failed: int
    revenue_at_risk_usd: float


GradeLetter = Literal["A+", "A", "B", "C", "D", "F"]


class Scorecard(BaseModel):
    grade: GradeLetter
    avg_prediction_score: float
    recovery_rate: float
    total_experiments: int
    hardened_dependencies: list[str] = Field(default_factory=list)


class AuditResult(BaseModel):
    audit_id: str
    experiment_ids: list[str]
    results: list[ExperimentResult]
    scorecard: Scorecard


class AnalyzeComposeRequest(BaseModel):
    yaml_content: str = Field(..., min_length=1, max_length=100_000)


RiskSeverity = Literal["high", "medium", "low"]


class ArchitectureRisk(BaseModel):
    service: str
    severity: RiskSeverity
    title: str
    impact: str
    affected_services: list[str] = Field(default_factory=list)
    recommendation: str


class ComposeAnalysisResult(BaseModel):
    project: str
    nodes: list[ServiceNode]
    edges: list[TopologyEdge]
    risks: list[ArchitectureRisk]
    source: Literal["llm", "fallback"] = "fallback"


class ServiceInspect(BaseModel):
    service: str
    status: str
    cpu_percent: float = 0.0
    memory_mb: float = 0.0
    memory_limit_mb: float = 0.0
    uptime_s: int = 0
    logs: list[str] = Field(default_factory=list)
    error: str | None = None


SREHealthStatus = Literal["nominal", "warning", "critical"]


class SREStatus(BaseModel):
    sla_target: float = 99.9
    error_rate: float = 0.0
    burn_rate: float = 0.0
    time_to_exhaustion_min: float | None = None
    status: SREHealthStatus = "nominal"
    sample_count: int = 0
    active_incident: bool = False
    last_mttr_s: float | None = None


class DuelStartRequest(BaseModel):
    rounds: int = Field(default=2, ge=1, le=3)
    round_duration_s: int = Field(default=10, ge=3, le=20)


DuelPhase = Literal[
    "idle",
    "red_planning",
    "red_attacking",
    "blue_hardening",
    "verifying",
    "completed",
    "stopped",
]


class DuelRoundResult(BaseModel):
    round_number: int
    attack_type: AttackType
    target: str
    hypothesis: str = ""
    red_breached: bool = False
    before_impact: list[str] = Field(default_factory=list)
    blue_patch: FixConfig | None = None
    after_impact: list[str] = Field(default_factory=list)
    patch_verified: bool = False
    winner: Literal["red", "blue"] = "blue"
    experiment_id: str = ""
    verify_experiment_id: str | None = None


class DuelState(BaseModel):
    duel_id: str
    status: Literal["running", "completed", "stopped", "error"]
    total_rounds: int
    current_round: int = 0
    phase: DuelPhase = "idle"
    active_target: str | None = None
    active_attack_type: AttackType | None = None
    rounds: list[DuelRoundResult] = Field(default_factory=list)
    red_breaches: int = 0
    patches_deployed: int = 0
    blue_resilience_score: int = 100
    scorecard: Scorecard | None = None
    error: str | None = None
