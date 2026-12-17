// Motion tokens (PLAN.md 9.2 / 9.4). Same values as the CSS variables in globals.css.
// Only transform and opacity animate; MotionConfig reducedMotion="user" turns them off for
// people who asked their OS for less motion.
import type { Transition, Variants } from "motion/react";

export const DUR = { micro: 0.14, ui: 0.22, layout: 0.32 } as const;
export const EASE_OUT = [0.2, 0.8, 0.2, 1] as const;
export const SPRING: Transition = { type: "spring", stiffness: 380, damping: 32, mass: 0.9 };

/** Page change: fade + 6px rise. */
export const page: Variants = {
  hidden: { opacity: 0, y: 6 },
  show: { opacity: 1, y: 0, transition: { duration: DUR.ui, ease: EASE_OUT } },
};

/** Lists and card grids: children rise in, 30ms apart, at most 8 staggered. */
export const list: Variants = {
  hidden: {},
  show: { transition: { staggerChildren: 0.03, delayChildren: 0.02 } },
};
export const item: Variants = {
  hidden: { opacity: 0, y: 6 },
  show: { opacity: 1, y: 0, transition: { duration: DUR.ui, ease: EASE_OUT } },
};
