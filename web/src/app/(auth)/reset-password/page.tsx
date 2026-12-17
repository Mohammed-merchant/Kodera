"use client";

import { CheckCircle2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { api, unwrap } from "@/lib/api/client";

import { NewPasswordForm } from "../new-password-form";

function Reset() {
  const token = useSearchParams().get("token") ?? "";
  const [done, setDone] = useState(false);
  if (!token)
    return (
      <p className="text-base text-ink-2">
        This link is incomplete. Open the link from the e-mail again, or{" "}
        <Link href="/forgot-password" className="text-accent-text hover:underline">ask for a new one</Link>.
      </p>
    );
  if (done)
    return (
      <div className="grid gap-4">
        <CheckCircle2 className="size-8 text-ok" aria-hidden />
        <h1 className="font-display text-xl tracking-tight">Password changed</h1>
        <p className="text-base text-ink-2">Every other browser was signed out. Sign in with the new password.</p>
        <Link href="/login" className="text-sm font-medium text-accent-text hover:underline">Sign in</Link>
      </div>
    );
  return (
    <div className="grid gap-8">
      <h1 className="font-display text-xl tracking-tight">Choose a new password</h1>
      <NewPasswordForm
        submitLabel="Change password"
        onSubmit={async ({ password }) => {
          await unwrap(api.POST("/auth/password-reset/confirm", { body: { token, password } }));
          setDone(true);
        }}
      />
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense>
      <Reset />
    </Suspense>
  );
}
