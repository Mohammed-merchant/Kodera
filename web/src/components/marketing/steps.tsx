"use client";

// "How it works": the steps scroll by on the right while the left side stays put (CSS
// sticky) and follows along: a progress line scrubbed by the scroll, and the visual of the
// step in view. Small screens and reduced motion: a plain list.
import { useRef, useState } from "react";

import { cn } from "@/lib/cn";

import { gsap, MOTION_OK, ScrollTrigger, useGSAP } from "./gsap";

export type Step = { title: string; body: string; visual: React.ReactNode };

export function Steps({ steps }: { steps: Step[] }) {
  const root = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState(0);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add(`${MOTION_OK} and (min-width: 1024px)`, () => {
        gsap.fromTo("[data-progress]", { scaleY: 0 }, {
          scaleY: 1, ease: "none",
          scrollTrigger: { trigger: "[data-steps]", start: "top 60%", end: "bottom 60%", scrub: 0.4 },
        });
        gsap.utils.toArray<HTMLElement>("[data-step]").forEach((el, i) => {
          ScrollTrigger.create({
            trigger: el, start: "top 60%", end: "bottom 60%",
            onToggle: (self) => { if (self.isActive) setActive(i); },
          });
        });
      });
      return () => mm.revert();
    },
    { scope: root },
  );

  return (
    <div ref={root} className="grid gap-10 lg:grid-cols-2 lg:gap-16">
      <div className="hidden lg:block">
        <div className="sticky top-28 grid gap-6">
          <div className="relative aspect-[4/3] overflow-hidden rounded-2xl border border-border bg-surface">
            {steps.map((s, i) => (
              <div key={s.title} aria-hidden={i !== active}
                className={cn("absolute inset-0 grid place-items-center p-8 transition-[opacity,transform] duration-500 ease-[var(--ease-out)]",
                  i === active ? "opacity-100" : "translate-y-3 opacity-0")}>
                {s.visual}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div data-steps className="relative grid gap-6 lg:gap-0 lg:pl-10">
        <span className="absolute left-0 top-0 hidden h-full w-px bg-border lg:block" aria-hidden />
        <span data-progress className="absolute left-0 top-0 hidden h-full w-px origin-top bg-accent lg:block" aria-hidden />
        {steps.map((s, i) => (
          <article key={s.title} data-step className="grid gap-3 rounded-2xl border border-border bg-surface p-6 lg:min-h-[60vh] lg:content-center lg:border-0 lg:bg-transparent lg:p-0">
            <span className={cn("font-mono text-sm transition-colors", i === active ? "text-accent-text" : "text-ink-3")}>0{i + 1}</span>
            <h3 className="font-display text-[clamp(1.75rem,3vw,2.5rem)] leading-tight text-ink">{s.title}</h3>
            <p className="max-w-md text-md text-ink-2">{s.body}</p>
            <div className="mt-2 rounded-xl border border-border bg-surface p-5 lg:hidden">{s.visual}</div>
          </article>
        ))}
      </div>
    </div>
  );
}
