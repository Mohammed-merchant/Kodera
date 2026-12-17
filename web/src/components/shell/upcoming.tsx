import { Check, Hammer } from "lucide-react";

import { PageHeader } from "@/components/ui/data";

/** A page the next phases build. Says so plainly and lists what it will hold: no fake data. */
export function Upcoming({
  title,
  description,
  phase,
  items,
}: {
  title: string;
  description: string;
  phase: number;
  items: string[];
}) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <section className="rounded-lg border border-dashed border-border-strong bg-surface-2 p-6">
        <div className="flex items-center gap-2 text-base font-medium text-ink">
          <Hammer className="size-4 text-ink-3" aria-hidden />
          Built in Phase {phase}
        </div>
        <p className="mt-1 text-base text-ink-3">The API and navigation are in place; this page arrives with its phase.</p>
        <ul className="mt-4 grid gap-2 sm:grid-cols-2">
          {items.map((it) => (
            <li key={it} className="flex items-start gap-2 text-base text-ink-2">
              <Check className="mt-0.5 size-4 shrink-0 text-ink-3" aria-hidden />
              {it}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
