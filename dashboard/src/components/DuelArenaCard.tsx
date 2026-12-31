import type { DuelPhase, DuelState } from "../types";

interface DuelArenaCardProps {
  duel: DuelState;
  onDismiss: () => void;
}

const PHASE_META: Record<DuelPhase, { label: string; badge: string }> = {
  idle: { label: "Standby", badge: "border-zinc-700 bg-zinc-800 text-zinc-300" },
  red_planning: {
    label: "Red Team Planning...",
    badge: "border-amber-500/40 bg-amber-500/10 text-amber-300",
  },
  red_attacking: {
    label: "Red Team Attacking",
    badge: "border-red-500/40 bg-red-500/15 text-red-400",
  },
  blue_hardening: {
    label: "Blue Team Hardening",
    badge: "border-blue-500/40 bg-blue-500/15 text-blue-300",
  },
  verifying: {
    label: "Verifying Patch",
    badge: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  },
  completed: {
    label: "Duel Complete",
    badge: "border-emerald-500/40 bg-emerald-500/15 text-emerald-400",
  },
  stopped: {
    label: "Stopped",
    badge: "border-zinc-700 bg-zinc-800 text-zinc-400",
  },
};

export function DuelArenaCard({ duel, onDismiss }: DuelArenaCardProps) {
  const phaseInfo = PHASE_META[duel.phase] ?? PHASE_META.idle;
  const isDone = duel.status !== "running";

  return (
    <div className="border-b border-zinc-800 bg-[#111113] p-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-300">
            Red vs. Blue Arena
          </span>
          <span className="rounded border border-zinc-800 bg-[#09090b] px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-zinc-400">
            Round {Math.max(1, duel.current_round)}/{duel.total_rounds}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`rounded border px-2 py-0.5 text-[10px] font-medium ${phaseInfo.badge}`}
          >
            {phaseInfo.label}
          </span>
          {isDone && (
            <button
              type="button"
              onClick={onDismiss}
              className="text-[10px] text-zinc-500 hover:text-zinc-300"
            >
              Hide
            </button>
          )}
        </div>
      </div>

      {/* Round-by-round scoreboard */}
      {duel.rounds.length > 0 && (
        <div className="mt-3 overflow-hidden rounded-md border border-zinc-800 bg-[#09090b]">
          <table className="w-full text-left text-[11px]">
            <thead className="border-b border-zinc-800 text-[10px] uppercase text-zinc-500">
              <tr>
                <th className="px-2.5 py-1.5">Rnd</th>
                <th className="px-2.5 py-1.5">Red Attack</th>
                <th className="px-2.5 py-1.5">Outcome</th>
                <th className="px-2.5 py-1.5">Blue Patch</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/70 font-mono">
              {duel.rounds.map((r) => (
                <tr key={r.round_number}>
                  <td className="px-2.5 py-1.5 text-zinc-400">
                    #{r.round_number}
                  </td>
                  <td className="px-2.5 py-1.5 text-zinc-200">
                    {r.attack_type} → {r.target}
                  </td>
                  <td className="px-2.5 py-1.5">
                    {r.red_breached ? (
                      <span className="text-amber-400">Breached</span>
                    ) : (
                      <span className="text-emerald-400">Held</span>
                    )}
                  </td>
                  <td className="px-2.5 py-1.5">
                    {r.patch_verified ? (
                      <span className="text-emerald-400">
                        {r.blue_patch ? `${r.blue_patch.timeout_ms}ms · OK` : "Verified"}
                      </span>
                    ) : (
                      <span className="text-red-400">Unresolved</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Final summary strip */}
      {isDone && (
        <div className="mt-3 grid grid-cols-3 gap-2 rounded-md border border-zinc-800 bg-[#09090b] p-2.5 text-center">
          <div>
            <div className="text-[10px] uppercase text-zinc-500">Blue Score</div>
            <div className="font-mono text-sm font-semibold tabular-nums text-emerald-400">
              {duel.blue_resilience_score}%
            </div>
          </div>
          <div>
            <div className="text-[10px] uppercase text-zinc-500">Patches</div>
            <div className="font-mono text-sm font-semibold tabular-nums text-blue-400">
              {duel.patches_deployed}
            </div>
          </div>
          <div>
            <div className="text-[10px] uppercase text-zinc-500">Grade</div>
            <div className="font-mono text-sm font-semibold text-zinc-100">
              {duel.scorecard?.grade ?? "—"}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
