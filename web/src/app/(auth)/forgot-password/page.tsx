"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { MailCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { emailRule } from "@/lib/validation";

const schema = z.object({ email: emailRule });

export default function ForgotPasswordPage() {
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), defaultValues: { email: "" } });

  const onSubmit = form.handleSubmit(async ({ email }) => {
    setError(null);
    try {
      await unwrap(api.POST("/auth/password-reset", { body: { email } }));
      setSentTo(email);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not send the link. Try again.");
    }
  });

  if (sentTo)
    return (
      <div className="grid gap-4">
        <MailCheck className="size-8 text-ok" aria-hidden />
        <h1 className="font-display text-xl tracking-tight">Check your e-mail</h1>
        <p className="text-base text-ink-2">
          If <span className="font-medium text-ink">{sentTo}</span> has an account, a reset link is on its way. It works
          for one hour.
        </p>
        <Link href="/login" className="text-sm font-medium text-accent-text hover:underline">
          Back to sign in
        </Link>
      </div>
    );

  return (
    <div className="grid gap-8">
      <div className="grid gap-2">
        <h1 className="font-display text-xl tracking-tight">Reset your password</h1>
        <p className="text-base text-ink-3">We will e-mail you a link to choose a new one.</p>
      </div>
      <form noValidate onSubmit={onSubmit} className="grid gap-4">
        <Field label="E-mail" error={form.formState.errors.email?.message ?? error ?? undefined}>
          <Input type="email" autoComplete="email" autoFocus {...form.register("email")} />
        </Field>
        <Button type="submit" variant="primary" size="lg" loading={form.formState.isSubmitting} className="w-full">
          Send reset link
        </Button>
      </form>
      <Link href="/login" className="text-sm text-ink-3 hover:text-ink">
        Back to sign in
      </Link>
    </div>
  );
}
