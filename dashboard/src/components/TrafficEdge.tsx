import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  type Edge,
  type EdgeProps,
} from "@xyflow/react";
import type { AttackType } from "../types";

export interface TrafficEdgeData extends Record<string, unknown> {
  mode: "healthy" | "degraded" | "down" | "breaker_open" | "fallback_ok";
  latencyMs: number | null;
  faultType: AttackType | null;
  hardened: boolean;
  timeoutMs: number | null;
  trafficActive: boolean;
}

const FAULT_BADGE_TEXT: Record<AttackType, string> = {
  latency: "+3000ms",
  jitter: "JITTER",
  reset_peer: "TCP RESET",
  bandwidth: "1 KB/s",
  pause: "PAUSED",
  kill: "DOWN",
};

export function TrafficEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  markerEnd,
  data,
}: EdgeProps<Edge<TrafficEdgeData>>) {
  const [edgePath, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  });

  const mode = data?.mode ?? "healthy";
  const latencyMs = data?.latencyMs ?? null;
  const faultType = data?.faultType ?? null;
  const hardened = data?.hardened ?? false;
  const timeoutMs = data?.timeoutMs ?? null;
  const trafficActive = data?.trafficActive ?? false;

  const isBreaker = mode === "breaker_open";
  const isDown = mode === "down";
  const isDegraded = mode === "degraded";
  const isFallbackOk = mode === "fallback_ok";

  const stroke = isBreaker
    ? "#f59e0b"
    : isDown
    ? "#ef4444"
    : isDegraded
    ? "#f59e0b"
    : isFallbackOk
    ? "#14b8a6"
    : trafficActive
    ? "#10b981"
    : "#52525b";

  const strokeWidth = isDown || isDegraded || isBreaker ? 2 : 1.5;
  const strokeDasharray = isBreaker ? "5 5" : undefined;

  // Particle speed and color
  const showParticles = !isBreaker && (trafficActive || isDegraded || isDown || isFallbackOk);
  const particleColor = isDown
    ? "#ef4444"
    : isDegraded
    ? "#f59e0b"
    : isFallbackOk
    ? "#14b8a6"
    : "#10b981";
  const particleDur = isDown || isDegraded ? "4.2s" : "1.2s";
  const particleCount = isDown || isDegraded ? 2 : 3;

  // Determine edge pill label
  let labelText: string | null = null;
  let labelClass =
    "border-zinc-800 bg-[#111113]/95 text-zinc-400";

  if (isBreaker) {
    labelText = "BREAKER OPEN · FALLBACK";
    labelClass = "border-amber-500/50 bg-amber-950/90 text-amber-300";
  } else if (isDown || isDegraded) {
    labelText = faultType
      ? `FAULT · ${FAULT_BADGE_TEXT[faultType]}`
      : latencyMs !== null
      ? `${latencyMs} ms`
      : isDown
      ? "DOWN"
      : "DEGRADED";
    labelClass = isDown
      ? "border-red-500/50 bg-red-950/90 text-red-300"
      : "border-amber-500/50 bg-amber-950/90 text-amber-300";
  } else if (isFallbackOk) {
    labelText =
      latencyMs !== null ? `${latencyMs} ms · pending` : "fallback · pending";
    labelClass = "border-teal-500/40 bg-teal-950/80 text-teal-300";
  } else if (hardened && timeoutMs !== null) {
    labelText = `${timeoutMs}ms · fallback`;
    labelClass = "border-blue-500/35 bg-[#111113]/95 text-blue-300";
  } else if (trafficActive && latencyMs !== null) {
    labelText = `${latencyMs} ms`;
    labelClass = "border-zinc-800 bg-[#111113]/95 text-emerald-400";
  }

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{
          stroke,
          strokeWidth,
          strokeDasharray,
          transition: "stroke 200ms ease",
        }}
      />

      {showParticles &&
        Array.from({ length: particleCount }).map((_, idx) => {
          const begin = `${(
            (idx * parseFloat(particleDur)) /
            particleCount
          ).toFixed(2)}s`;
          return (
            <circle
              key={`${id}-p-${idx}`}
              r={isDown || isDegraded ? 3 : 2.5}
              fill={particleColor}
            >
              <animateMotion
                dur={particleDur}
                begin={begin}
                repeatCount="indefinite"
                path={edgePath}
              />
            </circle>
          );
        })}

      {labelText && (
        <EdgeLabelRenderer>
          <div
            style={{
              position: "absolute",
              transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)`,
              pointerEvents: "none",
            }}
            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-medium tracking-tight ${labelClass}`}
          >
            {labelText}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}
