"use client";

import { Waveform } from "@/components/ui/waveform";
import { Logo } from "@/components/shell/logo";

// A fixed, hand-shaped level pattern (a short spoken phrase), not random noise.
const PHRASE = [
  0.1, 0.16, 0.34, 0.58, 0.74, 0.52, 0.3, 0.12, 0.2, 0.46, 0.82, 0.95, 0.7, 0.44, 0.26, 0.12,
  0.08, 0.18, 0.4, 0.62, 0.5, 0.36, 0.56, 0.78, 0.6, 0.32, 0.16, 0.1, 0.22, 0.38, 0.24, 0.1,
  0.06, 0.12, 0.28, 0.5, 0.66, 0.48, 0.26, 0.12,
];

export function AuthAside() {
  return (
    <aside className="dark relative hidden flex-col justify-between overflow-hidden border-r border-border bg-bg p-10 text-ink lg:flex">
      <Logo />
      <div className="grid max-w-md gap-6">
        <p className="font-mono text-xs uppercase tracking-[0.18em] text-ink-3">Inbound calls · on air</p>
        <h2 className="font-display text-[44px] leading-[1.05] tracking-tight text-balance">
          Every call answered, in the voice of your business.
        </h2>
        <Waveform levels={PHRASE} bars={PHRASE.length} className="h-12" label="A caller speaking" />
        <p className="text-md text-ink-2">
          Clinics, agencies and restaurants give their AI receptionist plain instructions. It books,
          takes messages and answers questions, and you see every word of every call here.
        </p>
      </div>
      <p className="text-sm text-ink-3">Signed-in sessions are private to you. Every change is recorded.</p>
    </aside>
  );
}
