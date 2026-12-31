import type {
  AuditResult,
  ComposeAnalysisResult,
  DuelState,
  ExperimentPlan,
  ExperimentResult,
  FixVerificationResult,
  ResilienceStateMap,
  Scorecard,
  ServiceInspect,
  SREStatus,
  Topology,
  TrafficStatus,
} from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function fetchTopology(): Promise<Topology> {
  return request<Topology>("/api/topology");
}

export function askAiPlan(prompt?: string): Promise<ExperimentPlan> {
  const trimmed = prompt?.trim();
  return request<ExperimentPlan>("/api/plan", {
    method: "POST",
    ...(trimmed ? { body: JSON.stringify({ prompt: trimmed }) } : {}),
  });
}

export function runExperiment(plan: ExperimentPlan): Promise<ExperimentResult> {
  return request<ExperimentResult>("/api/experiments", {
    method: "POST",
    body: JSON.stringify({
      type: plan.type,
      target: plan.target,
      duration_s: plan.duration_s,
      hypothesis: plan.hypothesis,
      predicted_impact: plan.predicted_impact,
    }),
  });
}

export function applyFixAndRerun(
  experimentId: string
): Promise<FixVerificationResult> {
  return request<FixVerificationResult>(
    `/api/experiments/${encodeURIComponent(experimentId)}/fix`,
    { method: "POST" }
  );
}

export function resetAll(): Promise<{ status: string }> {
  return request<{ status: string }>("/api/reset", { method: "POST" });
}

export function fetchTrafficStatus(): Promise<TrafficStatus> {
  return request<TrafficStatus>("/api/traffic/status");
}

export function startTraffic(
  intervalMs = 1000,
  orderValueUsd = 50
): Promise<TrafficStatus> {
  return request<TrafficStatus>("/api/traffic/start", {
    method: "POST",
    body: JSON.stringify({
      interval_ms: intervalMs,
      order_value_usd: orderValueUsd,
    }),
  });
}

export function stopTraffic(): Promise<TrafficStatus> {
  return request<TrafficStatus>("/api/traffic/stop", { method: "POST" });
}

export function fetchScorecard(): Promise<Scorecard> {
  return request<Scorecard>("/api/scorecard");
}

export function runFullAudit(): Promise<AuditResult> {
  return request<AuditResult>("/api/audit", { method: "POST" });
}

export function analyzeCompose(
  yamlContent: string
): Promise<ComposeAnalysisResult> {
  return request<ComposeAnalysisResult>("/api/analyze-compose", {
    method: "POST",
    body: JSON.stringify({ yaml_content: yamlContent }),
  });
}

export function inspectService(service: string): Promise<ServiceInspect> {
  return request<ServiceInspect>(
    `/api/services/${encodeURIComponent(service)}/inspect`
  );
}

export function fetchResilienceState(): Promise<ResilienceStateMap> {
  return request<ResilienceStateMap>("/api/resilience/state");
}

export function fetchSreStatus(): Promise<SREStatus> {
  return request<SREStatus>("/api/sre/status");
}

export function startDuel(
  rounds = 2,
  roundDurationS = 10
): Promise<DuelState> {
  return request<DuelState>("/api/duel/start", {
    method: "POST",
    body: JSON.stringify({
      rounds,
      round_duration_s: roundDurationS,
    }),
  });
}

export function stopDuel(): Promise<DuelState | { status: string }> {
  return request<DuelState | { status: string }>("/api/duel/stop", {
    method: "POST",
  });
}
