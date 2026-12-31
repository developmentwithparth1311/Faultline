export type ServiceState = "healthy" | "degraded" | "down";
export type AttackType =
  | "kill"
  | "pause"
  | "latency"
  | "jitter"
  | "reset_peer"
  | "bandwidth";

export interface ServiceNodeModel {
  id: string;
  name: string;
  host_port: number | null;
  chaos_enabled: boolean;
  calls: string[];
}

export interface TopologyEdgeModel {
  source: string;
  target: string;
}

export interface Topology {
  project: string;
  nodes: ServiceNodeModel[];
  edges: TopologyEdgeModel[];
}

export interface ServiceLiveStatus {
  service: string;
  state: ServiceState;
  latency_ms: number;
  ts: string;
}

export interface ExperimentPlan {
  type: AttackType;
  target: string;
  duration_s: number;
  hypothesis: string;
  predicted_impact: string[];
  source?: "llm" | "fallback" | null;
}

export interface FixConfig {
  dependency: "payments" | "inventory";
  timeout_ms: number;
  fallback: boolean;
}

export interface CodePatch {
  file: string;
  description: string;
  diff: string;
}

export interface ExperimentReport {
  summary: string;
  root_cause: string;
  evidence: string[];
  fix: FixConfig | null;
  code_patch?: CodePatch | null;
  source?: "llm" | "fallback" | null;
}

export interface TimelineEvent {
  offset_ms: number;
  service: string;
  state: ServiceState;
  latency_ms: number;
  ts: string;
}

export interface ExperimentResult {
  id: string;
  plan: ExperimentPlan;
  observed_impact: string[];
  prediction_score: number;
  recovered: boolean;
  report: ExperimentReport;
  timeline?: TimelineEvent[];
  created_at: string;
}

export interface FixVerificationResult {
  fix_applied: FixConfig;
  before: ExperimentResult;
  after: ExperimentResult;
  improved: boolean;
  summary: string;
}

export type TrafficOutcome = "confirmed" | "pending" | "failed";

export interface TrafficStatus {
  running: boolean;
  total: number;
  confirmed: number;
  pending: number;
  failed: number;
  revenue_at_risk_usd: number;
}

export interface TrafficTick {
  status: TrafficOutcome;
  latency_ms: number;
  revenue_at_risk_usd: number;
  ts: string;
}

export type GradeLetter = "A+" | "A" | "B" | "C" | "D" | "F";

export interface Scorecard {
  grade: GradeLetter;
  avg_prediction_score: number;
  recovery_rate: number;
  total_experiments: number;
  hardened_dependencies: string[];
}

export interface AuditResult {
  audit_id: string;
  experiment_ids: string[];
  results: ExperimentResult[];
  scorecard: Scorecard;
}

export type RiskSeverity = "high" | "medium" | "low";

export interface ArchitectureRisk {
  service: string;
  severity: RiskSeverity;
  title: string;
  impact: string;
  affected_services: string[];
  recommendation: string;
}

export interface ComposeAnalysisResult {
  project: string;
  nodes: ServiceNodeModel[];
  edges: TopologyEdgeModel[];
  risks: ArchitectureRisk[];
  source: "llm" | "fallback";
}

export interface ServiceInspect {
  service: string;
  status: string;
  cpu_percent: number;
  memory_mb: number;
  memory_limit_mb: number;
  uptime_s: number;
  logs: string[];
  error?: string | null;
}

export interface ResilienceDependencyState {
  timeout_ms: number | null;
  fallback: boolean;
}

export type ResilienceStateMap = Record<string, ResilienceDependencyState>;

export type SREHealthStatus = "nominal" | "warning" | "critical";

export interface SREStatus {
  sla_target: number;
  error_rate: number;
  burn_rate: number;
  time_to_exhaustion_min: number | null;
  status: SREHealthStatus;
  sample_count: number;
  active_incident: boolean;
  last_mttr_s: number | null;
}

export type WarRoomSeverity = "info" | "alert" | "action" | "resolved";

export interface WarRoomEvent {
  severity: WarRoomSeverity;
  actor: string;
  message: string;
  mttr_s?: number | null;
  ts: string;
}

export type DuelPhase =
  | "idle"
  | "red_planning"
  | "red_attacking"
  | "blue_hardening"
  | "verifying"
  | "completed"
  | "stopped";

export interface DuelRoundResult {
  round_number: number;
  attack_type: AttackType;
  target: string;
  hypothesis: string;
  red_breached: boolean;
  before_impact: string[];
  blue_patch: FixConfig | null;
  after_impact: string[];
  patch_verified: boolean;
  winner: "red" | "blue";
  experiment_id: string;
  verify_experiment_id?: string | null;
}

export interface DuelState {
  duel_id: string;
  status: "running" | "completed" | "stopped" | "error";
  total_rounds: number;
  current_round: number;
  phase: DuelPhase;
  active_target?: string | null;
  active_attack_type?: AttackType | null;
  rounds: DuelRoundResult[];
  red_breaches: number;
  patches_deployed: number;
  blue_resilience_score: number;
  scorecard?: Scorecard | null;
  error?: string | null;
}

export interface WsEvent {
  event:
    | "status"
    | "attack_started"
    | "attack_stopped"
    | "report_ready"
    | "reset"
    | "traffic_tick"
    | "audit_progress"
    | "resilience_updated"
    | "sre_update"
    | "war_room_event"
    | "duel_update"
    | "duel_complete";
  service?: string;
  state?: ServiceState;
  latency_ms?: number;
  experiment_id?: string;
  type?: AttackType;
  target?: string;
  duration_s?: number;
  status?: TrafficOutcome | "running" | "completed" | SREHealthStatus;
  revenue_at_risk_usd?: number;
  total?: number;
  confirmed?: number;
  pending?: number;
  failed?: number;
  audit_id?: string;
  step?: number;
  total_steps?: number;
  resilience?: ResilienceStateMap;
  sla_target?: number;
  error_rate?: number;
  burn_rate?: number;
  time_to_exhaustion_min?: number | null;
  sample_count?: number;
  active_incident?: boolean;
  last_mttr_s?: number | null;
  severity?: WarRoomSeverity;
  actor?: string;
  message?: string;
  mttr_s?: number | null;
  duel?: DuelState;
  ts: string;
}
