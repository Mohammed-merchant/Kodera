// Status pills, the live pulse and the agent status badge. Colour never carries meaning alone:
// every pill has a label, and the agent badge has an icon and words.
import { cva, type VariantProps } from "class-variance-authority";
import { Pause } from "lucide-react";

import { cn } from "@/lib/cn";

const pill = cva(
  "inline-flex h-6 items-center gap-1.5 whitespace-nowrap rounded-md px-2 text-xs font-medium",
  {
    variants: {
      tone: {
        neutral: "bg-sunken text-ink-2",
        ok: "bg-ok-soft text-ok",
        warn: "bg-warn-soft text-warn",
        err: "bg-err-soft text-err",
        info: "bg-info-soft text-info",
        accent: "bg-accent-soft text-accent-text",
        outline: "border border-border text-ink-2",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export type Tone = NonNullable<VariantProps<typeof pill>["tone"]>;

export function StatusPill({
  tone,
  children,
  dot = true,
  className,
}: { tone?: Tone; children: React.ReactNode; dot?: boolean; className?: string }) {
  return (
    <span className={cn(pill({ tone }), className)}>
      {dot && <span className="size-1.5 rounded-full bg-current" aria-hidden />}
      {children}
    </span>
  );
}

/** Statuses used across the product, mapped once so every page labels and colours them alike. */
const STATUS: Record<string, [Tone, string]> = {
  booked: ["ok", "Booked"],
  confirmed: ["ok", "Confirmed"],
  completed: ["neutral", "Completed"],
  cancelled: ["err", "Cancelled"],
  rescheduled: ["info", "Rescheduled"],
  no_show: ["warn", "No-show"],
  info: ["info", "Question"],
  lead: ["accent", "Lead"],
  message: ["info", "Message"],
  silent: ["neutral", "Silent"],
  missed: ["warn", "Missed"],
  new: ["info", "New"],
  contacted: ["neutral", "Contacted"],
  converted: ["ok", "Converted"],
  lost: ["err", "Lost"],
  active: ["ok", "Active"],
  onboarding: ["info", "Onboarding"],
  paused: ["warn", "Paused"],
  suspended: ["err", "Suspended"],
  available: ["neutral", "Available"],
  assigned: ["ok", "Assigned"],
  released: ["neutral", "Released"],
  positive: ["ok", "Positive"],
  neutral: ["neutral", "Neutral"],
  negative: ["err", "Negative"],
  // outbound campaigns and their numbers
  scheduled: ["info", "Scheduled"],
  running: ["accent", "Calling"],
  pending: ["neutral", "Waiting"],
  calling: ["accent", "On a call"],
  no_answer: ["warn", "No answer"],
  busy: ["warn", "Busy"],
  failed: ["err", "Failed"],
  skipped: ["neutral", "Skipped"],
};

export function StatusBadge({ status, className }: { status: string | null | undefined; className?: string }) {
  if (!status) return <StatusPill dot={false}>–</StatusPill>;
  // Appointments are stored as "booked" and shown as "Confirmed" (PLAN.md progress log).
  const [tone, label] = STATUS[status] ?? ["neutral", status.replace(/_/g, " ")];
  return (
    <StatusPill tone={tone} className={className}>
      {label}
    </StatusPill>
  );
}

/** The "live now" signal: a vermilion dot with an expanding ring. */
export function LivePulse({ className, label = "Live" }: { className?: string; label?: string }) {
  return (
    <span className={cn("relative inline-flex size-2", className)} role="img" aria-label={label}>
      <span className="absolute inset-0 animate-pulse-ring rounded-full bg-accent" aria-hidden />
      <span className="relative inline-flex size-2 rounded-full bg-accent" aria-hidden />
    </span>
  );
}

/** Whether the client's agent answers calls: "On air" (live) or "Paused". */
export function AgentStatusBadge({ status, className }: { status: "live" | "paused" | string; className?: string }) {
  const live = status === "live";
  return (
    <span
      className={cn(
        "inline-flex h-7 items-center gap-2 rounded-md border px-2.5 text-sm font-medium",
        live ? "border-accent/30 bg-accent-soft text-accent-text" : "border-border bg-sunken text-ink-2",
        className,
      )}
    >
      {live ? <LivePulse label="Agent is answering calls" /> : <Pause className="size-3.5" aria-hidden />}
      {live ? "On air" : "Paused"}
      <span className="sr-only">{live ? ": your agent answers calls" : ": your agent does not answer calls"}</span>
    </span>
  );
}
