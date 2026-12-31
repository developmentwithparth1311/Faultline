import type { SREStatus, TrafficStatus, TrafficTick } from "../types";

interface TelemetryStripProps {
  traffic: TrafficStatus;
  ticks: TrafficTick[];
  sre: SREStatus;
}

const MAX_BARS = 30;
const SPARKLINE_MAX_MS = 2600;

function barColor(status: TrafficTick["status"]): string {
  if (status === "confirmed") return "#10b981";
  if (status === "pending") return "#f59e0b";
  return "#ef4444";
}

export function TelemetryStrip({ traffic, ticks, sre }: TelemetryStripProps) {
  const recent = ticks.slice(-MAX_BARS);
  const latest = recent.length > 0 ? recent[recent.length - 1] : null;
  const hasLoss = traffic.revenue_at_risk_usd > 0;
  const srePillStyle =
    sre.status === "critical"
      ? "border-red-500/50 bg-red-950/35 text-red-400"
      : sre.status === "warning"
      ? "border-amber-500/40 bg-amber-950/30 text-amber-400"
      : "border-zinc-800 bg-[#09090b] text-emerald-400";

  const width = 180;
  const height = 28;
  const slotWidth = width / MAX_BARS;
  const refY = height - Math.min(1, 1000 / SPARKLINE_MAX_MS) * height;

  return (
    <div className="flex flex-wrap items-center justify-between gap-4 border-b border-zinc-800 bg-[#111113] px-4 py-2.5">
      {/* Left: Live Checkout Latency Sparkline */}
      <div className="flex items-center gap-3">
        <div className="flex flex-col">
          <span className="text-[10px] font-medium uppercase tracking-wider text-zinc-500">
            Checkout Latency
          </span>
          <span className="font-mono text-xs font-medium tabular-nums text-zinc-200">
            {latest ? `${latest.latency_ms} ms` : traffic.running ? "—" : "Idle"}
          </span>
        </div>

        <div className="rounded border border-zinc-800 bg-[#09090b] px-2 py-1">
          <svg
            width={width}
            height={height}
            viewBox={`0 0 ${width} ${height}`}
            className="block overflow-visible"
            aria-label="Checkout latency sparkline"
          >
            {/* 1000ms SLA reference line */}
            <line
              x1={0}
              y1={refY}
              x2={width}
              y2={refY}
              stroke="#27272a"
              strokeDasharray="2 2"
              strokeWidth={1}
            />
            {recent.map((tick, idx) => {
              const offset = MAX_BARS - recent.length + idx;
              const ratio = Math.min(1, Math.max(0.12, tick.latency_ms / SPARKLINE_MAX_MS));
              const barH = Math.max(3, Math.round(ratio * height));
              const x = offset * slotWidth + 1;
              const y = height - barH;
              return (
                <rect
                  key={`${tick.ts}-${idx}`}
                  x={x}
                  y={y}
                  width={Math.max(2, slotWidth - 2)}
                  height={barH}
                  rx={1}
                  fill={barColor(tick.status)}
                />
              );
            })}
          </svg>
        </div>
      </div>

      {/* Right: Order Outcome Counters & Revenue at Risk */}
      <div className="flex flex-wrap items-center gap-5 text-xs">
        <div className="flex items-center gap-4">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-zinc-500">
              Confirmed
            </div>
            <div className="font-mono text-xs font-semibold tabular-nums text-emerald-400">
              {traffic.confirmed}
            </div>
          </div>

          <div>
            <div className="text-[10px] uppercase tracking-wider text-zinc-500">
              Pending (Saved)
            </div>
            <div className="font-mono text-xs font-semibold tabular-nums text-amber-400">
              {traffic.pending}
            </div>
          </div>

          <div>
            <div className="text-[10px] uppercase tracking-wider text-zinc-500">
              Failed
            </div>
            <div className="font-mono text-xs font-semibold tabular-nums text-red-400">
              {traffic.failed}
            </div>
          </div>
        </div>

        <div className="h-6 w-px bg-zinc-800" />

        <div
          className={`flex items-center gap-2 rounded-md border px-3 py-1.5 ${
            hasLoss
              ? "border-red-500/40 bg-red-950/30"
              : "border-zinc-800 bg-[#09090b]"
          }`}
        >
          <span className="text-[10px] font-medium uppercase tracking-wider text-zinc-400">
            Revenue at Risk
          </span>
          <span
            className={`font-mono text-sm font-semibold tabular-nums ${
              hasLoss ? "text-red-400" : "text-zinc-200"
            }`}
          >
            ${traffic.revenue_at_risk_usd.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 })}
          </span>
        </div>

        {/* Google SRE 99.9% Error Budget Burn Rate */}
        <div
          className={`flex items-center gap-2 rounded-md border px-3 py-1.5 ${srePillStyle}`}
          title={`Monthly 99.9% SLO error budget (43.2 min). Error rate: ${(sre.error_rate * 100).toFixed(1)}%`}
        >
          <span className="text-[10px] font-medium uppercase tracking-wider text-zinc-400">
            {sre.sla_target}% SLA
          </span>
          <span className="font-mono text-xs font-semibold tabular-nums">
            {sre.burn_rate.toFixed(0)}x
          </span>
          {sre.time_to_exhaustion_min !== null && (
            <span className="font-mono text-[10px] tabular-nums opacity-85">
              · {sre.time_to_exhaustion_min < 1
                ? `${Math.max(1, Math.round(sre.time_to_exhaustion_min * 60))}s left`
                : `${sre.time_to_exhaustion_min.toFixed(1)}m left`}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
