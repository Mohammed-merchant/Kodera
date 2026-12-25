"use client";

// Automatic sign-out (HIPAA automatic logoff): after `minutes` without using the dashboard, the
// session ends. Only the person's own input counts (live pages refreshing themselves do not).
// The last activity is shared through localStorage, so working in one tab keeps every tab open.
// Two minutes before, a warning asks to stay signed in. The server refuses sessions not renewed
// for longer, for a closed laptop (app/services/auth.py idle_expired).
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { api, hardNavigate } from "@/lib/api/client";

const KEY = "kd_last_activity";
const WARN_MS = 2 * 60_000;
const EVENTS = ["pointerdown", "pointermove", "keydown", "wheel", "touchstart", "scroll"] as const;

function lastActivity(fallback: number): number {
  try {
    return Number(window.localStorage.getItem(KEY)) || fallback;
  } catch {
    return fallback;
  }
}

function markActivity() {
  try {
    window.localStorage.setItem(KEY, String(Date.now()));
  } catch {
    // private mode: this tab still counts its own activity below
  }
}

export function IdleGuard({ minutes }: { minutes: number }) {
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null);
  const warning = useRef(false);
  const ownLast = useRef(0);

  useEffect(() => {
    if (!minutes) return;
    const limit = minutes * 60_000;
    let lastWrite = 0;
    ownLast.current = Date.now();
    markActivity();
    const onActivity = () => {
      if (warning.current) return; // while warned, only "Stay signed in" counts
      const now = Date.now();
      ownLast.current = now;
      if (now - lastWrite > 5_000) { lastWrite = now; markActivity(); }
    };
    EVENTS.forEach((e) => window.addEventListener(e, onActivity, { passive: true }));
    const timer = window.setInterval(() => {
      const idle = Date.now() - Math.max(lastActivity(ownLast.current), ownLast.current);
      if (idle >= limit) {
        window.clearInterval(timer);
        void api.POST("/auth/logout").catch(() => undefined).finally(() => hardNavigate("/login?reason=idle"));
      } else if (idle >= limit - WARN_MS) {
        warning.current = true;
        setSecondsLeft(Math.ceil((limit - idle) / 1000));
      } else if (warning.current) {
        warning.current = false; // another tab was used
        setSecondsLeft(null);
      }
    }, 1_000);
    return () => {
      window.clearInterval(timer);
      EVENTS.forEach((e) => window.removeEventListener(e, onActivity));
    };
  }, [minutes]);

  const stay = () => {
    warning.current = false;
    ownLast.current = Date.now();
    markActivity();
    setSecondsLeft(null);
  };
  const mins = secondsLeft === null ? 0 : Math.floor(secondsLeft / 60);
  const secs = secondsLeft === null ? 0 : secondsLeft % 60;
  return (
    <Dialog open={secondsLeft !== null} onOpenChange={(o) => { if (!o) stay(); }}
      title="Are you still there?"
      description="For patient privacy, you are signed out automatically when the dashboard is not used."
      footer={<Button variant="primary" autoFocus onClick={stay}>Stay signed in</Button>}>
      <p className="text-base text-ink-2" aria-live="polite">
        Signing out in <span className="font-mono tabular font-semibold text-ink">{mins}:{String(secs).padStart(2, "0")}</span>
      </p>
    </Dialog>
  );
}
