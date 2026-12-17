"use client";

// Form controls. <Field> gives its control an id, a visible label, help text and an error that
// screen readers hear (aria-describedby, aria-invalid). Errors sit under the field they belong to.
import { createContext, forwardRef, useContext, useId } from "react";

import { cn } from "@/lib/cn";

type FieldCtx = { id: string; describedBy?: string; invalid: boolean };
const FieldContext = createContext<FieldCtx | null>(null);

function useFieldProps(props: { id?: string; "aria-describedby"?: string; "aria-invalid"?: unknown }) {
  const ctx = useContext(FieldContext);
  return {
    id: props.id ?? ctx?.id,
    "aria-describedby": props["aria-describedby"] ?? ctx?.describedBy,
    "aria-invalid": (props["aria-invalid"] ?? ctx?.invalid) ? true : undefined,
  };
}

export function Field({
  label,
  help,
  error,
  className,
  children,
  optional,
}: {
  label: React.ReactNode;
  help?: React.ReactNode;
  error?: string;
  optional?: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  const id = useId();
  const helpId = help ? `${id}-help` : undefined;
  const errId = error ? `${id}-err` : undefined;
  return (
    <FieldContext value={{ id, describedBy: [helpId, errId].filter(Boolean).join(" ") || undefined, invalid: !!error }}>
      <div className={cn("grid min-w-0 gap-1.5", className)}>
        <label htmlFor={id} className="flex items-baseline gap-2 text-sm font-medium text-ink-2">
          {label}
          {optional && <span className="text-xs font-normal text-ink-3">Optional</span>}
        </label>
        {children}
        {help && !error && (
          <p id={helpId} className="text-sm text-ink-3">
            {help}
          </p>
        )}
        {error && (
          <p id={errId} className="text-sm font-medium text-err" role="alert">
            {error}
          </p>
        )}
      </div>
    </FieldContext>
  );
}

const control = [
  "w-full rounded-md border border-border bg-surface text-base text-ink placeholder:text-ink-3",
  "transition-[border-color,box-shadow] duration-[140ms]",
  "hover:border-border-strong focus-visible:border-ring focus-visible:outline-none",
  "focus-visible:ring-[3px] focus-visible:ring-ring/25",
  "aria-[invalid=true]:border-err disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-3",
].join(" ");

export const Input = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...props }, ref) {
    return <input ref={ref} className={cn(control, "h-9 px-3", className)} {...props} {...useFieldProps(props)} />;
  },
);

export const Textarea = forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function Textarea({ className, ...props }, ref) {
    return (
      <textarea
        ref={ref}
        className={cn(control, "min-h-24 resize-y px-3 py-2 leading-relaxed", className)}
        {...props}
        {...useFieldProps(props)}
      />
    );
  },
);

export { control as controlStyles, useFieldProps };
