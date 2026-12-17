"use client";

import { Eye, EyeOff } from "lucide-react";
import { forwardRef, useState } from "react";

import { Input } from "./field";

/** Password field with show/hide and a Caps Lock warning. */
export const PasswordInput = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  function PasswordInput(props, ref) {
    const [shown, setShown] = useState(false);
    const [caps, setCaps] = useState(false);
    return (
      <div className="grid gap-1">
        <div className="relative">
          <Input
            ref={ref}
            type={shown ? "text" : "password"}
            className="pr-10"
            onKeyUp={(e) => setCaps(e.getModifierState("CapsLock"))}
            {...props}
          />
          <button
            type="button"
            onClick={() => setShown((s) => !s)}
            aria-label={shown ? "Hide password" : "Show password"}
            aria-pressed={shown}
            className="absolute inset-y-0 right-0 grid w-10 place-items-center rounded-r-md text-ink-3 hover:text-ink"
          >
            {shown ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
          </button>
        </div>
        {caps && <p className="text-sm text-warn">Caps Lock is on.</p>}
      </div>
    );
  },
);
