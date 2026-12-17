import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// Teach tailwind-merge our type scale (text-xs..text-2xl are sizes, not colours) so
// `cn("text-sm", "text-ink-2")` keeps both.
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: ["xs", "sm", "base", "md", "lg", "xl", "2xl"],
      color: [
        "bg", "surface", "surface-2", "sunken", "border", "border-strong", "ink", "ink-2", "ink-3",
        "accent", "accent-hover", "accent-soft", "accent-ink", "accent-text", "ok", "ok-soft",
        "warn", "warn-soft", "err", "err-soft", "info", "info-soft", "ring", "overlay",
      ],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
