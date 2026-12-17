"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { api, unwrap } from "@/lib/api/client";

import { NewPasswordForm } from "../new-password-form";

function Accept() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  if (!token)
    return (
      <p className="text-base text-ink-2">
        This invitation link is incomplete. Open it from the e-mail again, or ask the person who
        invited you to send a new one. <Link href="/login" className="text-accent-text hover:underline">Sign in</Link>
      </p>
    );
  return (
    <div className="grid gap-8">
      <div className="grid gap-2">
        <h1 className="font-display text-xl tracking-tight">Join your team</h1>
        <p className="text-base text-ink-3">Choose a password to finish setting up your account.</p>
      </div>
      <NewPasswordForm
        withName
        submitLabel="Create account"
        onSubmit={async ({ name, password }) => {
          const me = await unwrap(
            api.POST("/auth/invitations/{token}/accept", { params: { path: { token } }, body: { name, password } }),
          );
          router.replace(me.home);
        }}
      />
    </div>
  );
}

export default function InvitePage() {
  return (
    <Suspense>
      <Accept />
    </Suspense>
  );
}
