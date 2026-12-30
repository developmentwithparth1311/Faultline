import type {
  ExperimentPlan,
  ExperimentResult,
  FixVerificationResult,
} from "../types";

interface ReportPanelProps {
  plan: ExperimentPlan | null;
  experiment: ExperimentResult | null;
  verification: FixVerificationResult | null;
  isAttacking: boolean;
  activeTarget: string | null;
}

function ServiceTagList({
  items,
  variant = "neutral",
}: {
  items: string[];
  variant?: "neutral" | "amber" | "healthy";
}) {
  if (items.length === 0) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-400">
        <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
        none (all healthy)
      </span>
    );
  }

  const classes = {
    neutral: "border-zinc-700 bg-zinc-800/80 text-zinc-200",
    amber: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    healthy: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  }[variant];

  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((svc) => (
        <span
          key={svc}
          className={`rounded border px-2 py-0.5 font-mono text-[11px] ${classes}`}
        >
          {svc}
        </span>
      ))}
    </div>
  );
}

export function ReportPanel({
  plan,
  experiment,
  verification,
  isAttacking,
  activeTarget,
}: ReportPanelProps) {
  const currentStep = verification ? 3 : experiment ? 2 : plan ? 1 : 0;

  return (
    <div className="flex h-full flex-col bg-[#0d0d10]">
      {/* Workflow progress strip */}
      <div className="border-b border-zinc-800 px-5 py-3">
        <div className="flex items-center justify-between text-[11px] font-medium">
          {[
            { step: 1, label: "Plan" },
            { step: 2, label: "Attack & Report" },
            { step: 3, label: "Fix & Verify" },
          ].map(({ step, label }) => {
            const done = currentStep >= step;
            const active = currentStep === step - 1 || (step === 3 && currentStep === 3);
            return (
              <div key={step} className="flex items-center gap-1.5">
                <span
                  className={`flex h-4 w-4 items-center justify-center rounded-full font-mono text-[10px] ${
                    done
                      ? "bg-blue-600 text-white"
                      : active
                      ? "border border-blue-500/70 text-blue-400"
                      : "border border-zinc-700 text-zinc-500"
                  }`}
                >
                  {step}
                </span>
                <span className={done ? "text-zinc-200" : "text-zinc-500"}>
                  {label}
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Scrollable inspector cards */}
      <div className="flex-1 space-y-4 overflow-y-auto p-5">
        {/* Active fault notice */}
        {isAttacking && (
          <div className="rounded-lg border border-blue-500/40 bg-blue-950/25 px-3.5 py-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-blue-300">
              <span className="h-2 w-2 rounded-full bg-blue-500" />
              <span>
                Running fault injection on{" "}
                <code className="font-mono text-zinc-100">
                  {activeTarget ?? plan?.target}
                </code>
              </span>
            </div>
            <p className="mt-1 text-xs leading-relaxed text-zinc-400">
              Monitoring service health and probes every 500 ms. Faults will
              revert automatically when the window completes.
            </p>
          </div>
        )}

        {/* Section 1: Experiment Plan */}
        <section className="rounded-lg border border-zinc-800 bg-[#111113] p-4">
          <div className="flex items-center justify-between">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Experiment Plan
            </h2>
            {plan?.source && (
              <span className="rounded border border-zinc-800 bg-zinc-900 px-1.5 py-0.5 font-mono text-[10px] uppercase text-zinc-400">
                {plan.source}
              </span>
            )}
          </div>

          {!plan ? (
            <div className="mt-3 rounded-md border border-dashed border-zinc-800 bg-zinc-950/50 p-4 text-center">
              <p className="text-xs leading-relaxed text-zinc-400">
                Select <span className="font-medium text-zinc-200">Ask AI</span>{" "}
                to analyze the discovered service graph and propose a targeted
                chaos experiment.
              </p>
            </div>
          ) : (
            <div className="mt-3 space-y-3">
              <div className="grid grid-cols-3 gap-2 rounded-md border border-zinc-800/80 bg-[#09090b] p-2.5">
                <div>
                  <div className="text-[10px] uppercase tracking-wide text-zinc-500">
                    Fault
                  </div>
                  <div className="mt-0.5 font-mono text-xs font-medium text-zinc-100">
                    {plan.type}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wide text-zinc-500">
                    Target
                  </div>
                  <div className="mt-0.5 font-mono text-xs font-medium text-blue-400">
                    {plan.target}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wide text-zinc-500">
                    Window
                  </div>
                  <div className="mt-0.5 font-mono text-xs font-medium tabular-nums text-zinc-100">
                    {plan.duration_s}s
                  </div>
                </div>
              </div>

              <div>
                <div className="text-[11px] font-medium text-zinc-500">
                  Hypothesis
                </div>
                <p className="mt-1 text-[13px] leading-relaxed text-zinc-200">
                  {plan.hypothesis}
                </p>
              </div>

              <div>
                <div className="mb-1.5 text-[11px] font-medium text-zinc-500">
                  Predicted Impact
                </div>
                <ServiceTagList items={plan.predicted_impact} variant="neutral" />
              </div>
            </div>
          )}
        </section>

        {/* Section 2: Predicted vs Observed & Report */}
        {experiment && (
          <section className="rounded-lg border border-zinc-800 bg-[#111113] p-4">
            <div className="flex items-center justify-between">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Predicted vs Observed
              </h2>
              <span
                className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-medium ${
                  experiment.recovered
                    ? "bg-emerald-500/10 text-emerald-400"
                    : "bg-red-500/10 text-red-400"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    experiment.recovered ? "bg-emerald-500" : "bg-red-500"
                  }`}
                />
                {experiment.recovered ? "Recovered" : "Unrecovered"}
              </span>
            </div>

            <div className="mt-3 grid grid-cols-3 gap-3 rounded-md border border-zinc-800/80 bg-[#09090b] p-3">
              <div>
                <div className="text-[10px] uppercase tracking-wide text-zinc-500">
                  Accuracy
                </div>
                <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-zinc-100">
                  {Math.round(experiment.prediction_score * 100)}%
                </div>
              </div>
              <div>
                <div className="mb-1.5 text-[10px] uppercase tracking-wide text-zinc-500">
                  Predicted
                </div>
                <ServiceTagList
                  items={experiment.plan.predicted_impact}
                  variant="neutral"
                />
              </div>
              <div>
                <div className="mb-1.5 text-[10px] uppercase tracking-wide text-zinc-500">
                  Observed
                </div>
                <ServiceTagList
                  items={experiment.observed_impact}
                  variant={
                    experiment.observed_impact.length > 0 ? "amber" : "healthy"
                  }
                />
              </div>
            </div>

            <div className="mt-4 space-y-3 border-t border-zinc-800/80 pt-3.5">
              <div>
                <div className="text-[11px] font-medium text-zinc-500">
                  Summary
                </div>
                <p className="mt-1 text-[13px] leading-relaxed text-zinc-200">
                  {experiment.report.summary}
                </p>
              </div>

              <div>
                <div className="text-[11px] font-medium text-zinc-500">
                  Root Cause
                </div>
                <p className="mt-1 text-[13px] leading-relaxed text-zinc-300">
                  {experiment.report.root_cause}
                </p>
              </div>

              {experiment.report.evidence.length > 0 && (
                <div>
                  <div className="text-[11px] font-medium text-zinc-500">
                    Evidence
                  </div>
                  <ul className="mt-1.5 space-y-1 text-xs text-zinc-400">
                    {experiment.report.evidence.map((line, idx) => (
                      <li key={idx} className="flex items-start gap-2">
                        <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-zinc-600" />
                        <span className="leading-relaxed">{line}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {experiment.report.fix && (
                <div className="rounded-md border border-zinc-800 bg-[#09090b] p-3">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-blue-400">
                    Recommended Resilience Switch
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-zinc-300">
                    <span>
                      dep=<strong className="text-zinc-100">{experiment.report.fix.dependency}</strong>
                    </span>
                    <span>
                      timeout=<strong className="text-zinc-100">{experiment.report.fix.timeout_ms}ms</strong>
                    </span>
                    <span>
                      fallback=<strong className="text-zinc-100">{String(experiment.report.fix.fallback)}</strong>
                    </span>
                  </div>
                </div>
              )}
            </div>
          </section>
        )}

        {/* Section 3: Before / After Verification */}
        {verification && (
          <section className="rounded-lg border border-zinc-800 bg-[#111113] p-4">
            <div className="flex items-center justify-between">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Before / After Verification
              </h2>
              <span
                className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-medium ${
                  verification.improved
                    ? "bg-emerald-500/10 text-emerald-400"
                    : "bg-amber-500/10 text-amber-400"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    verification.improved ? "bg-emerald-500" : "bg-amber-500"
                  }`}
                />
                {verification.improved ? "Verified Improved" : "No Improvement"}
              </span>
            </div>

            <p className="mt-2.5 text-[13px] leading-relaxed text-zinc-300">
              {verification.summary}
            </p>

            <div className="mt-3 grid grid-cols-2 gap-2.5">
              <div className="rounded-md border border-zinc-800 bg-[#09090b] p-3">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                  Before Fix
                </div>
                <div className="mt-2">
                  <ServiceTagList
                    items={verification.before.observed_impact}
                    variant="amber"
                  />
                </div>
              </div>

              <div className="rounded-md border border-zinc-800 bg-[#09090b] p-3">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                  After Fix
                </div>
                <div className="mt-2">
                  <ServiceTagList
                    items={verification.after.observed_impact}
                    variant={
                      verification.after.observed_impact.length === 0
                        ? "healthy"
                        : "amber"
                    }
                  />
                </div>
              </div>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
