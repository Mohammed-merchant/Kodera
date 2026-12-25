"use client";

// Who looked at this client's patient data (HIPAA audit controls). Owners only
// (access_log:read); the API refuses everyone else.
import { useQuery } from "@tanstack/react-query";
import { Eye } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { api, unwrap } from "@/lib/api/client";
import { fmt } from "@/lib/format";

const SIZE = 50;

const ACCESS_LABEL: Record<string, string> = {
  "phi.call_viewed": "Opened a call and its transcript",
  "phi.recording_played": "Played a call recording",
  "phi.contact_viewed": "Opened a patient",
  "phi.appointment_viewed": "Opened an appointment",
  "phi.live_transcript_viewed": "Listened to a live call",
  "export.calls": "Downloaded all calls (CSV)",
  "export.contacts": "Downloaded all contacts (CSV)",
};

export default function AccessLogPage() {
  const [page, setPage] = useState(1);
  const log = useQuery({
    queryKey: ["tenant", "access-log", page],
    queryFn: () => unwrap(api.GET("/tenant/access-log", { params: { query: { page, page_size: SIZE } } })),
  });
  const pages = Math.max(1, Math.ceil((log.data?.total ?? 0) / SIZE));
  return (
    <>
      <PageHeader title="Access log"
        description="Who opened your patients' calls, recordings, transcripts and records, newest first. Opening the same thing again within 5 minutes counts once." />
      <Panel flush>
        {log.error ? <ErrorState error={log.error} onRetry={() => log.refetch()} /> : (
          <DataTable caption="Access log" dense rows={log.data?.items} loading={log.isLoading} rowKey={(a) => a.id}
            empty={<EmptyState icon={<Eye />} title="Nobody has opened patient data yet" />}
            columns={[
              { key: "t", header: "When", cell: (a) => <span className="whitespace-nowrap">{fmt.dateTime(a.created_at)}</span> },
              { key: "w", header: "Who", cell: (a) => <span>{a.user_email || "system"}{a.impersonating_user_id && <span className="ml-1 text-xs text-warn">(Kodera staff)</span>}</span> },
              { key: "a", header: "What", cell: (a) => ACCESS_LABEL[a.action] ?? a.action },
              { key: "g", header: "Record", cell: (a) => <span className="font-mono text-sm text-ink-2">{a.target || "–"}</span> },
              { key: "i", header: "From", cell: (a) => <span className="font-mono text-sm text-ink-3">{a.ip || "–"}</span> },
            ]} />
        )}
        {pages > 1 && (
          <div className="flex items-center justify-end gap-2 border-t border-border p-3 text-sm text-ink-3">
            Page {page} of {pages}
            <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        )}
      </Panel>
    </>
  );
}
