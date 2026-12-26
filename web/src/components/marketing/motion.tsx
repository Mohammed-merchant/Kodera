"use client";

// The scroll animations of one page (each page wraps itself in this, so they start only
// after that page is hydrated), driven by data attributes in server-rendered
// markup (so pages stay server components and the text is in the HTML for search engines):
//   data-split    heading: lines rise out of a mask (SplitText, re-split on font load / resize)
//   data-reveal   fades up when it scrolls into view (batched)
//   data-count    number counts up from 0 when seen (the element's text is the final value)
//   data-parallax="0.15"  drifts slower than the page
// With reduced motion nothing moves and everything is simply there.
import { useRef } from "react";

import { gsap, MOTION_OK, ScrollTrigger, SplitText, useGSAP } from "./gsap";

export function MarketingMotion({ children }: { children: React.ReactNode }) {
  const root = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add(MOTION_OK, () => {
        const q = gsap.utils.selector(root);

        q("[data-split]").forEach((el: Element) => {
          const hero = el.hasAttribute("data-split-now");
          SplitText.create(el, {
            type: "lines",
            mask: "lines",
            autoSplit: true,
            onSplit: (self) =>
              gsap.from(self.lines, {
                yPercent: 105,
                duration: 1,
                ease: "expo.out",
                stagger: 0.08,
                delay: hero ? 0.1 : 0,
                scrollTrigger: hero ? undefined : { trigger: el, start: "top 85%", once: true },
              }),
          });
        });

        const items = q("[data-reveal]");
        gsap.set(items, { autoAlpha: 0, y: 28 });
        ScrollTrigger.batch(items, {
          start: "top 88%",
          once: true,
          onEnter: (batch) => gsap.to(batch, { autoAlpha: 1, y: 0, stagger: 0.08, overwrite: true }),
        });

        q("[data-count]").forEach((el: Element) => {
          const end = Number(el.getAttribute("data-count"));
          const box = { v: 0 };
          gsap.to(box, {
            v: end,
            duration: 1.4,
            ease: "power2.out",
            snap: { v: 1 },
            onUpdate: () => { el.textContent = String(box.v); },
            scrollTrigger: { trigger: el, start: "top 90%", once: true },
          });
        });

        q("[data-parallax]").forEach((el: Element) => {
          const speed = Number(el.getAttribute("data-parallax")) || 0.15;
          gsap.to(el, {
            yPercent: -100 * speed,
            ease: "none",
            scrollTrigger: { trigger: el, start: "top bottom", end: "bottom top", scrub: true },
          });
        });
      });
      // Fonts change line breaks: measure again once they are in.
      document.fonts?.ready.then(() => ScrollTrigger.refresh());
      return () => mm.revert();
    },
    { scope: root },
  );

  return <div ref={root}>{children}</div>;
}
