import { useEffect, useRef, useState } from "react";
import type {
  AttackType,
  CodePatch,
  ExperimentPlan,
  ExperimentResult,
  FixVerificationResult,
} from "../types";

const ATTACK_TYPE_OPTIONS: AttackType[] = [
  "latency",
  "jitter",
  "reset_peer",
  "bandwidth",
  "pause",
  "kill",
];

interface ReportPanelProps {
  plan: ExperimentPlan | null;
  experiment: ExperimentResult | null;
  verification: FixVerificationResult | null;
  isAttacking: boolean;
  isBusy: boolean;
  activeTarget: string | null;
  scenarioPrompt: string;
  onScenarioPromptChange: (value: string) => void;
  onSubmitScenario: (prompt?: string) => void;
  onChangePlanType?: (attackType: AttackType) => void;
}

const SCENARIO_PRESETS = [
  {
    label: "Black Friday Slowdown",
    prompt: "Simulate a Black Friday payment gateway slowdown",
  },
  {
    label: "Payment Outage",
    prompt: "Kill payments service during peak checkout",
  },
  {
    label: "Inventory Freeze",
    prompt: "Freeze inventory stock service",
  },
];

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

function CodePatchViewer({ patch }: { patch: CodePatch }) {
  const [open, setOpen] = useState(true);
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(patch.diff);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard unavailable
    }
  };

  return (
    <div className="rounded-md border border-zinc-800 bg-[#09090b]">
      <div className="flex items-center justify-between gap-2 px-3 py-2">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="flex items-center gap-1.5 text-left text-[11px] font-medium text-zinc-300 hover:text-zinc-100"
        >
          <span className="font-mono text-[10px] text-zinc-500">
            {open ? "▾" : "▸"}
          </span>
          <span>Suggested Code Patch</span>
          <span className="font-mono text-[10px] text-zinc-500">
            {patch.file}
          </span>
        </button>

        <button
          type="button"
          onClick={handleCopy}
          className="rounded border border-zinc-800 bg-zinc-900 px-2 py-0.5 text-[10px] font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:text-zinc-100"
        >
          {copied ? "Copied" : "Copy Diff"}
        </button>
      </div>

      {open && (
        <div className="border-t border-zinc-800/80 px-3 py-2.5">
          <p className="mb-2 text-[11px] text-zinc-400">{patch.description}</p>
          <pre className="overflow-x-auto rounded border border-zinc-800/80 bg-[#050507] p-2.5 font-mono text-[11px] leading-relaxed">
            {patch.diff.split("\n").map((line, idx) => {
              const isAdd = line.startsWith("+");
              const isDel = line.startsWith("-");
              const lineClass = isAdd
                ? "bg-emerald-500/10 text-emerald-300"
                : isDel
                ? "bg-red-500/10 text-red-300"
                : "text-zinc-400";
              return (
                <div key={idx} className={`px-1 ${lineClass}`}>
                  {line}
                </div>
              );
            })}
          </pre>
        </div>
      )}
    </div>
  );
}

export function ReportPanel({
  plan,
  experiment,
  verification,
  isAttacking,
  isBusy,
  activeTarget,
  scenarioPrompt,
  onScenarioPromptChange,
  onSubmitScenario,
  onChangePlanType,
}: ReportPanelProps) {
  const currentStep = verification ? 3 : experiment ? 2 : plan ? 1 : 0;
  const verificationRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (verification && verificationRef.current) {
      verificationRef.current.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [verification]);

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

        {/* Section 1: Experiment Plan & Scenario Prompt */}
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

          {/* Natural-language scenario input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              onSubmitScenario(scenarioPrompt);
            }}
            className="mt-3 space-y-2"
          >
            <div className="flex gap-1.5">
              <input
                id="scenario-prompt"
                name="scenario-prompt"
                type="text"
                value={scenarioPrompt}
                onChange={(e) => onScenarioPromptChange(e.target.value)}
                disabled={isBusy}
                placeholder='e.g. "What if payments slows down during Black Friday?"'
                className="min-w-0 flex-1 rounded-md border border-zinc-800 bg-[#09090b] px-2.5 py-1.5 text-xs text-zinc-100 placeholder-zinc-500 outline-none transition-colors focus:border-blue-500 disabled:opacity-50"
              />
              <button
                type="submit"
                disabled={isBusy}
                className="shrink-0 rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:border-zinc-700 hover:bg-zinc-800 disabled:opacity-40"
              >
                Plan
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {SCENARIO_PRESETS.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  disabled={isBusy}
                  onClick={() => {
                    onScenarioPromptChange(preset.prompt);
                    onSubmitScenario(preset.prompt);
                  }}
                  className="rounded border border-zinc-800 bg-[#09090b] px-2 py-0.5 text-[11px] text-zinc-400 transition-colors hover:border-zinc-700 hover:text-zinc-200 disabled:opacity-40"
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </form>

          {!plan ? (
            <div className="mt-3 rounded-md border border-dashed border-zinc-800 bg-zinc-950/50 p-3.5 text-center">
              <p className="text-xs leading-relaxed text-zinc-400">
                Type a scenario above, pick a preset, or select{" "}
                <span className="font-medium text-zinc-200">Ask AI</span> to
                propose a targeted chaos experiment.
              </p>
            </div>
          ) : (
            <div className="mt-3 space-y-3">
              <div className="grid grid-cols-3 gap-2 rounded-md border border-zinc-800/80 bg-[#09090b] p-2.5">
                <div>
                  <div className="text-[10px] uppercase tracking-wide text-zinc-500">
                    Fault
                  </div>
                  {onChangePlanType ? (
                    <select
                      id="plan-fault-type"
                      name="plan-fault-type"
                      value={plan.type}
                      disabled={isBusy}
                      onChange={(e) =>
                        onChangePlanType(e.target.value as AttackType)
                      }
                      className="mt-0.5 w-full rounded border border-zinc-800 bg-[#111113] px-1 py-0.5 font-mono text-xs font-medium text-zinc-100 outline-none focus:border-blue-500 disabled:opacity-50"
                    >
                      {ATTACK_TYPE_OPTIONS.map((t) => (
                        <option key={t} value={t}>
                          {t}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <div className="mt-0.5 font-mono text-xs font-medium text-zinc-100">
                      {plan.type}
                    </div>
                  )}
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

              {experiment.report.code_patch && (
                <CodePatchViewer patch={experiment.report.code_patch} />
              )}

              <div className="pt-1">
                <a
                  href={`/api/experiments/${encodeURIComponent(experiment.id)}/postmortem`}
                  download={`postmortem-${experiment.id}.md`}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-md border border-zinc-800 bg-zinc-900 px-3 py-2 text-xs font-medium text-zinc-200 transition-colors hover:border-zinc-700 hover:bg-zinc-800"
                >
                  <span>Export Post-Mortem (.md)</span>
                </a>
              </div>
            </div>
          </section>
        )}

        {/* Section 3: Before / After Verification */}
        {verification && (
          <section
            ref={verificationRef}
            className="rounded-lg border border-zinc-800 bg-[#111113] p-4"
          >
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
