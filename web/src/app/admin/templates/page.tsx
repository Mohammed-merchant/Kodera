"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { useConfirm } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { StatusBadge, StatusPill } from "@/components/ui/status";
import { Tabs } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { api, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

type Base = { id: number; version: number; body: string; status: string; note: string; created_at: string };
type TVersion = { id: number; version: number; role_prompt: string; default_greeting: string; default_actions: string[]; guard_rules: string[]; stt_hints: string; sample_instructions: string; status: string; note: string; created_at: string };
type Builtin = { role_prompt: string; default_greeting: string; default_actions: string[]; guard_rules: string[]; stt_hints: string; sample_instructions: string };
type Template = { key: string; name: string; description: string; builtin: Builtin; versions: TVersion[] };
type Prompts = { base: Base[]; builtin_rules: string; templates: Template[] };

function Versions({ rows, onPublish, write }: { rows: { version: number; status: string; note: string; created_at: string }[]; onPublish: (v: number) => void; write: boolean }) {
  if (!rows.length) return <p className="text-base text-ink-3">No versions yet. Write the first one on the left.</p>;
  return (
    <ul className="grid gap-2">
      {rows.map((v) => (
        <li key={v.version} className="flex items-center gap-3 rounded-md border border-border px-3 py-2">
          <span className="font-mono text-sm">v{v.version}</span>
          {v.status === "draft" ? <StatusPill tone="outline">Draft</StatusPill> : v.status === "published" ? <StatusPill tone="ok">Live</StatusPill> : <StatusBadge status="completed" />}
          <span className="min-w-0 flex-1 truncate text-sm text-ink-3">{v.note || fmt.dateTime(v.created_at)}</span>
          {write && v.status !== "published" && <Button size="sm" onClick={() => onPublish(v.version)}>Publish</Button>}
        </li>
      ))}
    </ul>
  );
}

export default function TemplatesPage() {
  const me = useMe().data;
  const write = can(me, "templates:write");
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [tab, setTab] = useState("base");
  const [draft, setDraft] = useState<Record<string, Record<string, string>>>({});
  const q = useQuery({ queryKey: ["admin", "prompts"], queryFn: async () => (await unwrap(api.GET("/admin/prompts"))) as unknown as Prompts });
  const refresh = (msg: string) => { qc.invalidateQueries({ queryKey: ["admin", "prompts"] }); toast.success(msg); };
  const save = useMutation({
    mutationFn: async () => {
      const d = draft[tab] ?? {};
      if (tab === "base") return unwrap(api.POST("/admin/prompts/base", { body: { body: d.body ?? current.body, note: d.note ?? "" } }));
      return unwrap(api.POST("/admin/prompts/templates/{key}/versions", {
        params: { path: { key: tab } },
        body: { role_prompt: d.role_prompt ?? current.role_prompt, default_greeting: d.default_greeting ?? current.default_greeting,
          stt_hints: d.stt_hints ?? current.stt_hints, sample_instructions: d.sample_instructions ?? current.sample_instructions,
          default_actions: latestT?.default_actions?.length ? latestT.default_actions : tpl?.builtin.default_actions ?? [],
          guard_rules: latestT?.guard_rules?.length ? latestT.guard_rules : tpl?.builtin.guard_rules ?? [], note: d.note ?? "" },
      }));
    },
    onSuccess: () => { setDraft((x) => ({ ...x, [tab]: {} })); refresh("Saved as a new draft version"); },
  });
  const publish = useMutation({
    mutationFn: (v: number) => tab === "base"
      ? unwrap(api.POST("/admin/prompts/base/{version}/publish", { params: { path: { version: v } } }))
      : unwrap(api.POST("/admin/prompts/templates/{key}/versions/{version}/publish", { params: { path: { key: tab, version: v } } })),
    onSuccess: () => refresh("Published"),
  });
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-96" />;
  const tpl = q.data.templates.find((t) => t.key === tab);
  const latestBase = q.data.base[0];
  const latestT = tpl?.versions[0];
  const current: Record<string, string> = tab === "base"
    ? { body: latestBase?.body ?? "" }
    : { role_prompt: latestT?.role_prompt ?? tpl?.builtin.role_prompt ?? "", default_greeting: latestT?.default_greeting ?? tpl?.builtin.default_greeting ?? "",
        stt_hints: latestT?.stt_hints ?? tpl?.builtin.stt_hints ?? "", sample_instructions: latestT?.sample_instructions ?? tpl?.builtin.sample_instructions ?? "" };
  const livePublished = tab === "base" ? q.data.base.some((b) => b.status === "published") : !!tpl?.versions.some((v) => v.status === "published");
  const val = (k: string) => draft[tab]?.[k] ?? current[k] ?? "";
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setDraft((x) => ({ ...x, [tab]: { ...x[tab], [k]: e.target.value } }));
  const onPublish = async (v: number) => {
    const body = tab === "clinic"
      ? "Clinic agents stop using the original receptionist prompt and use this text instead, from the next call. Test a clinic client in its Test tab first."
      : "Every client on this template uses it from the next call.";
    if (await confirm({ title: `Publish version ${v}?`, body, confirm: "Publish", danger: tab === "clinic" })) publish.mutate(v);
  };
  return (
    <>
      <PageHeader title="Prompts & templates" description="The rules every agent follows (base prompt) and the starting point for each industry." />
      <Tabs value={tab} onValueChange={setTab} aria-label="Which prompt" className="mb-4"
        items={[{ value: "base", label: "Base prompt" }, ...q.data.templates.map((t) => ({ value: t.key, label: t.name }))]} />
      <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
        <Panel title={tab === "base" ? "Base prompt" : tpl?.name} description={tab === "base" ? "Safety, call etiquette, never invent facts. Above every client's instructions." : tpl?.description}>
          <div className="grid gap-4">
            {!livePublished && (
              <p className="rounded-md border border-border bg-sunken px-3 py-2 text-sm text-ink-2">
                {tab === "base"
                  ? "Nothing published: calls get no extra platform rules. Every template already includes the built-in rules shown on the right."
                  : tab === "clinic"
                    ? "Nothing published: clinic calls use the original, tested receptionist prompt. Publishing a version here replaces it for every clinic."
                    : "Nothing published: calls use the built-in text below. Save and publish a version to change it."}
              </p>
            )}
            {tab === "base" ? (
              <Field label="Prompt"><Textarea rows={14} value={val("body")} onChange={set("body")} disabled={!write} className="font-mono text-sm" /></Field>
            ) : (
              <>
                <Field label="Role and rules for this industry"><Textarea rows={10} value={val("role_prompt")} onChange={set("role_prompt")} disabled={!write} className="font-mono text-sm" /></Field>
                <Field label="Default greeting"><Input value={val("default_greeting")} onChange={set("default_greeting")} disabled={!write} /></Field>
                <Field label="Words to help speech recognition" optional><Input value={val("stt_hints")} onChange={set("stt_hints")} disabled={!write} /></Field>
                <Field label="Example instructions shown to clients" optional><Textarea rows={3} value={val("sample_instructions")} onChange={set("sample_instructions")} disabled={!write} /></Field>
              </>
            )}
            {write && (
              <div className="flex flex-wrap items-end gap-2">
                <Field label="Note for this version" optional className="min-w-56 flex-1"><Input value={val("note")} onChange={set("note")} placeholder="What changed" /></Field>
                <Button variant="primary" loading={save.isPending} onClick={() => save.mutate()}>Save as new version</Button>
              </div>
            )}
          </div>
        </Panel>
        <div className="grid content-start gap-4">
          <Panel title="Versions" description="Only one version is live. Publishing never deletes the others.">
            <Versions write={write} onPublish={onPublish} rows={tab === "base" ? q.data.base : tpl?.versions ?? []} />
          </Panel>
          {tab === "base" && (
            <Panel title="Built-in rules" description="Part of every template except the original clinic prompt. Fixed in code.">
              <pre className="max-h-80 overflow-auto whitespace-pre-wrap font-mono text-sm text-ink-2">{q.data.builtin_rules}</pre>
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}
