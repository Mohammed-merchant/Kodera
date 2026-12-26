"use client";

// Page motion, kept to one moment: the hero headline's lines rise in on load (data-split-now,
// SplitText). Nothing else on the page moves by itself (frontend-design: one orchestrated
// moment beats scattered fade-ups); the hero's voice wave is its own component. Each page
// wraps itself in this, so it starts only after that page is hydrated. Reduced motion: still.
import { useRef } from "react";

import { gsap, MOTION_OK, SplitText, useGSAP } from "./gsap";

export function MarketingMotion({ children }: { children: React.ReactNode }) {
  const root = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add(MOTION_OK, () => {
        gsap.utils.selector(root)("[data-split-now]").forEach((el: Element) => {
          SplitText.create(el, {
            type: "lines",
            mask: "lines",
            autoSplit: true,
            onSplit: (self) =>
              gsap.from(self.lines, { yPercent: 105, duration: 1.1, ease: "expo.out", stagger: 0.09, delay: 0.1 }),
          });
        });
      });
      return () => mm.revert();
    },
    { scope: root },
  );

  return <div ref={root}>{children}</div>;
}
