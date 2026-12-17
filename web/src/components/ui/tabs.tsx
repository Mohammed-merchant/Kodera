"use client";

// Tabs with an underline that slides to the active tab (shared layout animation).
import { motion } from "motion/react";
import { Tabs as T } from "radix-ui";
import { useId } from "react";

import { cn } from "@/lib/cn";
import { SPRING } from "@/lib/motion";

export type TabItem = { value: string; label: React.ReactNode; count?: number };

export function Tabs({
  value,
  onValueChange,
  items,
  className,
  children,
  "aria-label": ariaLabel,
}: {
  value: string;
  onValueChange: (v: string) => void;
  items: TabItem[];
  className?: string;
  children?: React.ReactNode;
  "aria-label"?: string;
}) {
  const layoutId = useId();
  return (
    <T.Root value={value} onValueChange={onValueChange} className={className}>
      <T.List aria-label={ariaLabel} className="flex gap-1 overflow-x-auto border-b border-border">
        {items.map((it) => (
          <T.Trigger
            key={it.value}
            value={it.value}
            className={cn(
              "relative -mb-px flex h-10 items-center gap-2 whitespace-nowrap px-3 text-base font-medium",
              "text-ink-3 transition-colors duration-[140ms] hover:text-ink data-[state=active]:text-ink",
            )}
          >
            {it.label}
            {it.count != null && (
              <span className="rounded-sm bg-sunken px-1.5 font-mono text-xs tabular text-ink-2">{it.count}</span>
            )}
            {value === it.value && (
              <motion.span
                layoutId={layoutId}
                transition={SPRING}
                className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-accent"
                aria-hidden
              />
            )}
          </T.Trigger>
        ))}
      </T.List>
      {children}
    </T.Root>
  );
}

export const TabPanel = T.Content;
