import type {
  ExperimentPlan,
  ExperimentResult,
  FixVerificationResult,
  Topology,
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

export function askAiPlan(): Promise<ExperimentPlan> {
  return request<ExperimentPlan>("/api/plan", { method: "POST" });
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
