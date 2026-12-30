export type ServiceState = "healthy" | "degraded" | "down";
export type AttackType = "kill" | "pause" | "latency";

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

export interface ExperimentReport {
  summary: string;
  root_cause: string;
  evidence: string[];
  fix: FixConfig | null;
  source?: "llm" | "fallback" | null;
}

export interface ExperimentResult {
  id: string;
  plan: ExperimentPlan;
  observed_impact: string[];
  prediction_score: number;
  recovered: boolean;
  report: ExperimentReport;
  created_at: string;
}

export interface FixVerificationResult {
  fix_applied: FixConfig;
  before: ExperimentResult;
  after: ExperimentResult;
  improved: boolean;
  summary: string;
}

export interface WsEvent {
  event: "status" | "attack_started" | "attack_stopped" | "report_ready" | "reset";
  service?: string;
  state?: ServiceState;
  latency_ms?: number;
  experiment_id?: string;
  type?: AttackType;
  target?: string;
  duration_s?: number;
  ts: string;
}
