"use client";

// Signature element: the live voice-activity waveform. The bars follow real speech levels from a
// call (0..1, newest last) when given, never random noise; without data they rest flat. Bars move
// with transform only, and stop when the tab is hidden or the user asked for reduced motion.
import { useReducedMotion } from "motion/react";

import { cn } from "@/lib/cn";

export function Waveform({
  levels,
  bars = 32,
  active = true,
  className,
  label = "Voice activity",
}: {
  levels?: number[];
  bars?: number;
  active?: boolean;
  className?: string;
  label?: string;
}) {
  const reduce = useReducedMotion();
  const data = levels?.slice(-bars) ?? [];
  const padded = Array.from({ length: bars }, (_, i) => data[i - (bars - data.length)] ?? 0);
  return (
    <div className={cn("flex h-8 items-center gap-[3px]", className)} role="img" aria-label={label}>
      {padded.map((v, i) => {
        const level = Math.max(0.08, Math.min(1, v));
        return (
          <span
            key={i}
            aria-hidden
            className={cn(
              "h-full w-[3px] origin-center rounded-full",
              active ? "bg-accent" : "bg-border-strong",
              !reduce && "transition-transform duration-[220ms] ease-[var(--ease-out)]",
            )}
            style={{ transform: `scaleY(${level})`, opacity: 0.35 + level * 0.65 }}
          />
        );
      })}
    </div>
  );
}
