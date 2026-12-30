import { useEffect, useState } from "react";
import {
  applyFixAndRerun,
  askAiPlan,
  fetchTopology,
  resetAll,
  runExperiment,
} from "./api";
import { ReportPanel } from "./components/ReportPanel";
import { ServiceMap } from "./components/ServiceMap";
import type {
  ExperimentPlan,
  ExperimentResult,
  FixVerificationResult,
  ServiceLiveStatus,
  Topology,
  WsEvent,
} from "./types";

const PRIMARY_BTN =
  "rounded-md bg-blue-600 px-3.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-blue-500 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-500";

const SECONDARY_BTN =
  "rounded-md border border-zinc-800 bg-zinc-900 px-3.5 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:border-zinc-700 hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40";

export default function App() {
  const [topology, setTopology] = useState<Topology | null>(null);
  const [statuses, setStatuses] = useState<Record<string, ServiceLiveStatus>>(
    {}
  );
  const [wsConnected, setWsConnected] = useState(false);

  const [plan, setPlan] = useState<ExperimentPlan | null>(null);
  const [experiment, setExperiment] = useState<ExperimentResult | null>(null);
  const [verification, setVerification] =
    useState<FixVerificationResult | null>(null);

  const [busyAction, setBusyAction] = useState<
    null | "plan" | "attack" | "fix" | "reset"
  >(null);
  const [activeTarget, setActiveTarget] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchTopology()
      .then(setTopology)
      .catch((err: Error) =>
        setError(`Failed to load topology: ${err.message}`)
      );
  }, []);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let disposed = false;

    const connect = () => {
      if (disposed) return;
      const protocol = window.location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${protocol}://${window.location.host}/ws`);

      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => {
        setWsConnected(false);
        if (!disposed) {
          reconnectTimer = window.setTimeout(connect, 1500);
        }
      };
      ws.onerror = () => ws?.close();
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as WsEvent;
          if (msg.event === "status" && msg.service && msg.state) {
            setStatuses((prev) => ({
              ...prev,
              [msg.service!]: {
                service: msg.service!,
                state: msg.state!,
                latency_ms: msg.latency_ms ?? 0,
                ts: msg.ts,
              },
            }));
          } else if (msg.event === "attack_started" && msg.target) {
            setActiveTarget(msg.target);
          } else if (msg.event === "attack_stopped") {
            setActiveTarget(null);
          }
        } catch {
          // ignore malformed frames
        }
      };
    };

    connect();
    return () => {
      disposed = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, []);

  const handleAskAi = async () => {
    setError(null);
    setBusyAction("plan");
    try {
      const nextPlan = await askAiPlan();
      setPlan(nextPlan);
      setExperiment(null);
      setVerification(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate plan");
    } finally {
      setBusyAction(null);
    }
  };

  const handleAttack = async () => {
    if (!plan) return;
    setError(null);
    setBusyAction("attack");
    setVerification(null);
    try {
      const result = await runExperiment(plan);
      setExperiment(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Experiment failed");
    } finally {
      setBusyAction(null);
      setActiveTarget(null);
    }
  };

  const handleApplyFixAndRerun = async () => {
    if (!experiment) return;
    setError(null);
    setBusyAction("fix");
    try {
      const result = await applyFixAndRerun(experiment.id);
      setVerification(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fix & rerun failed");
    } finally {
      setBusyAction(null);
      setActiveTarget(null);
    }
  };

  const handleReset = async () => {
    setError(null);
    setBusyAction("reset");
    try {
      await resetAll();
      setPlan(null);
      setExperiment(null);
      setVerification(null);
      setActiveTarget(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed");
    } finally {
      setBusyAction(null);
    }
  };

  const isBusy = busyAction !== null;

  // Guide the user with a single constant primary accent on the next action
  const primaryStep: "plan" | "attack" | "fix" | "reset" = !plan
    ? "plan"
    : !experiment
    ? "attack"
    : !verification
    ? "fix"
    : "reset";

  return (
    <div className="flex h-screen flex-col bg-[#09090b] text-zinc-100">
      {/* Top Navigation Bar */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-zinc-800 bg-[#111113] px-5">
        <div className="flex items-center gap-3">
          {/* Minimal geometric Faultline mark */}
          <div className="flex h-7 w-7 items-center justify-center rounded-md border border-zinc-800 bg-[#09090b]">
            <svg
              viewBox="0 0 24 24"
              className="h-4 w-4 text-blue-500"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M3 12h4l2.5-6 5 12 2.5-6H21" />
            </svg>
          </div>
          <div className="flex items-baseline gap-2.5">
            <h1 className="text-sm font-semibold tracking-tight text-zinc-100">
              Faultline
            </h1>
            <span className="hidden text-xs text-zinc-500 sm:inline">
              Chaos Engineering Console
            </span>
          </div>

          <div className="ml-1 flex items-center gap-1.5 rounded-full border border-zinc-800 bg-[#09090b] px-2.5 py-0.5 text-[11px] text-zinc-400">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                wsConnected ? "bg-emerald-500" : "bg-amber-500"
              }`}
            />
            <span>{wsConnected ? "Live" : "Reconnecting"}</span>
          </div>
        </div>

        {/* Stepped Action Controls */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleAskAi}
            disabled={isBusy}
            className={primaryStep === "plan" ? PRIMARY_BTN : SECONDARY_BTN}
          >
            {busyAction === "plan" ? "Planning..." : "Ask AI"}
          </button>

          <button
            type="button"
            onClick={handleAttack}
            disabled={isBusy || !plan}
            className={primaryStep === "attack" ? PRIMARY_BTN : SECONDARY_BTN}
          >
            {busyAction === "attack" ? "Attacking..." : "Attack"}
          </button>

          <button
            type="button"
            onClick={handleApplyFixAndRerun}
            disabled={isBusy || !experiment}
            className={primaryStep === "fix" ? PRIMARY_BTN : SECONDARY_BTN}
          >
            {busyAction === "fix" ? "Verifying..." : "Apply Fix and Rerun"}
          </button>

          <div className="mx-1 h-4 w-px bg-zinc-800" />

          <button
            type="button"
            onClick={handleReset}
            disabled={isBusy}
            className={primaryStep === "reset" ? PRIMARY_BTN : SECONDARY_BTN}
          >
            {busyAction === "reset" ? "Resetting..." : "Reset"}
          </button>
        </div>
      </header>

      {/* Error Strip */}
      {error && (
        <div className="flex items-center justify-between border-b border-red-500/30 bg-red-950/40 px-5 py-2 text-xs text-red-300">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setError(null)}
            className="text-red-400 hover:text-red-200"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Split Workspace */}
      <main className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12">
        <div className="min-h-[380px] lg:col-span-8">
          <ServiceMap
            topology={topology}
            statuses={statuses}
            activeTarget={activeTarget}
          />
        </div>

        <aside className="min-h-0 border-t border-zinc-800 lg:col-span-4 lg:border-l lg:border-t-0">
          <ReportPanel
            plan={plan}
            experiment={experiment}
            verification={verification}
            isAttacking={busyAction === "attack" || busyAction === "fix"}
            activeTarget={activeTarget}
          />
        </aside>
      </main>
    </div>
  );
}
