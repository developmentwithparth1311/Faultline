import { useEffect, useState } from "react";
import { inspectService } from "../api";
import type { AttackType, ServiceInspect, ServiceNodeModel } from "../types";

interface ContainerInspectorDrawerProps {
  node: ServiceNodeModel;
  isBusy: boolean;
  onInjectFault: (target: string, attackType: AttackType) => void;
  onClose: () => void;
}

const FAULT_ACTIONS: { type: AttackType; label: string; detail: string }[] = [
  { type: "latency", label: "Latency", detail: "+3000ms" },
  { type: "jitter", label: "Jitter", detail: "1500±1200ms" },
  { type: "reset_peer", label: "Reset Peer", detail: "TCP RST" },
  { type: "bandwidth", label: "Bandwidth", detail: "1 KB/s" },
  { type: "pause", label: "Pause", detail: "SIGSTOP" },
  { type: "kill", label: "Kill", detail: "SIGKILL" },
];

function formatUptime(seconds: number): string {
  if (seconds <= 0) return "—";
  const hrs = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  const secs = seconds % 60;
  if (hrs > 0) return `${hrs}h ${mins}m ${secs}s`;
  if (mins > 0) return `${mins}m ${secs}s`;
  return `${secs}s`;
}

export function ContainerInspectorDrawer({
  node,
  isBusy,
  onInjectFault,
  onClose,
}: ContainerInspectorDrawerProps) {
  const [data, setData] = useState<ServiceInspect | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let disposed = false;

    const load = () => {
      inspectService(node.id)
        .then((res) => {
          if (!disposed) {
            setData(res);
            setLoading(false);
          }
        })
        .catch(() => {
          if (!disposed) setLoading(false);
        });
    };

    setLoading(true);
    load();
    const timer = window.setInterval(load, 2000);
    return () => {
      disposed = true;
      window.clearInterval(timer);
    };
  }, [node.id]);

  const status = data?.status ?? "loading";
  const statusColor =
    status === "running"
      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
      : status === "paused"
      ? "border-amber-500/40 bg-amber-500/10 text-amber-400"
      : "border-red-500/40 bg-red-500/10 text-red-400";

  const cpuPct = Math.min(100, Math.max(0, data?.cpu_percent ?? 0));
  const memPct =
    data && data.memory_limit_mb > 0
      ? Math.min(100, (data.memory_mb / data.memory_limit_mb) * 100)
      : 0;

  return (
    <div className="fixed inset-y-0 right-0 z-40 flex w-full max-w-md flex-col border-l border-zinc-800 bg-[#0d0d10] shadow-2xl">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-zinc-800 bg-[#111113] px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <span className="font-mono text-sm font-semibold text-zinc-100">
            {node.name}
          </span>
          {node.host_port !== null && (
            <span className="font-mono text-xs text-zinc-500">
              :{node.host_port}
            </span>
          )}
          <span
            className={`rounded border px-2 py-0.5 font-mono text-[10px] font-medium uppercase ${statusColor}`}
          >
            {status}
          </span>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-xs font-medium text-zinc-300 hover:bg-zinc-800 hover:text-zinc-100"
        >
          Close
        </button>
      </div>

      {/* Body */}
      <div className="flex-1 space-y-4 overflow-y-auto p-5">
        {/* Metrics */}
        <section className="rounded-lg border border-zinc-800 bg-[#111113] p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Container Telemetry
            </h3>
            <span className="font-mono text-[11px] tabular-nums text-zinc-400">
              Uptime: {formatUptime(data?.uptime_s ?? 0)}
            </span>
          </div>

          {loading && !data ? (
            <p className="mt-3 text-xs text-zinc-500">Reading Docker stats...</p>
          ) : (
            <div className="mt-3 space-y-3">
              {/* CPU */}
              <div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-zinc-400">CPU Usage</span>
                  <span className="font-mono tabular-nums text-zinc-200">
                    {(data?.cpu_percent ?? 0).toFixed(2)}%
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
                  <div
                    className="h-full rounded-full bg-blue-500 transition-all duration-300"
                    style={{ width: `${Math.max(2, cpuPct)}%` }}
                  />
                </div>
              </div>

              {/* Memory */}
              <div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-zinc-400">Memory</span>
                  <span className="font-mono tabular-nums text-zinc-200">
                    {(data?.memory_mb ?? 0).toFixed(1)} MB
                    {data && data.memory_limit_mb > 0
                      ? ` / ${data.memory_limit_mb.toFixed(0)} MB`
                      : ""}
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
                  <div
                    className="h-full rounded-full bg-emerald-500 transition-all duration-300"
                    style={{ width: `${Math.max(2, memPct)}%` }}
                  />
                </div>
              </div>

              {data?.error && (
                <div className="rounded border border-amber-500/30 bg-amber-950/20 px-2.5 py-1.5 text-[11px] text-amber-300">
                  {data.error}
                </div>
              )}
            </div>
          )}
        </section>

        {/* Quick Inject Faults (chaos.enabled=true targets only) */}
        {node.chaos_enabled && (
          <section className="rounded-lg border border-zinc-800 bg-[#111113] p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Inject Fault
              </h3>
              <span className="font-mono text-[10px] text-blue-400">
                chaos.enabled=true
              </span>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {FAULT_ACTIONS.map((action) => (
                <button
                  key={action.type}
                  type="button"
                  disabled={isBusy}
                  onClick={() => {
                    onInjectFault(node.id, action.type);
                    onClose();
                  }}
                  className="flex items-center justify-between rounded-md border border-zinc-800 bg-[#09090b] px-3 py-2 text-left transition-colors hover:border-blue-500/60 hover:bg-zinc-900 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <span className="text-xs font-medium text-zinc-200">
                    {action.label}
                  </span>
                  <span className="font-mono text-[10px] text-zinc-500">
                    {action.detail}
                  </span>
                </button>
              ))}
            </div>
          </section>
        )}

        {/* Live Logs */}
        <section className="flex flex-col rounded-lg border border-zinc-800 bg-[#111113] p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Container Logs (Last 25 Lines)
            </h3>
            <span className="font-mono text-[10px] text-zinc-500">2s poll</span>
          </div>
          <div className="mt-2.5 max-h-72 overflow-y-auto rounded-md border border-zinc-800 bg-[#050507] p-3 font-mono text-[11px] leading-relaxed text-zinc-300">
            {data && data.logs.length > 0 ? (
              data.logs.map((line, idx) => (
                <div key={idx} className="break-all py-0.5">
                  {line}
                </div>
              ))
            ) : (
              <div className="text-zinc-500">No recent container logs.</div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
