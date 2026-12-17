"use client";

import { Check, ChevronDown } from "lucide-react";
import { Select as S } from "radix-ui";

import { cn } from "@/lib/cn";

import { controlStyles, useFieldProps } from "./field";

export type Option = { value: string; label: React.ReactNode; disabled?: boolean };

/** A styled single-choice select (Radix: keyboard, typeahead, screen readers). */
export function Select({
  value,
  onValueChange,
  options,
  placeholder = "Choose…",
  className,
  disabled,
  "aria-label": ariaLabel,
  id,
}: {
  value?: string;
  onValueChange: (v: string) => void;
  options: Option[];
  placeholder?: string;
  className?: string;
  disabled?: boolean;
  "aria-label"?: string;
  id?: string;
}) {
  const field = useFieldProps({ id });
  return (
    <S.Root value={value} onValueChange={onValueChange} disabled={disabled}>
      <S.Trigger
        {...field}
        aria-label={ariaLabel}
        className={cn(controlStyles, "flex h-9 items-center justify-between gap-2 px-3 text-left data-[placeholder]:text-ink-3", className)}
      >
        <S.Value placeholder={placeholder} />
        <S.Icon>
          <ChevronDown className="size-4 text-ink-3" aria-hidden />
        </S.Icon>
      </S.Trigger>
      <S.Portal>
        <S.Content
          position="popper"
          sideOffset={4}
          className={cn(
            "z-50 max-h-[var(--radix-select-content-available-height)] min-w-[var(--radix-select-trigger-width)]",
            "overflow-hidden rounded-lg border border-border bg-surface shadow-float",
          )}
        >
          <S.Viewport className="p-1">
            {options.map((o) => (
              <S.Item
                key={o.value}
                value={o.value}
                disabled={o.disabled}
                className={cn(
                  "relative flex h-8 cursor-pointer select-none items-center rounded-md pl-7 pr-3 text-base text-ink outline-none",
                  "data-[highlighted]:bg-sunken data-[disabled]:opacity-50",
                )}
              >
                <S.ItemIndicator className="absolute left-2">
                  <Check className="size-3.5 text-accent-text" aria-hidden />
                </S.ItemIndicator>
                <S.ItemText>{o.label}</S.ItemText>
              </S.Item>
            ))}
          </S.Viewport>
        </S.Content>
      </S.Portal>
    </S.Root>
  );
}
