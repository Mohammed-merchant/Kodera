"use client";

// Product pictures for the website, drawn in code (sharp on every screen, always like the real
// product). Each one animates when it scrolls into view (GSAP + ScrollTrigger); with reduced
// motion it simply shows its finished state.
import { BellRing, CalendarCheck2, Check, Lock, PhoneCall, ShieldCheck, Sparkles } from "lucide-react";
import { useRef } from "react";

import { cn } from "@/lib/cn";

import { gsap, MOTION_OK, useGSAP } from "./gsap";

/** Runs `build` once the element scrolls into view, only for people who allow motion. */
function useInView(build: (tl: gsap.core.Timeline, q: (s: string) => Element[]) => void, deps: unknown[] = []) {
  const root = useRef<HTMLDivElement>(null);
  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add(MOTION_OK, () => {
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

// ---------- hero: a real phone screen, one call from ring to booking ----------
// Incoming call -> Avaaz answers (timer, voice, live captions) -> lock screen notifications.
// Plays as one loop; with reduced motion it shows the call in progress, still.

const CAPTIONS = [
  { who: "Ravi", text: "Hi, can I get a haircut on Sunday?" },
  { who: "Avaaz", text: "Sure. Sunday at 3 PM with Priya is free. Shall I book it?" },
  { who: "Ravi", text: "Yes, please." },
  { who: "Avaaz", text: "Booked. We'll call you on Saturday to remind you." },
] as const;

function StatusBar({ time = "9:41" }: { time?: string }) {
  return (
    <div className="flex items-center justify-between px-6 pt-3 text-[12px] font-semibold text-white" aria-hidden>
      <span>{time}</span>
      <span className="flex items-center gap-1.5">
        <span className="flex items-end gap-[2px]">{[4, 6, 8, 10].map((h) => <span key={h} className="w-[3px] rounded-sm bg-white" style={{ height: h }} />)}</span>
        <span className="relative h-[10px] w-[20px] rounded-[3px] border border-white/70"><span className="absolute inset-[1.5px] right-[5px] rounded-[1px] bg-white" /></span>
      </span>
    </div>
  );
}

export function HeroPhone() {
  const root = useRef<HTMLDivElement>(null);
  const timer = useRef<HTMLSpanElement>(null);
  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add(MOTION_OK, () => {
      const q = gsap.utils.selector(root);
      breathe(q);
      const clock = { s: 0 };
      const tick = () => { if (timer.current) timer.current.textContent = `0:${String(Math.floor(clock.s)).padStart(2, "0")}`; };
      gsap.set(q("[data-screen='call'], [data-screen='lock']"), { autoAlpha: 0 });
      gsap.set(q("[data-caption]"), { autoAlpha: 0, y: 10 });
      gsap.set(q("[data-note]"), { autoAlpha: 0, y: -30 });
      const tl = gsap.timeline({ repeat: -1, repeatDelay: 0.6, delay: 0.5 });
      // 1. Ringing: the avatar pulses, the green button glows, then Avaaz answers.
      tl.set(clock, { s: 0, onComplete: tick })
        .fromTo(q("[data-ring]"), { scale: 1, autoAlpha: 0.5 }, { scale: 1.6, autoAlpha: 0, duration: 1, repeat: 2, ease: "power1.out" })
        .to(q("[data-accept]"), { scale: 1.12, duration: 0.25, yoyo: true, repeat: 1 }, "-=0.4")
        // 2. On the call: timer runs, captions come one at a time.
        .to(q("[data-screen='incoming']"), { autoAlpha: 0, duration: 0.35 })
        .to(q("[data-screen='call']"), { autoAlpha: 1, duration: 0.35 }, "<")
        .to(clock, { s: 24, duration: 10.5, ease: "none", onUpdate: tick }, "<");
      q("[data-caption]").forEach((c, i) => {
        tl.to(c, { autoAlpha: 1, y: 0, duration: 0.4 }, i === 0 ? "<0.6" : ">1.9");
        if (i > 0) tl.to(q("[data-caption]")[i - 1], { autoAlpha: 0, y: -10, duration: 0.3 }, "<");
      });
      // 3. Call ends: the lock screen, and what happened arrives as notifications.
      tl.to({}, { duration: 1.6 })
        .to(q("[data-screen='call']"), { autoAlpha: 0, duration: 0.4 })
        .to(q("[data-screen='lock']"), { autoAlpha: 1, duration: 0.4 }, "<")
        .to(q("[data-note]"), { autoAlpha: 1, y: 0, duration: 0.55, ease: "back.out(1.5)", stagger: 0.9 })
        .to({}, { duration: 2.6 })
        .to(q("[data-screen='lock']"), { autoAlpha: 0, duration: 0.4 })
        .set(q("[data-note]"), { autoAlpha: 0, y: -30 })
        .set(q("[data-caption]"), { autoAlpha: 0, y: 10 })
        .to(q("[data-screen='incoming']"), { autoAlpha: 1, duration: 0.4 });
    });
    return () => mm.revert();
  }, { scope: root });

  return (
    <div ref={root} className="relative mx-auto w-[300px]" role="img"
      aria-label="A call to Glow Salon: Avaaz answers, books Sunday at 3 PM and sends the booking as a notification">
      <div className="relative h-[600px] rounded-[50px] bg-[#1c1c1f] p-[10px] shadow-[0_50px_100px_-40px_rgb(22_23_26/0.55),inset_0_0_0_2px_#3a3a3f]">
        <div className="relative h-full overflow-hidden rounded-[40px] bg-[#101012]">
          <div className="absolute left-1/2 top-[10px] z-30 h-[26px] w-[92px] -translate-x-1/2 rounded-full bg-black" aria-hidden />

          {/* 1. Incoming */}
          <div data-screen="incoming" className="absolute inset-0 grid motion-reduce:hidden grid-rows-[auto_1fr_auto] bg-[radial-gradient(120%_70%_at_50%_0%,#3b2a23,#101012_70%)]">
            <StatusBar />
            <div className="grid content-start justify-items-center gap-2 pt-16 text-center text-white">
              <span className="text-[13px] text-white/60">Glow Salon · incoming</span>
              <span className="relative mt-3 grid size-20 place-items-center rounded-full bg-[#6b5a50] text-2xl font-medium">
                <span data-ring className="absolute inset-0 rounded-full border-2 border-white/60" aria-hidden />RS
              </span>
              <span className="mt-2 text-[26px] font-medium tracking-tight">Ravi Shah</span>
              <span className="text-[14px] text-white/60">mobile</span>
              <span className="mt-4 rounded-full bg-white/10 px-3 py-1 text-[12px] text-white/80">Avaaz will answer</span>
            </div>
            <div className="flex justify-between px-10 pb-14" aria-hidden>
              <span className="grid justify-items-center gap-2 text-[12px] text-white/70"><span className="grid size-16 place-items-center rounded-full bg-[#ff3b30]"><PhoneCall className="size-6 rotate-[135deg] text-white" /></span>Decline</span>
              <span className="grid justify-items-center gap-2 text-[12px] text-white/70"><span data-accept className="grid size-16 place-items-center rounded-full bg-[#34c759]"><PhoneCall className="size-6 text-white" /></span>Accept</span>
            </div>
          </div>

          {/* 2. On the call */}
          <div data-screen="call" className="absolute inset-0 grid grid-rows-[auto_auto_1fr_auto] bg-[#101012]">
            <StatusBar />
            <div className="grid justify-items-center gap-1 pt-14 text-center text-white">
              <span className="text-[24px] font-medium tracking-tight">Ravi Shah</span>
              <span className="text-[14px] tabular-nums text-white/60"><span ref={timer}>0:07</span> · Avaaz</span>
              <Wave bars={26} className="mt-6 h-12" />
            </div>
            <div className="relative mx-4 h-[112px] self-end">
              {CAPTIONS.map((c, i) => (
                <div key={i} data-caption className={cn("absolute inset-x-0 bottom-0 rounded-2xl bg-white/[0.08] p-4 text-white", i > 0 && "motion-reduce:hidden")}>
                  <span className="block text-[12px] text-white/55">{c.who}</span>
                  <span className="mt-1 block text-[15px] leading-snug">{c.text}</span>
                </div>
              ))}
            </div>
            <div className="grid grid-cols-3 gap-y-3 px-8 pb-10 pt-8 text-center text-[11px] text-white/60" aria-hidden>
              {["mute", "keypad", "speaker"].map((l) => (
                <span key={l} className="grid justify-items-center gap-1.5"><span className="size-12 rounded-full bg-white/10" />{l}</span>
              ))}
              <span className="col-start-2 grid justify-items-center"><span className="grid size-14 place-items-center rounded-full bg-[#ff3b30]"><PhoneCall className="size-5 rotate-[135deg] text-white" /></span></span>
            </div>
          </div>

          {/* 3. After the call: lock screen */}
          <div data-screen="lock" className="absolute inset-0 motion-reduce:hidden bg-[radial-gradient(90%_60%_at_30%_10%,#ff8a3d55,transparent_60%),linear-gradient(160deg,#2a2320,#101012)]">
            <StatusBar />
            <div className="grid justify-items-center pt-12 text-white">
              <span className="text-[13px] text-white/70">Sunday, 12 January</span>
              <span className="text-[64px] font-light leading-none tracking-tight">9:42</span>
            </div>
            <div className="mt-8 grid gap-2 px-3">
              {[
                { title: "Appointment booked", body: "Ravi Shah, Sunday 3 PM", icon: <CalendarCheck2 className="size-4" /> },
                { title: "Reminder call scheduled", body: "Ravi will get a call on Saturday", icon: <BellRing className="size-4" /> },
              ].map((n) => (
                <div key={n.title} data-note className="flex gap-3 rounded-[20px] bg-white/[0.14] p-3 text-white backdrop-blur-md">
                  <span className="grid size-9 shrink-0 place-items-center rounded-[9px] bg-accent text-accent-ink">{n.icon}</span>
                  <span className="grid min-w-0 leading-tight">
                    <span className="flex justify-between gap-2 text-[13px] font-semibold"><span className="truncate">{n.title}</span><span className="font-normal text-white/50">now</span></span>
                    <span className="truncate text-[13px] text-white/80">{n.body}</span>
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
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
export function DashboardVisual() {
  const root = useInView((tl, q) => {
    tl.from("[data-stat]", { y: 16, autoAlpha: 0, duration: 0.45, stagger: 0.1 })
      .from("[data-call]", { y: 12, autoAlpha: 0, duration: 0.4, stagger: 0.08 }, "-=0.2")
      .from("[data-summary]", { y: 16, autoAlpha: 0, duration: 0.5 }, "-=0.1");
    breathe(q);
  });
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
