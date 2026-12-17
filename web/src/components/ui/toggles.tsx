"use client";

import { Check } from "lucide-react";
import { Checkbox as C, Switch as S } from "radix-ui";
import { useId } from "react";

import { cn } from "@/lib/cn";

export function Checkbox({
  checked,
  onCheckedChange,
  label,
  disabled,
}: {
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
  label: React.ReactNode;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className="flex min-h-9 items-center gap-2.5">
      <C.Root
        id={id}
        checked={checked}
        disabled={disabled}
        onCheckedChange={(v) => onCheckedChange(v === true)}
        className={cn(
          "grid size-4 place-items-center rounded-sm border border-border-strong bg-surface",
          "transition-colors duration-[140ms] data-[state=checked]:border-ink data-[state=checked]:bg-ink",
        )}
      >
        <C.Indicator>
          <Check className="size-3 text-bg" strokeWidth={3} aria-hidden />
        </C.Indicator>
      </C.Root>
      <label htmlFor={id} className="text-base text-ink">
        {label}
      </label>
    </div>
  );
}

export function Switch({
  checked,
  onCheckedChange,
  label,
  description,
  disabled,
}: {
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
  label: React.ReactNode;
  description?: React.ReactNode;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className="flex min-h-9 items-start justify-between gap-4">
      <label htmlFor={id} className="grid gap-0.5">
        <span className="text-base text-ink">{label}</span>
        {description && <span className="text-sm text-ink-3">{description}</span>}
      </label>
      <S.Root
        id={id}
        checked={checked}
        disabled={disabled}
        onCheckedChange={onCheckedChange}
        className={cn(
          "relative mt-0.5 inline-flex h-5 w-9 shrink-0 items-center rounded-full border border-transparent",
          "bg-border-strong transition-colors duration-[220ms] data-[state=checked]:bg-accent disabled:opacity-50",
        )}
      >
        <S.Thumb
          className={cn(
            "block size-4 translate-x-0.5 rounded-full bg-white shadow-sm",
            "transition-transform duration-[220ms] ease-[var(--ease-out)] data-[state=checked]:translate-x-[18px]",
          )}
        />
      </S.Root>
    </div>
  );
}
