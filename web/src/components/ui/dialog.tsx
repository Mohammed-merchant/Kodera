"use client";

// Dialog, Sheet (side panel) and confirm(). Radix handles focus trapping, Escape, scroll lock and
// labelling; Motion springs them in and they leave faster than they arrive.
import { X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { Dialog as D } from "radix-ui";
import { createContext, useCallback, useContext, useRef, useState } from "react";

import { cn } from "@/lib/cn";
import { DUR, SPRING } from "@/lib/motion";

import { Button, IconButton } from "./button";

const overlay = (
  <D.Overlay asChild forceMount>
    <motion.div
      className="fixed inset-0 z-40 bg-overlay"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, transition: { duration: DUR.micro } }}
    />
  </D.Overlay>
);

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  className,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: React.ReactNode;
  description?: React.ReactNode;
  children?: React.ReactNode;
  footer?: React.ReactNode;
  className?: string;
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <D.Portal forceMount>
            {overlay}
            <D.Content asChild forceMount>
              <motion.div
                className={cn(
                  "fixed left-1/2 top-[12vh] z-50 w-[min(520px,calc(100vw-24px))] -translate-x-1/2",
                  "rounded-lg border border-border bg-surface shadow-float focus:outline-none",
                  className,
                )}
                initial={{ opacity: 0, y: 8, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1, transition: SPRING }}
                exit={{ opacity: 0, y: 4, scale: 0.98, transition: { duration: DUR.micro } }}
              >
                <div className="flex items-start gap-3 border-b border-border px-5 py-4">
                  <div className="min-w-0 flex-1">
                    <D.Title className="text-md font-semibold text-ink">{title}</D.Title>
                    {description ? (
                      <D.Description className="mt-1 text-base text-ink-3">{description}</D.Description>
                    ) : (
                      <D.Description className="sr-only">{title}</D.Description>
                    )}
                  </div>
                  <D.Close asChild>
                    <IconButton label="Close" size="icon-sm">
                      <X />
                    </IconButton>
                  </D.Close>
                </div>
                {children && <div className="max-h-[60vh] overflow-y-auto px-5 py-4">{children}</div>}
                {footer && (
                  <div className="flex justify-end gap-2 border-t border-border px-5 py-3">{footer}</div>
                )}
              </motion.div>
            </D.Content>
          </D.Portal>
        )}
      </AnimatePresence>
    </D.Root>
  );
}

/** A panel that slides in from the right: details of a call, a contact, an appointment. */
export function Sheet({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  width = 560,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: React.ReactNode;
  description?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
  width?: number;
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <D.Portal forceMount>
            {overlay}
            <D.Content asChild forceMount>
              <motion.aside
                style={{ width: `min(${width}px, 100vw)` }}
                className="fixed inset-y-0 right-0 z-50 flex flex-col border-l border-border bg-surface shadow-float focus:outline-none"
                initial={{ x: "100%" }}
                animate={{ x: 0, transition: SPRING }}
                exit={{ x: "100%", transition: { duration: DUR.ui, ease: [0.4, 0, 1, 1] } }}
              >
                <div className="flex h-14 shrink-0 items-center gap-3 border-b border-border px-5">
                  <div className="min-w-0 flex-1">
                    <D.Title className="truncate text-md font-semibold text-ink">{title}</D.Title>
                    <D.Description className={description ? "truncate text-sm text-ink-3" : "sr-only"}>
                      {description ?? title}
                    </D.Description>
                  </div>
                  <D.Close asChild>
                    <IconButton label="Close panel" size="icon-sm">
                      <X />
                    </IconButton>
                  </D.Close>
                </div>
                <div className="flex-1 overflow-y-auto px-5 py-5">{children}</div>
                {footer && <div className="flex shrink-0 gap-2 border-t border-border px-5 py-3">{footer}</div>}
              </motion.aside>
            </D.Content>
          </D.Portal>
        )}
      </AnimatePresence>
    </D.Root>
  );
}

// ---------- confirm(): await a yes/no for destructive actions ----------

type ConfirmOpts = { title: string; body?: React.ReactNode; confirm?: string; danger?: boolean };
const ConfirmContext = createContext<(o: ConfirmOpts) => Promise<boolean>>(async () => false);

export function ConfirmProvider({ children }: { children: React.ReactNode }) {
  const [opts, setOpts] = useState<ConfirmOpts | null>(null);
  const resolver = useRef<(v: boolean) => void>(() => {});
  const ask = useCallback((o: ConfirmOpts) => {
    setOpts(o);
    return new Promise<boolean>((resolve) => (resolver.current = resolve));
  }, []);
  const close = (v: boolean) => {
    resolver.current(v);
    setOpts(null);
  };
  return (
    <ConfirmContext value={ask}>
      {children}
      <Dialog
        open={!!opts}
        onOpenChange={(o) => !o && close(false)}
        title={opts?.title ?? ""}
        description={opts?.body}
        footer={
          <>
            <Button onClick={() => close(false)}>Cancel</Button>
            <Button variant={opts?.danger === false ? "primary" : "danger-solid"} onClick={() => close(true)} autoFocus>
              {opts?.confirm ?? "Confirm"}
            </Button>
          </>
        }
      />
    </ConfirmContext>
  );
}

export const useConfirm = () => useContext(ConfirmContext);
