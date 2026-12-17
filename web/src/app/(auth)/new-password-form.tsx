"use client";

// Shared by "reset password" and "accept invitation": choose a password (twice), optional name.
import { zodResolver } from "@hookform/resolvers/zod";
import { AlertTriangle } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { PasswordInput } from "@/components/ui/password-input";
import { ApiError } from "@/lib/api/client";
import { passwordRule } from "@/lib/validation";

const schema = z
  .object({ name: z.string().max(100), password: passwordRule, confirm: z.string() })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "The passwords differ." });
type Values = z.infer<typeof schema>;

export function NewPasswordForm({
  withName,
  submitLabel,
  onSubmit,
}: {
  withName?: boolean;
  submitLabel: string;
  onSubmit: (v: { name: string; password: string }) => Promise<void>;
}) {
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { name: "", password: "", confirm: "" } });
  const errors = form.formState.errors;
  const submit = form.handleSubmit(async (v) => {
    try {
      await onSubmit({ name: v.name.trim(), password: v.password });
    } catch (e) {
      const err = e instanceof ApiError ? e : null;
      const field = err?.fields.password;
      if (field) form.setError("password", { message: field });
      else form.setError("root", { message: err?.message ?? "Something went wrong. Try again." });
    }
  });
  return (
    <form noValidate onSubmit={submit} className="grid gap-4">
      {errors.root && (
        <div role="alert" className="flex items-start gap-2 rounded-md border border-err/30 bg-err-soft px-3 py-2.5 text-base text-err">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
          {errors.root.message}
        </div>
      )}
      {withName && (
        <Field label="Your name" optional error={errors.name?.message}>
          <Input autoComplete="name" autoFocus {...form.register("name")} />
        </Field>
      )}
      <Field
        label="New password"
        help="At least 10 characters, mixing two of: lower case, upper case, digits, symbols."
        error={errors.password?.message}
      >
        <PasswordInput autoComplete="new-password" autoFocus={!withName} {...form.register("password")} />
      </Field>
      <Field label="Repeat the password" error={errors.confirm?.message}>
        <PasswordInput autoComplete="new-password" {...form.register("confirm")} />
      </Field>
      <Button type="submit" variant="primary" size="lg" loading={form.formState.isSubmitting} className="w-full">
        {submitLabel}
      </Button>
    </form>
  );
}
