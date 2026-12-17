"use client";

// Data display: table, skeleton, empty / error states, page header, stat card, key-value list,
// timeline. Numbers are tabular everywhere so columns line up.
import { AlertTriangle, ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { animate, motion, useInView, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";

import { cn } from "@/lib/cn";
import { item, list } from "@/lib/motion";

import { Button } from "./button";

// ---------- table ----------

export type Column<T> = {
  key: string;
  header: React.ReactNode;
  cell: (row: T) => React.ReactNode;
  align?: "left" | "right";
  width?: string;
  className?: string;
};

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  onRowClick,
  caption,
  empty,
  loading,
  dense,
}: {
  columns: Column<T>[];
  rows: T[] | undefined;
  rowKey: (row: T) => string | number;
  onRowClick?: (row: T) => void;
  caption: string;
  empty?: React.ReactNode;
  loading?: boolean;
  dense?: boolean;
}) {
  if (loading || !rows) return <TableSkeleton columns={columns.length} />;
  if (!rows.length) return <>{empty ?? <EmptyState title="Nothing here yet" />}</>;
  const pad = dense ? "py-2" : "py-3";
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-base">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {columns.map((c) => (
              <th
                key={c.key}
                scope="col"
                style={{ width: c.width }}
                className={cn(
                  "sticky top-0 z-[1] whitespace-nowrap border-b border-border bg-surface-2 px-4 py-2.5",
                  "text-left font-mono text-xs font-medium uppercase tracking-wider text-ink-3",
                  c.align === "right" && "text-right",
                )}
              >
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <motion.tbody variants={list} initial="hidden" animate="show">
          {rows.map((row, i) => (
            <motion.tr
              key={rowKey(row)}
              variants={i < 8 ? item : undefined}
              tabIndex={onRowClick ? 0 : undefined}
              onClick={onRowClick ? (e) => !(e.target as HTMLElement).closest("a,button,input") && onRowClick(row) : undefined}
              onKeyDown={
                onRowClick
                  ? (e) => {
                      if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) {
                        e.preventDefault();
                        onRowClick(row);
                      }
                    }
                  : undefined
              }
              className={cn(
                "border-b border-border last:border-0 transition-colors duration-[140ms]",
                onRowClick && "cursor-pointer hover:bg-surface-2 focus-visible:bg-surface-2 focus-visible:outline-offset-[-2px]",
              )}
            >
              {columns.map((c) => (
                <td key={c.key} className={cn("px-4 align-middle", pad, c.align === "right" && "text-right tabular", c.className)}>
                  {c.cell(row)}
                </td>
              ))}
            </motion.tr>
          ))}
        </motion.tbody>
      </table>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={cn(
        "animate-shimmer rounded-md bg-[linear-gradient(90deg,var(--border)_0%,var(--surface-2)_50%,var(--border)_100%)] bg-[length:200%_100%]",
        className,
      )}
    />
  );
}

function TableSkeleton({ columns }: { columns: number }) {
  return (
    <div className="grid gap-3 p-4" role="status" aria-label="Loading">
      {Array.from({ length: 6 }, (_, r) => (
        <div key={r} className="grid gap-4" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
          {Array.from({ length: columns }, (_, c) => (
            <Skeleton key={c} className={cn("h-4", c === 0 ? "w-3/4" : "w-1/2")} />
          ))}
        </div>
      ))}
    </div>
  );
}

// ---------- states ----------

export function EmptyState({
  icon,
  title,
  body,
  action,
  className,
}: {
  icon?: React.ReactNode;
  title: string;
  body?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-3 px-6 py-14 text-center", className)}>
      {icon && (
        <div className="grid size-10 place-items-center rounded-lg border border-border bg-surface-2 text-ink-2 [&_svg]:size-5">
          {icon}
        </div>
      )}
      <div className="grid max-w-sm gap-1">
        <p className="text-md font-medium text-ink">{title}</p>
        {body && <p className="text-base text-ink-3">{body}</p>}
      </div>
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <EmptyState
      icon={<AlertTriangle />}
      title="Could not load this"
      body={message}
      action={onRetry && <Button onClick={onRetry}>Try again</Button>}
    />
  );
}

// ---------- layout pieces ----------

export function PageHeader({
  title,
  description,
  actions,
  eyebrow,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  eyebrow?: React.ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end gap-x-6 gap-y-3">
      <div className="min-w-0 flex-1">
        {eyebrow && <div className="mb-1 font-mono text-xs uppercase tracking-wider text-ink-3">{eyebrow}</div>}
        <h1 className="font-display text-xl font-normal tracking-tight text-ink text-balance">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-base text-ink-3">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Panel({
  title,
  description,
  actions,
  children,
  flush,
  className,
}: {
  title?: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  flush?: boolean;
  className?: string;
}) {
  return (
    <section className={cn("min-w-0 rounded-lg border border-border bg-surface", className)}>
      {title && (
        <div className="flex min-h-12 items-center gap-3 border-b border-border px-4 py-2.5">
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-semibold text-ink">{title}</h2>
            {description && <p className="text-sm text-ink-3">{description}</p>}
          </div>
          {actions}
        </div>
      )}
      <div className={flush ? "" : "p-4"}>{children}</div>
    </section>
  );
}

export function KeyValue({ items }: { items: [React.ReactNode, React.ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2.5 text-base">
      {items.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="text-ink-3">{k}</dt>
          <dd className="min-w-0 break-words text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

// ---------- stat card with count-up ----------

function CountUp({ value, format }: { value: number; format: (n: number) => string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const reduce = useReducedMotion();
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (!inView || reduce) return;
    // setShown runs in Motion's frame callback, not in the effect body.
    const controls = animate(0, value, { duration: 0.6, ease: [0.2, 0.8, 0.2, 1], onUpdate: (v) => setShown(v) });
    return () => controls.stop();
  }, [inView, value, reduce]);
  const display = reduce ? value : shown;
  return (
    <span ref={ref} aria-label={format(value)}>
      <span aria-hidden>{format(Math.round(display))}</span>
    </span>
  );
}

export function StatCard({
  label,
  value,
  format = (n) => new Intl.NumberFormat("en-IN").format(n),
  unit,
  change,
  invert,
  footer,
  loading,
}: {
  label: string;
  value: number | null | undefined;
  format?: (n: number) => string;
  unit?: string;
  /** Change against the previous period, as a fraction (0.12 = +12%). */
  change?: number | null;
  /** Lower is better (reply time). */
  invert?: boolean;
  footer?: React.ReactNode;
  loading?: boolean;
}) {
  let delta: React.ReactNode = null;
  if (change != null && Number.isFinite(change)) {
    const flat = Math.abs(change) < 0.005;
    const good = invert ? change < 0 : change > 0;
    const Icon = flat ? Minus : change > 0 ? ArrowUpRight : ArrowDownRight;
    delta = (
      <span className={cn("inline-flex items-center gap-0.5 text-sm tabular", flat ? "text-ink-3" : good ? "text-ok" : "text-err")}>
        <Icon className="size-3.5" aria-hidden />
        {`${change > 0 ? "+" : ""}${(change * 100).toFixed(0)}%`}
        <span className="sr-only"> compared with the previous period</span>
      </span>
    );
  }
  return (
    <div className="grid min-w-0 content-start gap-2 rounded-lg border border-border bg-surface p-4">
      <div className="text-sm text-ink-3">{label}</div>
      {loading || value == null ? (
        <Skeleton className="h-9 w-24" />
      ) : (
        <div className="flex items-baseline gap-2">
          <span className="font-display text-2xl leading-none tracking-tight text-ink tabular">
            <CountUp value={value} format={format} />
          </span>
          {unit && <span className="text-sm text-ink-3">{unit}</span>}
          <span className="ml-auto">{delta}</span>
        </div>
      )}
      {footer}
    </div>
  );
}

// ---------- timeline ----------

export function Timeline({ items }: { items: { time: string; title: React.ReactNode; body?: React.ReactNode; tone?: "accent" | "neutral" }[] }) {
  return (
    <ol className="relative grid gap-4 pl-5 before:absolute before:inset-y-1 before:left-[5px] before:w-px before:bg-border">
      {items.map((it, i) => (
        <li key={i} className="relative grid gap-0.5">
          <span
            className={cn(
              "absolute -left-5 top-1.5 size-[11px] rounded-full border-2 border-surface",
              it.tone === "accent" ? "bg-accent" : "bg-border-strong",
            )}
            aria-hidden
          />
          <div className="flex items-baseline gap-2">
            <span className="font-mono text-xs text-ink-3 tabular">{it.time}</span>
            <span className="text-base text-ink">{it.title}</span>
          </div>
          {it.body && <div className="text-sm text-ink-3">{it.body}</div>}
        </li>
      ))}
    </ol>
  );
}
