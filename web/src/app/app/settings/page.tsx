"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { ChangePasswordDialog } from "@/components/shell/account-menu";
import { TwoStepDialog } from "@/components/shell/two-step";
import { Button } from "@/components/ui/button";
import { ErrorState, KeyValue, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { Field, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";

type Profile = { name: string; slug: string; industry: string; contact_email: string; timezone: string; plan_key: string; recording_retention_days: number; transcript_retention_days: number };
// How long data is kept (app/services/retention.py); 0 = until deleted by hand.
const KEEP = [
  { value: "0", label: "Until deleted by hand" }, { value: "30", label: "30 days" }, { value: "90", label: "90 days" },
  { value: "180", label: "6 months" }, { value: "365", label: "1 year" }, { value: "730", label: "2 years" }, { value: "2555", label: "7 years" },
];
const TZ = ["Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Europe/London", "America/New_York", "America/Chicago", "America/Los_Angeles"].map((z) => ({ value: z, label: z.replace("_", " ") }));

export default function AccountPage() {
  const me = useMe().data;
  const qc = useQueryClient();
  const write = can(me, "profile:write");
  const [pw, setPw] = useState(false);
  const [twoStep, setTwoStep] = useState(false);
  const [draft, setDraft] = useState<Partial<Profile> | null>(null);
  const [err, setErr] = useState<Record<string, string>>({});
  const q = useQuery({ queryKey: ["tenant", "profile"], queryFn: async () => (await unwrap(api.GET("/tenant/profile"))) as unknown as Profile });
  const save = useMutation({
    meta: { silent: true },
    mutationFn: () => unwrap(api.PATCH("/tenant/profile", { body: draft ?? {} })),
    onSuccess: () => { qc.invalidateQueries(); setDraft(null); setErr({}); toast.success("Business profile saved"); },
    onError: (e) => setErr(e instanceof ApiError ? { ...e.fields, _: e.message } : { _: "Could not save." }),
  });
  const [keep, setKeep] = useState<{ recording_retention_days?: number; transcript_retention_days?: number } | null>(null);
  const saveKeep = useMutation({
    mutationFn: () => unwrap(api.PATCH("/tenant/profile", { body: keep ?? {} })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant", "profile"] }); setKeep(null); toast.success("Data retention saved"); },
  });
  const p = q.data;
  const v = { ...p, ...draft } as Profile;
  const k = { ...p, ...keep } as Profile;
  return (
    <>
      <PageHeader title="Account" description="Your business profile and your sign-in." />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !p ? <Skeleton className="h-72" /> : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title="Business profile" description={write ? undefined : "Only the owner can change these."}
            actions={write && <Button size="sm" variant="primary" disabled={!draft} loading={save.isPending} onClick={() => save.mutate()}>Save</Button>}>
            <div className="grid gap-4">
              {err._ && !err.timezone && <p role="alert" className="text-base text-err">{err._}</p>}
              <Field label="Business name"><Input disabled={!write} value={v.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Field>
              <Field label="Billing e-mail"><Input disabled={!write} type="email" value={v.contact_email} onChange={(e) => setDraft({ ...draft, contact_email: e.target.value })} /></Field>
              <Field label="Time zone" error={err.timezone} help="Times on every page and your opening hours use it."><Select disabled={!write} value={v.timezone} options={TZ} onValueChange={(z) => setDraft({ ...draft, timezone: z })} /></Field>
              <KeyValue items={[["Account id", <span key="s" className="font-mono">{p.slug}</span>], ["Industry", <span key="i" className="capitalize">{p.industry.replace("_", " ")}</span>], ["Plan", <span key="p" className="capitalize">{p.plan_key}</span>]]} />
            </div>
          </Panel>
          <Panel title="Security">
            <div className="grid gap-4">
              <KeyValue items={[["Signed in as", me?.email ?? ""]]} />
              <Button className="justify-self-start" onClick={() => setPw(true)}><KeyRound />Change password</Button>
              <KeyValue items={[["Two-step sign-in", me?.two_factor ? "On" : "Off"]]} />
              <Button className="justify-self-start" onClick={() => setTwoStep(true)}><ShieldCheck />{me?.two_factor ? "Switch off two-step sign-in" : "Set up two-step sign-in"}</Button>
            </div>
          </Panel>
          <Panel title="Data retention" className="lg:col-span-2"
            description="Older data is deleted automatically every night. Calls stay in your call list and usage, without the deleted parts."
            actions={write && <Button size="sm" variant="primary" disabled={!keep} loading={saveKeep.isPending} onClick={() => saveKeep.mutate()}>Save</Button>}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Keep call recordings" help={write ? undefined : "Only the owner can change this."}>
                <Select disabled={!write} value={String(k.recording_retention_days ?? 0)} options={KEEP}
                  onValueChange={(d) => setKeep({ ...keep, recording_retention_days: Number(d) })} />
              </Field>
              <Field label="Keep call details" help="Transcripts, AI summaries and callers' numbers.">
                <Select disabled={!write} value={String(k.transcript_retention_days ?? 0)} options={KEEP}
                  onValueChange={(d) => setKeep({ ...keep, transcript_retention_days: Number(d) })} />
              </Field>
            </div>
          </Panel>
        </div>
      )}
      <ChangePasswordDialog open={pw} onOpenChange={setPw} />
      <TwoStepDialog open={twoStep} onOpenChange={setTwoStep} on={!!me?.two_factor} />
    </>
  );
}
