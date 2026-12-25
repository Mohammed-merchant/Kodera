"use client";

// The industries, gliding past. Two copies of the row move half their width, forever; hovering
// slows it down. Reduced motion: a still, wrapping row.
import Link from "next/link";
import { useRef } from "react";

import { INDUSTRIES } from "@/content/industries";

import { gsap, MOTION_OK, useGSAP } from "./gsap";

export function IndustryMarquee() {
  const root = useRef<HTMLDivElement>(null);
  const { contextSafe } = useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add(MOTION_OK, () => {
        gsap.to("[data-track]", { xPercent: -50, duration: 40, ease: "none", repeat: -1 });
      });
      return () => mm.revert();
    },
    { scope: root },
  );
  const speed = contextSafe((s: number) => gsap.getTweensOf("[data-track]").forEach((t) => gsap.to(t, { timeScale: s, duration: 0.6 })));
  const row = (copy: number) =>
    INDUSTRIES.map((i) => (
      <Link key={`${copy}-${i.slug}`} href={`/industries/${i.slug}`} tabIndex={copy ? -1 : undefined} aria-hidden={copy ? true : undefined}
        className="flex shrink-0 items-center gap-2 rounded-full border border-border bg-surface px-4 py-2 text-base text-ink-2 transition-colors hover:border-border-strong hover:text-ink">
        <i.icon className="size-4 text-accent-text" aria-hidden />{i.name}
      </Link>
    ));
  return (
    <div ref={root} className="overflow-hidden [mask-image:linear-gradient(90deg,transparent,#000_8%,#000_92%,transparent)]"
      onPointerEnter={() => speed(0.25)} onPointerLeave={() => speed(1)}>
      <div data-track className="flex w-max gap-3 pr-3 motion-reduce:w-auto motion-reduce:flex-wrap motion-reduce:justify-center">
        {row(0)}
        <div className="flex gap-3 motion-reduce:hidden">{row(1)}</div>
      </div>
    </div>
  );
}
