"use client";

// Two-step sign-in for your own account: set up (password -> QR code -> first code) or switch
// off (password + a current code). Opened from the account menu and from Settings.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import QRCode from "qrcode";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { PasswordInput } from "@/components/ui/password-input";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";

type Setup = { secret: string; uri: string };

const onlyDigits = (v: string) => v.replace(/\D/g, "").slice(0, 6);

export function TwoStepDialog({ open, onOpenChange: setOpen, on }: { open: boolean; onOpenChange: (o: boolean) => void; on: boolean }) {
  const qc = useQueryClient();
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [setup, setSetup] = useState<Setup | null>(null);
  const [qr, setQr] = useState("");
  const [error, setError] = useState("");

  // Closing forgets everything typed (the password and the secret are never kept around).
  const onOpenChange = (o: boolean) => {
    if (!o) { setPassword(""); setCode(""); setSetup(null); setQr(""); setError(""); }
    setOpen(o);
  };

  const fail = (e: unknown) => setError(e instanceof ApiError ? e.message : "Something went wrong. Try again.");
  const done = (msg: string) => { qc.invalidateQueries({ queryKey: ["me"] }); toast.success(msg); onOpenChange(false); };
  const start = useMutation({
    mutationFn: () => unwrap(api.POST("/auth/two-factor/setup", { body: { password } })),
    meta: { silent: true },
    onSuccess: (s) => {
      setError(""); setSetup(s);
      QRCode.toDataURL(s.uri, { margin: 1, width: 192 }).then(setQr, () => setQr(""));
    },
    onError: fail,
  });
  const enable = useMutation({
    mutationFn: () => unwrap(api.POST("/auth/two-factor/enable", { body: { code } })),
    meta: { silent: true },
    onSuccess: () => done("Two-step sign-in is on. You will need a code at every sign-in."),
    onError: fail,
  });
  const disable = useMutation({
    mutationFn: () => unwrap(api.POST("/auth/two-factor/disable", { body: { password, code } })),
    meta: { silent: true },
    onSuccess: () => done("Two-step sign-in is off."),
    onError: fail,
  });

  const codeField = (
    <Field label="6-digit code from the app">
      <Input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
        onChange={(e) => setCode(onlyDigits(e.target.value))} className="font-mono tracking-widest" />
    </Field>
  );
  const alert = error && <p role="alert" className="text-sm text-err">{error}</p>;

  if (on) {
    return (
      <Dialog open={open} onOpenChange={onOpenChange} title="Switch off two-step sign-in"
        description="Your account is then protected by the password only."
        footer={<><Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="danger-solid" loading={disable.isPending} disabled={!password || code.length !== 6} onClick={() => disable.mutate()}>Switch off</Button></>}>
        <div className="grid gap-4">
          <Field label="Password"><PasswordInput autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          {codeField}
          {alert}
        </div>
      </Dialog>
    );
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Set up two-step sign-in"
      description={setup ? "Scan the code with Google Authenticator, Microsoft Authenticator or Authy, then type the 6 digits it shows." : "Every sign-in will then also need a code from an app on your phone."}
      footer={setup
        ? <><Button onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" loading={enable.isPending} disabled={code.length !== 6} onClick={() => enable.mutate()}>Switch on</Button></>
        : <><Button onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" loading={start.isPending} disabled={!password} onClick={() => start.mutate()}>Continue</Button></>}>
      <div className="grid gap-4">
        {!setup ? (
          <Field label="Your password" help="To confirm it is you.">
            <PasswordInput autoComplete="current-password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
        ) : (
          <>
            <div className="grid justify-items-center gap-2">
              {/* eslint-disable-next-line @next/next/no-img-element -- a generated data: URL */}
              {qr ? <img src={qr} alt="QR code for your authenticator app" width={192} height={192} className="rounded-md border border-border bg-white p-1" />
                : <div className="size-48 rounded-md border border-border bg-sunken" aria-hidden />}
              <p className="text-center text-sm text-ink-3">Cannot scan? In the app choose “Enter a setup key” and type:</p>
              <code className="select-all break-all rounded bg-sunken px-2 py-1 font-mono text-sm">{setup.secret}</code>
            </div>
            {codeField}
          </>
        )}
        {alert}
      </div>
    </Dialog>
  );
}
