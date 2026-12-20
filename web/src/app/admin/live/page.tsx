"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { PhoneOff, Radio } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { Sheet, useConfirm } from "@/components/ui/dialog";
import { LivePulse } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { Waveform } from "@/components/ui/waveform";
import { api, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { cn } from "@/lib/cn";
import { fmt } from "@/lib/format";

type LiveCall = { call_sid: string; tenant: string; caller: string; started_at: string | null };
type Live = { items: LiveCall[]; redis_ok: boolean };
type Turn = { role: string; text: string; at: string | null };

function Transcript({ call, onEnd }: { call: LiveCall; onEnd: () => void }) {
  const q = useQuery({
    queryKey: ["admin", "live-transcript", call.call_sid],
    queryFn: async () => (await unwrap(api.GET("/admin/live/calls/{call_sid}/transcript", { params: { path: { call_sid: call.call_sid } } }))) as unknown as { turns: Turn[] },
    refetchInterval: 2000,
  });
  const turns = q.data?.turns ?? [];
  // Waveform from the real conversation: one bar per turn, height from how much was said.
  const levels = turns.slice(-32).map((t) => Math.min(1, 0.15 + t.text.length / 160));
  return (
    <div className="grid gap-4">
      <div className="flex items-center gap-3"><LivePulse /><Waveform levels={levels} bars={32} label="Turns of this call" /></div>
      {turns.length === 0 ? <p className="text-base text-ink-3">Waiting for the first words…</p> : (
        <ol className="grid gap-2">
          {turns.map((t, i) => (
            <li key={i} className={cn("max-w-[85%] rounded-lg px-3 py-2 text-base", t.role === "agent" ? "justify-self-start bg-sunken" : "justify-self-end bg-accent-soft")}>
              <div className="mb-0.5 font-mono text-[11px] uppercase tracking-wider text-ink-3">{t.role === "agent" ? "Agent" : "Caller"}</div>
              {t.text}
            </li>
          ))}
        </ol>
      )}
      <Button variant="danger" onClick={onEnd}><PhoneOff />End this call</Button>
    </div>
  );
}

export default function LivePage() {
  const me = useMe().data;
  const confirm = useConfirm();
  const [open, setOpen] = useState<LiveCall | null>(null);
  const q = useQuery({
    queryKey: ["admin", "live"],
    queryFn: async () => (await unwrap(api.GET("/admin/live/calls"))) as unknown as Live,
    refetchInterval: 5000,
  });
  const end = useMutation({
    mutationFn: (sid: string) => unwrap(api.POST("/admin/live/calls/{call_sid}/end", { params: { path: { call_sid: sid } } })),
    onSuccess: (r) => toast.success((r as { ok?: boolean }).ok ? "Ending the call" : "The call already ended"),
  });
  const askEnd = async (c: LiveCall) => {
    if (await confirm({ title: "End this call?", body: `${c.tenant}: the caller is disconnected right away.`, confirm: "End call" })) {
      end.mutate(c.call_sid);
      setOpen(null);
    }
  };
  const n = q.data?.items.length ?? 0;
  return (
    <>
      <PageHeader
        title="Live calls"
        description="Calls in progress on every client. Refreshes every 5 seconds; open one to follow its transcript."
        actions={n > 0 && <span className="inline-flex items-center gap-2 text-base"><LivePulse />{n} live now</span>}
      />
      {q.data && !q.data.redis_ok && (
        <p role="status" className="mb-4 rounded-md border border-warn/30 bg-warn-soft px-3 py-2 text-base text-warn">
          Live tracking reads Redis, which is not running here. On the server, live calls show up automatically.
        </p>
      )}
      <Panel flush>
        {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <DataTable
            caption="Live calls"
            rows={q.data?.items}
            loading={q.isLoading}
            rowKey={(c) => c.call_sid}
            onRowClick={setOpen}
            empty={<EmptyState icon={<Radio />} title="No calls right now" body="Calls appear here the moment an agent answers." />}
            columns={[
              { key: "l", header: "", width: "48px", cell: () => <LivePulse /> },
              { key: "t", header: "Client", cell: (c) => <span className="font-medium">{c.tenant}</span> },
              { key: "c", header: "Caller", cell: (c) => <span className="font-mono tabular">{c.caller || "–"}</span> },
              { key: "s", header: "Started", cell: (c) => fmt.time(c.started_at) },
              { key: "a", header: "", align: "right", cell: (c) => can(me, "calls:control") && <Button size="sm" variant="danger" onClick={() => askEnd(c)}><PhoneOff />End</Button> },
            ]}
          />
        )}
      </Panel>
      <Sheet open={!!open} onOpenChange={(o) => !o && setOpen(null)} title={open ? `${open.tenant} · live` : ""} description={open ? `Caller ${open.caller}` : undefined}>
        {open && <Transcript call={open} onEnd={() => askEnd(open)} />}
      </Sheet>
    </>
  );
}
