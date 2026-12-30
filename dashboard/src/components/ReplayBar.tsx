interface ReplayBarProps {
  isReplaying: boolean;
  isPlaying: boolean;
  offsetMs: number;
  maxOffsetMs: number;
  speed: 0.5 | 1;
  onStartReplay: () => void;
  onTogglePlay: () => void;
  onScrub: (offsetMs: number) => void;
  onChangeSpeed: (speed: 0.5 | 1) => void;
  onExitReplay: () => void;
}

function fmtSec(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`;
}

export function ReplayBar({
  isReplaying,
  isPlaying,
  offsetMs,
  maxOffsetMs,
  speed,
  onStartReplay,
  onTogglePlay,
  onScrub,
  onChangeSpeed,
  onExitReplay,
}: ReplayBarProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800 bg-[#111113] px-4 py-2.5">
      <div className="flex items-center gap-2.5">
        {!isReplaying ? (
          <button
            type="button"
            onClick={onStartReplay}
            className="rounded-md bg-blue-600 px-3 py-1 text-xs font-medium text-white transition-colors hover:bg-blue-500"
          >
            Replay Cascade
          </button>
        ) : (
          <>
            <span className="rounded border border-blue-500/40 bg-blue-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-blue-300">
              Replay Mode
            </span>
            <button
              type="button"
              onClick={onTogglePlay}
              className="rounded-md border border-zinc-700 bg-zinc-900 px-2.5 py-1 text-xs font-medium text-zinc-100 transition-colors hover:bg-zinc-800"
            >
              {isPlaying ? "Pause" : "Play"}
            </button>
          </>
        )}

        <span className="font-mono text-xs tabular-nums text-zinc-400">
          {fmtSec(offsetMs)} / {fmtSec(maxOffsetMs)}
        </span>
      </div>

      {/* Timeline Scrubber */}
      <div className="flex min-w-[180px] flex-1 items-center gap-3">
        <input
          type="range"
          min={0}
          max={Math.max(1000, maxOffsetMs)}
          step={100}
          value={offsetMs}
          onChange={(e) => onScrub(Number(e.target.value))}
          aria-label="Cascade replay timeline"
          className="h-1.5 w-full cursor-pointer appearance-none rounded-lg bg-zinc-800 accent-blue-500"
        />
      </div>

      {/* Speed & Exit controls */}
      <div className="flex items-center gap-2">
        <div className="flex overflow-hidden rounded-md border border-zinc-800 bg-[#09090b] text-[11px]">
          {([0.5, 1] as const).map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => onChangeSpeed(s)}
              className={`px-2 py-1 font-mono transition-colors ${
                speed === s
                  ? "bg-blue-600 text-white"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {s}x
            </button>
          ))}
        </div>

        {isReplaying && (
          <button
            type="button"
            onClick={onExitReplay}
            className="rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-xs font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:text-zinc-100"
          >
            Exit Replay
          </button>
        )}
      </div>
    </div>
  );
}
