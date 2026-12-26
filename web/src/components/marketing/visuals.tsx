"use client";

// Product pictures for the website, drawn in code (sharp on every screen, always like the real
// product). Each one animates when it scrolls into view (GSAP + ScrollTrigger); with reduced
// motion it simply shows its finished state.
import { BellRing, CalendarCheck2, Check, Lock, PhoneCall, PhoneIncoming, ShieldCheck, Sparkles, UserRoundCheck } from "lucide-react";
import { useRef } from "react";

import { cn } from "@/lib/cn";

import { gsap, MOTION_OK, useGSAP } from "./gsap";

/** Runs `build` once the element scrolls into view, only for people who allow motion. */
function useInView(build: (tl: gsap.core.Timeline, q: (s: string) => Element[]) => void, deps: unknown[] = [], still = false) {
  const root = useRef<HTMLDivElement>(null);
  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add(MOTION_OK, () => {
      if (still) return; // a quiet product shot
      const tl = gsap.timeline({ scrollTrigger: { trigger: root.current, start: "top 80%", once: true } });
      build(tl, gsap.utils.selector(root));
    });
    return () => mm.revert();
  }, { scope: root, dependencies: deps });
  return root;
}

function Wave({ bars = 22, className }: { bars?: number; className?: string }) {
  return (
    <div className={cn("flex h-8 items-center gap-[3px]", className)} aria-hidden>
      {Array.from({ length: bars }, (_, i) => (
        <span key={i} data-wave className="h-full w-[3px] origin-center rounded-full bg-accent"
          style={{ transform: `scaleY(${0.25 + 0.7 * Math.abs(Math.sin(i * 0.8))})` }} />
      ))}
    </div>
  );
}

function breathe(q: (s: string) => Element[]) {
  q("[data-wave]").forEach((bar, i) =>
    gsap.fromTo(bar, { scaleY: 0.2 }, { scaleY: gsap.utils.random(0.4, 1), duration: gsap.utils.random(0.25, 0.55), repeat: -1, yoyo: true, ease: "sine.inOut", delay: i * 0.03 }));
}

// ---------- hero: a phone on a call, with results floating around it ----------

const CALL = [
  { who: "agent", text: "Glow Salon, good morning! How can I help?" },
  { who: "caller", text: "A haircut on Sunday, please." },
  { who: "agent", text: "Sunday 3 PM with Priya works. Shall I book it?" },
  { who: "caller", text: "Yes please!" },
] as const;

export function HeroPhone() {
  const root = useRef<HTMLDivElement>(null);
  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add(MOTION_OK, () => {
      const q = gsap.utils.selector(root);
      breathe(q);
      gsap.from(q("[data-phone]"), { y: 40, autoAlpha: 0, duration: 0.9, ease: "expo.out", delay: 0.2 }); // once
      const tl = gsap.timeline({ repeat: -1, repeatDelay: 1.2, delay: 0.8 }); // the call, looping
      q("[data-bubble]").forEach((b, i) => tl.from(b, { autoAlpha: 0, y: 12, scale: 0.96, duration: 0.45 }, i === 0 ? 0 : "+=0.9"));
      tl.from(q("[data-float='booked']"), { autoAlpha: 0, x: 30, scale: 0.9, duration: 0.6, ease: "back.out(1.6)" }, "+=0.4");
      tl.from(q("[data-float='lead']"), { autoAlpha: 0, x: -30, scale: 0.9, duration: 0.6, ease: "back.out(1.6)" }, "-=0.2");
      tl.from(q("[data-float='reminder']"), { autoAlpha: 0, y: 20, scale: 0.9, duration: 0.6, ease: "back.out(1.6)" }, "-=0.2");
      tl.to({}, { duration: 2.6 });
      tl.to(q("[data-bubble], [data-float]"), { autoAlpha: 0, duration: 0.4, stagger: 0.03 });
      // Gentle float, independent of the loop.
      gsap.to(q("[data-bob]"), { y: -8, duration: 2.4, ease: "sine.inOut", repeat: -1, yoyo: true, stagger: 0.4 });
    });
    return () => mm.revert();
  }, { scope: root });

  return (
    <div ref={root} className="relative mx-auto w-full max-w-[540px] py-4" role="img" aria-label="The AI agent answering a call and booking an appointment">
      <div data-phone className="relative mx-auto w-[300px] rounded-[44px] border-[10px] border-ink bg-ink shadow-[0_40px_80px_-30px_rgb(22_23_26/0.45)]">
        <div className="absolute left-1/2 top-2 z-10 h-5 w-24 -translate-x-1/2 rounded-full bg-ink" aria-hidden />
        <div className="overflow-hidden rounded-[34px] bg-surface">
          <div className="grid justify-items-center gap-2 bg-surface-2 px-5 pb-4 pt-10">
            <span className="grid size-12 place-items-center rounded-full bg-accent-soft text-accent-text"><PhoneIncoming className="size-5" /></span>
            <span className="text-md font-semibold text-ink">Glow Salon</span>
            <span className="flex items-center gap-1.5 text-xs text-ok"><span className="size-1.5 animate-pulse rounded-full bg-ok" />AI answering · 0:24</span>
            <Wave />
          </div>
          <div className="grid min-h-[260px] content-start gap-2 p-4">
            {CALL.map((t, i) => (
              <p key={i} data-bubble className={cn("max-w-[88%] rounded-2xl px-3 py-2 text-[13px] leading-snug",
                t.who === "agent" ? "justify-self-start rounded-bl-sm bg-sunken text-ink" : "justify-self-end rounded-br-sm bg-ink text-bg")}>{t.text}</p>
            ))}
          </div>
        </div>
      </div>
      <FloatCard data-float="booked" className="right-0 top-12" icon={<CalendarCheck2 />} tone="ok" title="Booked" sub="Sun · 3:00 PM · Priya" />
      <FloatCard data-float="lead" className="left-0 top-36 hidden sm:block" icon={<UserRoundCheck />} tone="info" title="New customer" sub="Saved to contacts" />
      <FloatCard data-float="reminder" className="bottom-10 left-2 hidden sm:block" icon={<BellRing />} tone="accent" title="Reminder call" sub="Sat · 3:00 PM" />
    </div>
  );
}

const TONE = { ok: "bg-ok-soft text-ok", info: "bg-info-soft text-info", accent: "bg-accent-soft text-accent-text" } as const;

function FloatCard({ className, icon, title, sub, tone, ...rest }: { className?: string; icon: React.ReactNode; title: string; sub: string; tone: keyof typeof TONE; "data-float": string }) {
  return (
    <div {...rest} className={cn("absolute z-20", className)}>
      <div data-bob className="flex items-center gap-3 rounded-2xl border border-border bg-surface/95 px-4 py-3 shadow-[var(--shadow-float)] backdrop-blur">
        <span className={cn("grid size-9 place-items-center rounded-xl [&_svg]:size-4", TONE[tone])}>{icon}</span>
        <span className="grid leading-tight"><span className="text-sm font-semibold text-ink">{title}</span><span className="text-xs text-ink-3">{sub}</span></span>
      </div>
    </div>
  );
}

// ---------- feature pictures ----------

const Frame = ({ children, className }: { children: React.ReactNode; className?: string }) => (
  <div className={cn("relative overflow-hidden rounded-3xl border border-border bg-surface p-6 shadow-[var(--shadow-float)] sm:p-8", className)}>{children}</div>
);

/** Answers and books: a week calendar filling up. */
export function CalendarVisual() {
  const root = useInView((tl) => {
    tl.from("[data-slot]", { scale: 0.6, autoAlpha: 0, duration: 0.45, stagger: 0.12, ease: "back.out(1.8)" })
      .from("[data-toast]", { y: 20, autoAlpha: 0, duration: 0.5 }, "-=0.1");
  });
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri"];
  const booked: [number, number, string][] = [[0, 1, "Ravi"], [1, 3, "Asha"], [2, 0, "Kapoor"], [2, 2, "Meera"], [3, 1, "Dev"], [4, 3, "Sara"], [1, 0, "Lee"]];
  return (
    <Frame>
      <div ref={root} className="grid gap-4">
        <div className="flex items-center justify-between"><span className="text-base font-semibold text-ink">This week</span><span className="rounded-full bg-ok-soft px-2.5 py-1 text-xs font-medium text-ok">7 booked by AI</span></div>
        <div className="grid grid-cols-5 gap-2">
          {days.map((d, col) => (
            <div key={d} className="grid gap-2">
              <span className="text-center text-xs text-ink-3">{d}</span>
              {[0, 1, 2, 3].map((row) => {
                const b = booked.find(([c, r]) => c === col && r === row);
                return b ? (
                  <span key={row} data-slot className="grid h-11 place-items-center rounded-lg bg-accent text-xs font-medium text-accent-ink">{b[2]}</span>
                ) : <span key={row} className="h-11 rounded-lg border border-dashed border-border" />;
              })}
            </div>
          ))}
        </div>
        <div data-toast className="flex items-center gap-2 rounded-xl bg-sunken px-3 py-2.5 text-sm text-ink-2"><Check className="size-4 text-ok" />Booked while you were busy, with no double bookings.</div>
      </div>
    </Frame>
  );
}

/** Reminders and campaigns: a list being called, results flipping in. */
export function CampaignVisual() {
  const rows = [["Ravi Shah", "Answered", "ok"], ["Asha Rao", "Answered", "ok"], ["Kapoor", "Busy · retry 4 PM", "warn"], ["Meera", "Answered", "ok"], ["Dev", "On a call", "accent"]] as const;
  const root = useInView((tl) => {
    tl.from("[data-row]", { x: -16, autoAlpha: 0, duration: 0.4, stagger: 0.1 })
      .from("[data-chip]", { scale: 0.5, autoAlpha: 0, duration: 0.35, stagger: 0.12, ease: "back.out(2)" }, "-=0.3")
      .fromTo("[data-bar]", { scaleX: 0 }, { scaleX: 0.72, duration: 1.2, ease: "power2.out" }, "<");
  });
  const chip = { ok: "bg-ok-soft text-ok", warn: "bg-warn-soft text-warn", accent: "bg-accent-soft text-accent-text" };
  return (
    <Frame>
      <div ref={root} className="grid gap-4">
        <div className="flex items-center justify-between gap-3"><span className="text-base font-semibold text-ink">Saturday camp reminders</span><span className="font-mono text-sm text-ink-3">72%</span></div>
        <div className="h-2 overflow-hidden rounded-full bg-sunken"><div data-bar className="h-full origin-left rounded-full bg-accent" style={{ transform: "scaleX(0.72)" }} /></div>
        <ul className="grid gap-2">
          {rows.map(([n, s, t]) => (
            <li key={n} data-row className="flex items-center justify-between gap-3 rounded-xl bg-surface-2 px-3.5 py-2.5">
              <span className="flex items-center gap-2.5 text-sm font-medium text-ink"><PhoneCall className="size-3.5 text-ink-3" />{n}</span>
              <span data-chip className={cn("rounded-full px-2.5 py-0.5 text-xs font-medium", chip[t])}>{s}</span>
            </li>
          ))}
        </ul>
      </div>
    </Frame>
  );
}

/** The dashboard: today's calls, a recording and its AI summary. */
export function DashboardVisual({ still = false }: { still?: boolean }) {
  const root = useInView((tl, q) => {
    tl.from("[data-stat]", { y: 16, autoAlpha: 0, duration: 0.45, stagger: 0.1 })
      .from("[data-call]", { y: 12, autoAlpha: 0, duration: 0.4, stagger: 0.08 }, "-=0.2")
      .from("[data-summary]", { y: 16, autoAlpha: 0, duration: 0.5 }, "-=0.1");
    breathe(q);
  }, [], still);
  return (
    <Frame>
      <div ref={root} className="grid gap-4">
        <div className="grid grid-cols-3 gap-2">
          {[["48", "calls today"], ["19", "booked"], ["0", "missed"]].map(([n, l]) => (
            <div key={l} data-stat className="rounded-xl bg-sunken p-3"><div className="font-display text-[2rem] leading-none text-ink">{n}</div><div className="mt-1 text-xs text-ink-3">{l}</div></div>
          ))}
        </div>
        <ul className="grid gap-2">
          {[["Priya S.", "Booked", "2:14"], ["Rahul M.", "New lead", "3:02"], ["Unknown", "Message", "0:48"]].map(([n, o, d]) => (
            <li key={n} data-call className="flex items-center gap-3 rounded-xl bg-surface-2 px-3.5 py-2.5 text-sm">
              <span className="min-w-0 flex-1 font-medium text-ink">{n}</span>
              <Wave bars={12} className="h-5 opacity-70" />
              <span className="w-16 text-right text-ink-3">{o}</span>
              <span className="w-10 text-right font-mono text-xs text-ink-3">{d}</span>
            </li>
          ))}
        </ul>
        <div data-summary className="flex gap-3 rounded-xl border border-border px-3.5 py-3 text-sm text-ink-2">
          <Sparkles className="mt-0.5 size-4 shrink-0 text-accent-text" />Priya booked a haircut and colour for Sunday 3 PM. Happy, no questions left.
        </div>
      </div>
    </Frame>
  );
}

/** Security: a shield and what protects the data. */
export function SecurityVisual() {
  const root = useInView((tl) => {
    tl.from("[data-shield]", { scale: 0.7, autoAlpha: 0, duration: 0.6, ease: "back.out(1.7)" })
      .from("[data-lock]", { y: 14, autoAlpha: 0, duration: 0.4, stagger: 0.1 }, "-=0.2");
  });
  return (
    <Frame className="bg-ink text-bg">
      <div ref={root} className="grid justify-items-center gap-6 py-4">
        <span data-shield className="grid size-20 place-items-center rounded-3xl bg-accent text-accent-ink"><ShieldCheck className="size-10" /></span>
        <div className="flex flex-wrap justify-center gap-2">
          {["AES-256 encryption", "Two-step sign-in", "Access log", "Auto sign-out", "Auto-delete old data", "Role permissions"].map((t) => (
            <span key={t} data-lock className="flex items-center gap-1.5 rounded-full border border-bg/15 bg-bg/5 px-3 py-1.5 text-sm"><Lock className="size-3.5 text-accent" />{t}</span>
          ))}
        </div>
      </div>
    </Frame>
  );
}
