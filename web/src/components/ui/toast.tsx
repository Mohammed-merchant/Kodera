"use client";

import { Toaster as Sonner, toast } from "sonner";

import { useTheme } from "@/lib/theme";

/** Toasts: bottom-right, our surfaces and borders, readable for screen readers (sonner). */
export function Toaster() {
  const { resolved } = useTheme();
  return (
    <Sonner
      theme={resolved}
      position="bottom-right"
      closeButton
      toastOptions={{
        classNames: {
          toast: "!rounded-lg !border !border-border !bg-surface !text-ink !shadow-float !font-sans",
          description: "!text-ink-3",
          error: "!text-err",
          success: "[&_[data-icon]]:!text-ok",
        },
      }}
    />
  );
}

export { toast };
