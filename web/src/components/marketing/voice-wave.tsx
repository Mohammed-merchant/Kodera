"use client";

// The page's one self-playing moment: the brand's wave (guide, section 05) as a live call. The
// lines swell while someone speaks and settle in the pauses, and the words appear beneath.
// Drawn on an SVG from a few numbers each frame (GSAP ticker); reduced motion shows a still
// wave and the first exchange.
import { useRef, useState } from "react";

import { gsap, MOTION_OK, useGSAP } from "./gsap";

const LINES = 9;
const W = 1200;
const H = 260;

const CALL = [
  { who: "Caller", text: "Hi, can I get a haircut on Sunday?" },
  { who: "Avaaz", text: "Of course. Sunday at 3 with Priya is free. Shall I book it?" },
  { who: "Caller", text: "Yes, please." },
  { who: "Avaaz", text: "Done. You'll get a reminder call on Saturday." },
];

function path(k: number, amp: number, phase: number) {
  let d = "";
  for (let x = 0; x <= W; x += 10) {
    const t = (x - W / 2 - k * 16) / 190;
    const env = Math.exp(-t * t);
    const y = H / 2 - Math.sin(t * 2.4 + phase + k * 0.18) * env * amp * (H / 2 - 18 - k * 7);
    d += `${x === 0 ? "M" : "L"}${x},${y.toFixed(1)}`;
  }
  return d;
}

export function VoiceWave() {
  const root = useRef<HTMLDivElement>(null);
  const [line, setLine] = useState(0);

  useGSAP(() => {
    const paths = gsap.utils.toArray<SVGPathElement>("[data-line]", root.current);
    const draw = (amp: number, phase: number) => paths.forEach((p, k) => p.setAttribute("d", path(k, amp, phase)));
    draw(0.55, 0);
    const mm = gsap.matchMedia();
    mm.add(MOTION_OK, () => {
      const s = { amp: 0.12, phase: 0, jitter: 0 };
      const tick = () => {
        s.phase += 0.045;
        draw(s.amp + Math.sin(s.phase * 3.1) * s.jitter, s.phase);
      };
      gsap.ticker.add(tick);
      const tl = gsap.timeline({ repeat: -1 });
      CALL.forEach((turn, i) => {
        const speak = 1.4 + turn.text.length * 0.035;
        tl.call(() => setLine(i))
          .to(s, { amp: 0.95, jitter: 0.12, duration: 0.35, ease: "power2.out" })
          .to(s, { amp: 0.7, duration: speak, ease: "sine.inOut", yoyo: true, repeat: 1 })
          .to(s, { amp: 0.12, jitter: 0, duration: 0.5, ease: "power2.inOut" })
          .to({}, { duration: 0.7 });
      });
      return () => gsap.ticker.remove(tick);
    });
    return () => mm.revert();
  }, { scope: root });

  const turn = CALL[line];
  return (
    <div ref={root} className="grid gap-8">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="h-[200px] w-full sm:h-[260px]" aria-hidden>
        {Array.from({ length: LINES }, (_, k) => (
          <path key={k} data-line fill="none" stroke="#ff6a13" strokeWidth={k === 0 ? 3 : 1.4}
            strokeLinecap="round" opacity={k === 0 ? 1 : 0.75 - k * 0.07} />
        ))}
      </svg>
      <p className="mx-auto min-h-[5.5rem] max-w-4xl text-balance text-center" aria-live="polite">
        <span className="block text-sm text-[#a59b93]">{turn.who}</span>
        <span key={line} className="block text-[clamp(1.35rem,2.6vw,2rem)] font-medium leading-snug text-[#fff8f2] motion-safe:animate-[fade_0.5s_ease-out]">
          {turn.text}
        </span>
      </p>
    </div>
  );
}
