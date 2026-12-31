import { useEffect, useMemo, useState } from "react";
import {
  applyFixAndRerun,
  askAiPlan,
  fetchResilienceState,
  fetchScorecard,
  fetchSreStatus,
  fetchTopology,
  fetchTrafficStatus,
  resetAll,
  runExperiment,
  runFullAudit,
  startDuel,
  startTraffic,
  stopDuel,
  stopTraffic,
} from "./api";
import { ComposeAnalyzerModal } from "./components/ComposeAnalyzerModal";
import { ContainerInspectorDrawer } from "./components/ContainerInspectorDrawer";
import { DuelArenaCard } from "./components/DuelArenaCard";
import { ReplayBar } from "./components/ReplayBar";
import { ReportPanel } from "./components/ReportPanel";
import { ServiceMap } from "./components/ServiceMap";
import { TelemetryStrip } from "./components/TelemetryStrip";
import { WarRoomFeed } from "./components/WarRoomFeed";
import type {
  AttackType,
  DuelState,
  ExperimentPlan,
  ExperimentResult,
  FixVerificationResult,
  GradeLetter,
  ResilienceStateMap,
  Scorecard,
  ServiceLiveStatus,
  SREHealthStatus,
  SREStatus,
  Topology,
  TrafficOutcome,
  TrafficStatus,
  TrafficTick,
  WarRoomEvent,
  WsEvent,
} from "./types";

const GRADE_STYLE: Record<GradeLetter, string> = {
  "A+": "border-emerald-500/40 bg-emerald-500/10 text-emerald-400",
  A: "border-emerald-500/40 bg-emerald-500/10 text-emerald-400",
  B: "border-blue-500/40 bg-blue-500/10 text-blue-400",
  C: "border-zinc-700 bg-zinc-800/80 text-zinc-300",
  D: "border-amber-500/40 bg-amber-500/10 text-amber-400",
  F: "border-red-500/40 bg-red-500/10 text-red-400",
};

const PRIMARY_BTN =
  "whitespace-nowrap rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-blue-500 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-500";

const SECONDARY_BTN =
  "whitespace-nowrap rounded-md border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:border-zinc-700 hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40";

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
    null | "plan" | "attack" | "fix" | "reset" | "audit"
  >(null);
  const [activeTarget, setActiveTarget] = useState<string | null>(null);
  const [activeAttackType, setActiveAttackType] = useState<AttackType | null>(
    null
  );
  const [resilienceState, setResilienceState] = useState<ResilienceStateMap>(
    {}
  );
  const [scenarioPrompt, setScenarioPrompt] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [scorecard, setScorecard] = useState<Scorecard | null>(null);
  const [auditStepText, setAuditStepText] = useState<string | null>(null);
  const [showComposeModal, setShowComposeModal] = useState(false);
  const [selectedService, setSelectedService] = useState<string | null>(null);

  // Cascade replay state
  const [isReplaying, setIsReplaying] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [replayOffsetMs, setReplayOffsetMs] = useState(0);
  const [replaySpeed, setReplaySpeed] = useState<0.5 | 1>(0.5);

  const [traffic, setTraffic] = useState<TrafficStatus>({
    running: false,
    total: 0,
    confirmed: 0,
    pending: 0,
    failed: 0,
    revenue_at_risk_usd: 0,
  });
  const [trafficTicks, setTrafficTicks] = useState<TrafficTick[]>([]);
  const [trafficToggling, setTrafficToggling] = useState(false);

  const [sre, setSre] = useState<SREStatus>({
    sla_target: 99.9,
    error_rate: 0,
    burn_rate: 0,
    time_to_exhaustion_min: null,
    status: "nominal",
    sample_count: 0,
    active_incident: false,
    last_mttr_s: null,
  });
  const [warRoomEvents, setWarRoomEvents] = useState<WarRoomEvent[]>([]);
  const [voiceBriefEnabled, setVoiceBriefEnabled] = useState(false);
  const [duelState, setDuelState] = useState<DuelState | null>(null);

  const refreshScorecard = () => {
    fetchScorecard()
      .then(setScorecard)
      .catch(() => {
        // ignore transient errors
      });
  };

  useEffect(() => {
    fetchTopology()
      .then(setTopology)
      .catch((err: Error) =>
        setError(`Failed to load topology: ${err.message}`)
      );
    fetchTrafficStatus()
      .then(setTraffic)
      .catch(() => {
        // ignore if controller is starting
      });
    fetchResilienceState()
      .then(setResilienceState)
      .catch(() => {
        // ignore if orders is starting
      });
    fetchSreStatus()
      .then(setSre)
      .catch(() => {
        // ignore if controller is starting
      });
    refreshScorecard();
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
            setActiveAttackType(msg.type ?? null);
          } else if (msg.event === "attack_stopped") {
            setActiveTarget(null);
            setActiveAttackType(null);
          } else if (msg.event === "resilience_updated" && msg.resilience) {
            setResilienceState(msg.resilience);
          } else if (msg.event === "sre_update") {
            setSre({
              sla_target: msg.sla_target ?? 99.9,
              error_rate: msg.error_rate ?? 0,
              burn_rate: msg.burn_rate ?? 0,
              time_to_exhaustion_min: msg.time_to_exhaustion_min ?? null,
              status: (msg.status as SREHealthStatus) ?? "nominal",
              sample_count: msg.sample_count ?? 0,
              active_incident: msg.active_incident ?? false,
              last_mttr_s: msg.last_mttr_s ?? null,
            });
          } else if (msg.event === "war_room_event" && msg.message && msg.actor) {
            const ev: WarRoomEvent = {
              severity: msg.severity ?? "info",
              actor: msg.actor,
              message: msg.message,
              mttr_s: msg.mttr_s ?? null,
              ts: msg.ts,
            };
            setWarRoomEvents((prev) => [...prev.slice(-49), ev]);
          } else if (
            (msg.event === "duel_update" || msg.event === "duel_complete") &&
            msg.duel
          ) {
            setDuelState(msg.duel);
            if (msg.event === "duel_complete") {
              if (msg.duel.scorecard) setScorecard(msg.duel.scorecard);
              refreshScorecard();
            }
          } else if (msg.event === "report_ready") {
            refreshScorecard();
          } else if (msg.event === "audit_progress") {
            if (msg.status === "running" && msg.step && msg.total_steps && msg.target) {
              setAuditStepText(`${msg.step}/${msg.total_steps} Testing ${msg.target}...`);
            } else if (msg.status === "completed") {
              setAuditStepText(null);
              refreshScorecard();
            }
          } else if (msg.event === "traffic_tick" && msg.status) {
            const outcome = msg.status as TrafficOutcome;
            setTraffic((prev) => ({
              running: true,
              total: msg.total ?? prev.total + 1,
              confirmed:
                msg.confirmed ??
                prev.confirmed + (outcome === "confirmed" ? 1 : 0),
              pending:
                msg.pending ??
                prev.pending + (outcome === "pending" ? 1 : 0),
              failed:
                msg.failed ?? prev.failed + (outcome === "failed" ? 1 : 0),
              revenue_at_risk_usd:
                msg.revenue_at_risk_usd ?? prev.revenue_at_risk_usd,
            }));
            setTrafficTicks((prev) => [
              ...prev.slice(-29),
              {
                status: outcome,
                latency_ms: msg.latency_ms ?? 0,
                revenue_at_risk_usd: msg.revenue_at_risk_usd ?? 0,
                ts: msg.ts,
              },
            ]);
          } else if (msg.event === "reset") {
            setTraffic((prev) => ({
              ...prev,
              total: 0,
              confirmed: 0,
              pending: 0,
              failed: 0,
              revenue_at_risk_usd: 0,
            }));
            setTrafficTicks([]);
            refreshScorecard();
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

  const replayTimeline = experiment?.timeline ?? [];
  const maxReplayOffsetMs = useMemo(() => {
    if (replayTimeline.length === 0) return 0;
    const last = replayTimeline[replayTimeline.length - 1].offset_ms;
    return Math.max(last, (experiment?.plan.duration_s ?? 15) * 1000);
  }, [replayTimeline, experiment]);

  // Playback timer when replaying
  useEffect(() => {
    if (!isReplaying || !isPlaying) return;
    const timer = window.setInterval(() => {
      setReplayOffsetMs((prev) => {
        const next = prev + Math.round(100 * replaySpeed);
        if (next >= maxReplayOffsetMs) {
          setIsPlaying(false);
          return maxReplayOffsetMs;
        }
        return next;
      });
    }, 100);
    return () => window.clearInterval(timer);
  }, [isReplaying, isPlaying, replaySpeed, maxReplayOffsetMs]);

  const replayStatuses = useMemo<Record<string, ServiceLiveStatus>>(() => {
    const map: Record<string, ServiceLiveStatus> = {};
    for (const ev of replayTimeline) {
      if (ev.offset_ms <= replayOffsetMs) {
        map[ev.service] = {
          service: ev.service,
          state: ev.state,
          latency_ms: ev.latency_ms,
          ts: ev.ts,
        };
      }
    }
    return map;
  }, [replayTimeline, replayOffsetMs]);

  // Optional muted-by-default Voice Brief via browser speechSynthesis
  useEffect(() => {
    if (!voiceBriefEnabled || warRoomEvents.length === 0) return;
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    const latest = warRoomEvents[warRoomEvents.length - 1];
    if (latest.severity !== "resolved" && latest.severity !== "alert") return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(latest.message);
    utterance.rate = 1.05;
    window.speechSynthesis.speak(utterance);
  }, [warRoomEvents, voiceBriefEnabled]);

  const handleToggleVoice = () => {
    setVoiceBriefEnabled((prev) => {
      if (prev && typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
      return !prev;
    });
  };

  const exitReplay = () => {
    setIsReplaying(false);
    setIsPlaying(false);
    setReplayOffsetMs(0);
  };

  const handleAskAi = async (overridePrompt?: string) => {
    setError(null);
    exitReplay();
    setBusyAction("plan");
    try {
      const promptToUse =
        overridePrompt !== undefined ? overridePrompt : scenarioPrompt;
      const nextPlan = await askAiPlan(promptToUse);
      setPlan(nextPlan);
      setExperiment(null);
      setVerification(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate plan");
    } finally {
      setBusyAction(null);
    }
  };

  const handleAttack = async (overridePlan?: ExperimentPlan) => {
    const targetPlan = overridePlan ?? plan;
    if (!targetPlan) return;
    setError(null);
    exitReplay();
    setBusyAction("attack");
    setVerification(null);
    try {
      const result = await runExperiment(targetPlan);
      setExperiment(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Experiment failed");
    } finally {
      setBusyAction(null);
      setActiveTarget(null);
      refreshScorecard();
    }
  };

  const handleQuickInject = (target: string, attackType: AttackType) => {
    const quickPlan: ExperimentPlan = {
      type: attackType,
      target,
      duration_s: 15,
      hypothesis: `Injecting ${attackType} on ${target} will degrade upstream checkout services unless hardened.`,
      predicted_impact: ["orders", "gateway"],
      source: "fallback",
    };
    setPlan(quickPlan);
    setExperiment(null);
    setVerification(null);
    void handleAttack(quickPlan);
  };

  const handleRunFullAudit = async () => {
    setError(null);
    setBusyAction("audit");
    setAuditStepText("1/2 Testing payments...");
    setVerification(null);
    try {
      const audit = await runFullAudit();
      setScorecard(audit.scorecard);
      if (audit.results.length > 0) {
        const latest = audit.results[audit.results.length - 1];
        setPlan(latest.plan);
        setExperiment(latest);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Full audit failed");
    } finally {
      setBusyAction(null);
      setAuditStepText(null);
      setActiveTarget(null);
    }
  };

  const handleApplyFixAndRerun = async () => {
    if (!experiment) return;
    setError(null);
    exitReplay();
    setBusyAction("fix");
    try {
      const result = await applyFixAndRerun(experiment.id);
      setVerification(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fix & rerun failed");
    } finally {
      setBusyAction(null);
      setActiveTarget(null);
      refreshScorecard();
    }
  };

  const handleToggleTraffic = async () => {
    setError(null);
    setTrafficToggling(true);
    try {
      const updated = traffic.running
        ? await stopTraffic()
        : await startTraffic(1000, 50);
      setTraffic(updated);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to toggle live traffic"
      );
    } finally {
      setTrafficToggling(false);
    }
  };

  const handleStartDuel = async () => {
    setError(null);
    exitReplay();
    try {
      const started = await startDuel(2, 10);
      setDuelState(started);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start duel");
    }
  };

  const handleStopDuel = async () => {
    setError(null);
    try {
      await stopDuel();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stop duel");
    }
  };

  const handleReset = async () => {
    setError(null);
    exitReplay();
    setBusyAction("reset");
    try {
      await resetAll();
      setPlan(null);
      setExperiment(null);
      setVerification(null);
      setActiveTarget(null);
      setScenarioPrompt("");
      setTraffic((prev) => ({
        ...prev,
        total: 0,
        confirmed: 0,
        pending: 0,
        failed: 0,
        revenue_at_risk_usd: 0,
      }));
      setTrafficTicks([]);
      setWarRoomEvents([]);
      setDuelState(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed");
    } finally {
      setBusyAction(null);
    }
  };

  const isDuelRunning = duelState?.status === "running";
  const isBusy = busyAction !== null || isDuelRunning;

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
            <h1 className="whitespace-nowrap text-sm font-semibold tracking-tight text-zinc-100">
              Faultline
            </h1>
            <span className="hidden whitespace-nowrap text-xs text-zinc-500 2xl:inline">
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

          {scorecard && (
            <div className="hidden items-center gap-2 md:flex">
              <div
                className={`flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-semibold ${
                  GRADE_STYLE[scorecard.grade]
                }`}
                title={`Hardened: ${scorecard.hardened_dependencies.join(", ") || "none"}`}
              >
                <span className="text-[10px] font-normal uppercase tracking-wide opacity-80">
                  Grade
                </span>
                <span className="font-mono text-xs">{scorecard.grade}</span>
              </div>

              <div className="flex items-center gap-1.5 rounded-md border border-zinc-800 bg-[#09090b] px-2 py-0.5 text-[11px] text-zinc-400">
                <span className="text-[10px] uppercase tracking-wide text-zinc-500">
                  Accuracy
                </span>
                <span className="font-mono font-medium tabular-nums text-zinc-200">
                  {Math.round(scorecard.avg_prediction_score * 100)}%
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Stepped Action Controls */}
        <div className="flex items-center gap-2">
          {/* Live Store Traffic toggle */}
          <button
            type="button"
            role="switch"
            aria-checked={traffic.running}
            onClick={handleToggleTraffic}
            disabled={trafficToggling}
            className="mr-1 flex shrink-0 items-center gap-2 whitespace-nowrap rounded-md border border-zinc-800 bg-[#09090b] px-2.5 py-1.5 text-xs font-medium text-zinc-300 transition-colors hover:border-zinc-700 disabled:opacity-50"
          >
            <span
              className={`relative inline-flex h-4 w-7 items-center rounded-full transition-colors ${
                traffic.running ? "bg-blue-600" : "bg-zinc-700"
              }`}
            >
              <span
                className={`inline-block h-3 w-3 transform rounded-full bg-white transition-transform ${
                  traffic.running ? "translate-x-3.5" : "translate-x-0.5"
                }`}
              />
            </span>
            <span>Live Store Traffic</span>
          </button>

          <div className="mx-0.5 h-4 w-px bg-zinc-800" />

          <button
            type="button"
            onClick={() => handleAskAi()}
            disabled={isBusy}
            className={primaryStep === "plan" ? PRIMARY_BTN : SECONDARY_BTN}
          >
            {busyAction === "plan" ? "Planning..." : "Ask AI"}
          </button>

          <button
            type="button"
            onClick={() => handleAttack()}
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

          <button
            type="button"
            onClick={handleRunFullAudit}
            disabled={isBusy}
            className={SECONDARY_BTN}
          >
            {auditStepText ?? "Run Full Audit"}
          </button>

          {isDuelRunning ? (
            <button
              type="button"
              onClick={handleStopDuel}
              className="whitespace-nowrap rounded-md border border-red-500/50 bg-red-950/50 px-3 py-1.5 text-xs font-medium text-red-300 transition-colors hover:bg-red-950/80"
            >
              Stop Duel
            </button>
          ) : (
            <button
              type="button"
              onClick={handleStartDuel}
              disabled={isBusy}
              className={SECONDARY_BTN}
            >
              Red vs. Blue Duel
            </button>
          )}

          <button
            type="button"
            onClick={() => setShowComposeModal(true)}
            className={SECONDARY_BTN}
          >
            Analyze Any Compose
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
        <div className="flex min-h-[380px] flex-col lg:col-span-8">
          <TelemetryStrip traffic={traffic} ticks={trafficTicks} sre={sre} />
          <div className="min-h-0 flex-1">
            <ServiceMap
              topology={topology}
              statuses={isReplaying ? replayStatuses : statuses}
              activeTarget={
                isReplaying ? experiment?.plan.target ?? null : activeTarget
              }
              activeAttackType={
                isReplaying ? experiment?.plan.type ?? null : activeAttackType
              }
              resilienceState={resilienceState}
              trafficActive={traffic.running}
              isReplayMode={isReplaying}
              selectedService={selectedService}
              onSelectService={setSelectedService}
            />
          </div>
          {experiment && replayTimeline.length > 0 && (
            <ReplayBar
              isReplaying={isReplaying}
              isPlaying={isPlaying}
              offsetMs={replayOffsetMs}
              maxOffsetMs={maxReplayOffsetMs}
              speed={replaySpeed}
              onStartReplay={() => {
                setReplayOffsetMs(0);
                setIsReplaying(true);
                setIsPlaying(true);
              }}
              onTogglePlay={() => {
                if (replayOffsetMs >= maxReplayOffsetMs) {
                  setReplayOffsetMs(0);
                }
                setIsPlaying((p) => !p);
              }}
              onScrub={(ms) => {
                setIsReplaying(true);
                setIsPlaying(false);
                setReplayOffsetMs(ms);
              }}
              onChangeSpeed={setReplaySpeed}
              onExitReplay={exitReplay}
            />
          )}
        </div>

        <aside className="flex min-h-0 flex-col border-t border-zinc-800 lg:col-span-4 lg:border-l lg:border-t-0">
          {duelState && (
            <DuelArenaCard
              duel={duelState}
              onDismiss={() => setDuelState(null)}
            />
          )}
          <div className="min-h-0 flex-1 overflow-hidden">
            <ReportPanel
              plan={plan}
              experiment={experiment}
              verification={verification}
              isAttacking={
                busyAction === "attack" ||
                busyAction === "fix" ||
                busyAction === "audit" ||
                isDuelRunning
              }
              isBusy={isBusy}
              activeTarget={activeTarget}
              scenarioPrompt={scenarioPrompt}
              onScenarioPromptChange={setScenarioPrompt}
              onSubmitScenario={(p) => handleAskAi(p)}
              onChangePlanType={(t) =>
                setPlan((prev) => (prev ? { ...prev, type: t } : prev))
              }
            />
          </div>
          <WarRoomFeed
            events={warRoomEvents}
            lastMttrS={sre.last_mttr_s}
            voiceEnabled={voiceBriefEnabled}
            onToggleVoice={handleToggleVoice}
          />
        </aside>
      </main>

      {showComposeModal && (
        <ComposeAnalyzerModal onClose={() => setShowComposeModal(false)} />
      )}

      {selectedService &&
        topology &&
        (() => {
          const node = topology.nodes.find((n) => n.id === selectedService);
          if (!node) return null;
          return (
            <ContainerInspectorDrawer
              node={node}
              isBusy={isBusy}
              onInjectFault={handleQuickInject}
              onClose={() => setSelectedService(null)}
            />
          );
        })()}
    </div>
  );
}
