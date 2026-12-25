"use client";

// A phone call playing out: the agent's voice as a waveform and the conversation as it is
// said. Loops through the given calls (one per industry). With reduced motion: the first call,
// all lines shown, nothing moving.
import { PhoneCall } from "lucide-react";
import { useRef, useState } from "react";

import type { Turn } from "@/content/industries";
import { cn } from "@/lib/cn";

import { gsap, MOTION_OK, useGSAP } from "./gsap";

export type DemoCall = { label: string; business: string; turns: Turn[] };

const BARS = 28;

export function LiveCall({ calls, className }: { calls: DemoCall[]; className?: string }) {
  const root = useRef<HTMLDivElement>(null);
  const [index, setIndex] = useState(0);
  const call = calls[index % calls.length];

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add(MOTION_OK, () => {
        const q = gsap.utils.selector(root);
        // The voice: each bar breathes on its own rhythm.
        q("[data-bar]").forEach((bar: Element, i: number) => {
          gsap.fromTo(bar, { scaleY: 0.15 }, {
            scaleY: gsap.utils.random(0.35, 1),
            duration: gsap.utils.random(0.25, 0.6),
            repeat: -1, yoyo: true, ease: "sine.inOut", delay: i * 0.02,
          });
        });
        const lines = q("[data-line]");
        const tl = gsap.timeline({ onComplete: () => setIndex((n) => n + 1) });
        tl.from(q("[data-head]"), { autoAlpha: 0, y: 8, duration: 0.5 });
        lines.forEach((line: Element, n: number) => {
          const agent = line.getAttribute("data-line") === "agent";
          // The agent "thinks" before each reply, not before its greeting.
          if (agent && n > 0) tl.fromTo(q("[data-typing]"), { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.2 }).to({}, { duration: 0.7 }).to(q("[data-typing]"), { autoAlpha: 0, duration: 0.15 });
          tl.from(line, { autoAlpha: 0, y: 14, scale: 0.98, duration: 0.5, transformOrigin: agent ? "left bottom" : "right bottom" }, n === 0 ? "<0.1" : agent ? ">" : "+=0.5");
          tl.to({}, { duration: 0.9 + line.textContent!.length * 0.018 });
        });
        tl.to(q("[data-booked]"), { autoAlpha: 1, y: 0, duration: 0.5 }).to({}, { duration: 2.2 });
        tl.to(lines.concat(q("[data-booked]"), q("[data-head]")), { autoAlpha: 0, y: -10, duration: 0.45, stagger: 0.03 });
      });
      return () => mm.revert();
    },
    { scope: root, dependencies: [index], revertOnUpdate: true },
  );

  return (
    <div ref={root} className={cn("relative overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow-float)]", className)}
      role="img" aria-label={`Example call: ${call.business}`}>
      <div className="flex items-center gap-3 border-b border-border px-5 py-4">
        <span className="relative grid size-9 place-items-center rounded-full bg-accent-soft text-accent-text">
          <PhoneCall className="size-4" aria-hidden />
          <span className="absolute -right-0.5 -top-0.5 size-2.5 rounded-full border-2 border-surface bg-ok" />
        </span>
        <div data-head className="min-w-0 flex-1">
          <div className="truncate text-base font-medium text-ink">{call.business}</div>
          <div className="text-xs text-ink-3">{call.label} · answered by AI</div>
        </div>
        <span className="rounded-full bg-sunken px-2 py-0.5 font-mono text-xs text-ink-3">LIVE</span>
      </div>
      <div className="flex h-16 items-center justify-center gap-[3px] bg-surface-2 px-6" aria-hidden>
        {Array.from({ length: BARS }, (_, i) => (
          <span key={i} data-bar className="h-10 w-[3px] origin-center rounded-full bg-accent will-change-transform"
            style={{ transform: `scaleY(${0.3 + 0.6 * Math.abs(Math.sin(i * 0.7))})` }} />
        ))}
      </div>
      <div className="grid min-h-[300px] content-start gap-2.5 p-5" key={index}>
        {call.turns.map((t, i) => (
          <p key={i} data-line={t.who}
            className={cn("max-w-[85%] rounded-2xl px-3.5 py-2 text-sm leading-snug",
              t.who === "agent" ? "justify-self-start rounded-bl-sm bg-sunken text-ink" : "justify-self-end rounded-br-sm bg-ink text-bg")}>
            {t.text}
          </p>
        ))}
        <div data-typing className="invisible flex gap-1 justify-self-start rounded-2xl bg-sunken px-3 py-2.5" aria-hidden>
          {[0, 1, 2].map((d) => <span key={d} className="size-1.5 animate-pulse rounded-full bg-ink-3" style={{ animationDelay: `${d * 150}ms` }} />)}
        </div>
        <div data-booked className="invisible mt-1 flex translate-y-2 items-center gap-2 justify-self-start rounded-md border border-ok/30 bg-ok-soft px-3 py-1.5 text-xs font-medium text-ok">
          ✓ Saved to your dashboard
        </div>
      </div>
    </div>
  );
}
