import { useEffect, useRef, useState } from "react";
import type { WarRoomEvent } from "../types";

interface WarRoomFeedProps {
  events: WarRoomEvent[];
  lastMttrS: number | null;
  voiceEnabled: boolean;
  onToggleVoice: () => void;
}

const ACTOR_BADGE: Record<string, string> = {
  "SRE-Monitor": "border-red-500/35 bg-red-500/10 text-red-400",
  "Red-Team": "border-amber-500/35 bg-amber-500/10 text-amber-400",
  "Blue-Team": "border-blue-500/35 bg-blue-500/10 text-blue-400",
  "Faultline-AI": "border-zinc-700 bg-zinc-800 text-zinc-300",
};

function formatTime(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleTimeString([], {
      hour12: false,
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return "--:--:--";
  }
}

export function WarRoomFeed({
  events,
  lastMttrS,
  voiceEnabled,
  onToggleVoice,
}: WarRoomFeedProps) {
  const [collapsed, setCollapsed] = useState(false);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!collapsed && endRef.current) {
      endRef.current.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [events.length, collapsed]);

  return (
    <div className="flex shrink-0 flex-col border-t border-zinc-800 bg-[#0a0a0d]">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-zinc-800/80 bg-[#111113] px-4 py-2">
        <button
          type="button"
          onClick={() => setCollapsed((v) => !v)}
          className="flex items-center gap-2 text-left text-[11px] font-semibold uppercase tracking-wider text-zinc-300 hover:text-zinc-100"
        >
          <span className="font-mono text-[10px] text-zinc-500">
            {collapsed ? "▸" : "▾"}
          </span>
          <span>Live War Room</span>
          <span className="font-mono text-[10px] font-normal text-zinc-500">
            ({events.length})
          </span>
        </button>

        <div className="flex items-center gap-2">
          {lastMttrS !== null && (
            <span className="rounded border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] font-medium tabular-nums text-emerald-400">
              MTTR: {lastMttrS.toFixed(1)}s
            </span>
          )}

          <button
            type="button"
            onClick={onToggleVoice}
            title="Speak 1-sentence incident summaries via browser speechSynthesis (muted by default)"
            className={`rounded border px-2 py-0.5 text-[10px] font-medium transition-colors ${
              voiceEnabled
                ? "border-blue-500/50 bg-blue-600/20 text-blue-300"
                : "border-zinc-800 bg-zinc-900 text-zinc-400 hover:text-zinc-200"
            }`}
          >
            {voiceEnabled ? "Voice Brief: ON" : "Voice Brief: OFF"}
          </button>
        </div>
      </div>

      {/* Feed body */}
      {!collapsed && (
        <div className="h-40 space-y-1.5 overflow-y-auto px-4 py-2.5 font-mono text-[11px]">
          {events.length === 0 ? (
            <div className="py-4 text-center font-sans text-xs text-zinc-500">
              Waiting for incident telemetry...
            </div>
          ) : (
            events.map((ev, idx) => (
              <div
                key={`${ev.ts}-${idx}`}
                className={`flex items-start gap-2 rounded px-1.5 py-1 ${
                  ev.severity === "resolved"
                    ? "bg-emerald-500/10"
                    : ev.severity === "alert"
                    ? "bg-red-500/10"
                    : ""
                }`}
              >
                <span className="shrink-0 tabular-nums text-[10px] text-zinc-600">
                  {formatTime(ev.ts)}
                </span>
                <span
                  className={`shrink-0 rounded border px-1.5 py-0 text-[10px] font-medium ${
                    ACTOR_BADGE[ev.actor] ??
                    "border-zinc-700 bg-zinc-800 text-zinc-300"
                  }`}
                >
                  {ev.actor}
                </span>
                <span className="min-w-0 flex-1 leading-snug text-zinc-300">
                  {ev.message}
                  {ev.mttr_s !== undefined && ev.mttr_s !== null && (
                    <span className="ml-1.5 font-semibold text-emerald-400">
                      [MTTR {ev.mttr_s.toFixed(1)}s]
                    </span>
                  )}
                </span>
              </div>
            ))
          )}
          <div ref={endRef} />
        </div>
      )}
    </div>
  );
}
