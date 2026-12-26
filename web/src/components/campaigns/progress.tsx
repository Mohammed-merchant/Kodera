// A campaign's progress, shared by the list and the campaign page.
export type Stats = Record<string, number>;

/** Numbers with a final result, out of all. */
export function progress(s: Stats) {
  const total = s.total ?? 0;
  const open = (s.pending ?? 0) + (s.calling ?? 0);
  return { total, done: total - open, pct: total ? Math.round(((total - open) / total) * 100) : 0 };
}

export function ProgressBar({ stats }: { stats: Stats }) {
  const p = progress(stats);
  return (
    <div className="grid gap-1.5">
      <div className="h-1.5 overflow-hidden rounded-full bg-sunken" role="progressbar" aria-label="Progress" aria-valuenow={p.pct} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${p.pct}%` }} />
      </div>
      <span className="text-xs text-ink-3">{p.done} of {p.total} done · {stats.completed ?? 0} answered</span>
    </div>
  );
}
