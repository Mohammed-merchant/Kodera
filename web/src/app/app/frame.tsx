"use client";

import { Eye } from "lucide-react";

import { AppShell } from "@/components/shell/app-shell";
import { Gate } from "@/components/shell/gate";
import { APP_NAV } from "@/components/shell/nav";
import { Button } from "@/components/ui/button";
import { AgentStatusBadge } from "@/components/ui/status";
import { ROLE_LABEL, useStopImpersonation, type Me } from "@/lib/auth";

function ImpersonationBanner({ me }: { me: Me }) {
  const stop = useStopImpersonation();
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-warn/30 bg-warn-soft px-4 py-2 text-sm text-warn lg:px-8">
      <Eye className="size-4" aria-hidden />
      <span>
        Viewing <strong className="font-semibold">{me.tenant?.name}</strong> as the client
        ({ROLE_LABEL[me.role]}). Every change is recorded under your name.
      </span>
      <Button size="sm" variant="secondary" className="ml-auto" loading={stop.isPending} onClick={() => stop.mutate()}>
        Stop viewing
      </Button>
    </div>
  );
}

export function ClientFrame({ children }: { children: React.ReactNode }) {
  return (
    <Gate area="app">
      {(me) => (
        <AppShell
          area="app"
          me={me}
          sections={APP_NAV}
          subtitle={me.tenant?.name ?? ""}
          banner={me.impersonating ? <ImpersonationBanner me={me} /> : undefined}
          topbar={me.tenant && <AgentStatusBadge status={me.tenant.agent_status} className="hidden sm:inline-flex" />}
        >
          {children}
        </AppShell>
      )}
    </Gate>
  );
}
