import { cn } from "@/lib/cn";

/** The Kodera mark: five voice bars in a rounded square, with the wordmark. */
export function Logo({ compact, className }: { compact?: boolean; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <svg viewBox="0 0 28 28" className="size-7 shrink-0" aria-hidden>
        <rect width="28" height="28" rx="7" className="fill-ink" />
        {[
          [7, 11, 17],
          [10.5, 8, 20],
          [14, 5, 23],
          [17.5, 9, 19],
          [21, 12, 16],
        ].map(([x, y1, y2], i) => (
          <line key={i} x1={x} x2={x} y1={y1} y2={y2} strokeWidth="2.2" strokeLinecap="round"
            className={i === 2 ? "stroke-accent" : "stroke-bg"} />
        ))}
      </svg>
      {!compact && <span className="text-md font-semibold tracking-tight text-ink">Kodera</span>}
    </span>
  );
}
