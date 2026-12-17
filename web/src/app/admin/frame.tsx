"use client";

import { AppShell } from "@/components/shell/app-shell";
import { Gate } from "@/components/shell/gate";
import { ADMIN_NAV } from "@/components/shell/nav";

export function AdminFrame({ children }: { children: React.ReactNode }) {
  return (
    <Gate area="admin">
      {(me) => (
        <AppShell area="admin" me={me} sections={ADMIN_NAV} subtitle={me.platform_role === "support" ? "Support" : "Admin"}>
          {children}
        </AppShell>
      )}
    </Gate>
  );
}
