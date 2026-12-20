"use client";

// Ctrl/Cmd+K: jump to any page, search the real data (clients for the super admin; calls and
// contacts in a client's dashboard), run quick actions.
import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import { ArrowRight, Building2, Eye, LogOut, Moon, PhoneCall, Search, Sun, UserRound } from "lucide-react";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";

import { StatusBadge } from "@/components/ui/status";
import { api, unwrap } from "@/lib/api/client";
import { can, useImpersonate, useSignOut, useStopImpersonation, type Me } from "@/lib/auth";
import { fmt } from "@/lib/format";
import { useTheme } from "@/lib/theme";

import type { NavSection } from "./nav";

const group = "px-1 [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:font-mono [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.14em] [&_[cmdk-group-heading]]:text-ink-3";
const row = "group flex h-10 cursor-pointer items-center gap-3 rounded-md px-2 text-base text-ink data-[selected=true]:bg-sunken [&>svg]:size-4 [&>svg]:shrink-0 [&>svg]:text-ink-3";

export function CommandPalette({
  open,
  onOpenChange,
  area,
  sections,
  me,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  area: "admin" | "app";
  sections: NavSection[];
  me: Me;
}) {
  const router = useRouter();
  const { resolved, setChoice } = useTheme();
  const signOut = useSignOut();
  const impersonate = useImpersonate();
  const stop = useStopImpersonation();
  const [query, setQuery] = useState("");
  const q = useDeferredValue(query.trim());
  // Closing clears the search, so the palette always opens empty.
  const setOpen = (o: boolean) => {
    if (!o) setQuery("");
    onOpenChange(o);
  };

  const searching = open && q.length >= 2;
  const tenants = useQuery({
    queryKey: ["palette", "tenants", q],
    enabled: searching && area === "admin",
    queryFn: () => unwrap(api.GET("/admin/tenants", { params: { query: { q, page_size: 6 } } })),
  });
  const calls = useQuery({
    queryKey: ["palette", "calls", q],
    enabled: searching && area === "app" && can(me, "calls:read"),
    queryFn: () => unwrap(api.GET("/tenant/calls", { params: { query: { q, page_size: 5 } } })),
  });
  const contacts = useQuery({
    queryKey: ["palette", "contacts", q],
    enabled: searching && area === "app" && can(me, "contacts:read"),
    queryFn: () => unwrap(api.GET("/tenant/contacts", { params: { query: { q, page_size: 5 } } })),
  });

  const go = (href: string) => {
    setOpen(false);
    router.push(href);
  };
  const loading = tenants.isFetching || calls.isFetching || contacts.isFetching;

  return (
    <Command.Dialog
      open={open}
      onOpenChange={setOpen}
      label="Search or jump to"
      shouldFilter={true}
      // Plain substring matching: "sky" finds Skyline Realty, not every item with an s, k and y.
      filter={(value, search) => (value.toLowerCase().includes(search.trim().toLowerCase()) ? 1 : 0)}
      overlayClassName="fixed inset-0 z-40 bg-overlay"
      contentClassName="fixed left-1/2 top-[14vh] z-50 w-[min(640px,calc(100vw-24px))] -translate-x-1/2 overflow-hidden rounded-lg border border-border bg-surface shadow-float"
    >
      <div className="flex h-12 items-center gap-2 border-b border-border px-3">
        <Search className="size-4 text-ink-3" aria-hidden />
        <Command.Input
          value={query}
          onValueChange={setQuery}
          placeholder={area === "admin" ? "Search clients, pages, actions…" : "Search calls, contacts, pages…"}
          className="h-full flex-1 bg-transparent text-md text-ink outline-none placeholder:text-ink-3"
        />
        {loading && <span className="font-mono text-[11px] text-ink-3">searching</span>}
        <kbd className="rounded-sm border border-border px-1.5 font-mono text-[11px] text-ink-3">Esc</kbd>
      </div>
      <Command.List className="max-h-[60vh] overflow-y-auto pb-2">
        <Command.Empty className="px-4 py-8 text-center text-base text-ink-3">
          {q.length >= 2 && loading ? "Searching…" : "No results."}
        </Command.Empty>

        {(tenants.data?.items.length ?? 0) > 0 && (
          <Command.Group heading="Clients" className={group}>
            {tenants.data!.items.flatMap((t) => [
              <Command.Item key={`t${t.id}`} value={`client ${t.name} ${t.slug}`} onSelect={() => go(`/admin/tenants/${t.id}`)} className={row}>
                <Building2 aria-hidden />
                <span className="flex-1 truncate">{t.name}</span>
                <StatusBadge status={t.status} />
              </Command.Item>,
              can(me, "impersonate") ? (
                <Command.Item
                  key={`v${t.id}`}
                  value={`view as client ${t.name} ${t.slug} impersonate`}
                  onSelect={() => {
                    setOpen(false);
                    impersonate.mutate(t.id);
                  }}
                  className={row}
                >
                  <Eye aria-hidden />
                  <span className="flex-1 truncate">View {t.name} as the client</span>
                </Command.Item>
              ) : null,
            ])}
          </Command.Group>
        )}

        {(calls.data?.items.length ?? 0) > 0 && (
          <Command.Group heading="Calls" className={group}>
            {calls.data!.items.map((c) => (
              <Command.Item key={c.id} value={`call ${c.from_number} ${c.summary ?? ""} ${q}`} onSelect={() => go(`/app/calls?call=${c.id}`)} className={row}>
                <PhoneCall aria-hidden />
                <span className="font-mono text-sm tabular">{fmt.phone(c.from_number)}</span>
                <span className="flex-1 truncate text-ink-3">{c.summary ?? fmt.dateTime(c.started_at)}</span>
                <StatusBadge status={c.outcome} />
              </Command.Item>
            ))}
          </Command.Group>
        )}

        {(contacts.data?.items.length ?? 0) > 0 && (
          <Command.Group heading="Contacts" className={group}>
            {contacts.data!.items.map((c) => (
              <Command.Item key={c.id} value={`contact ${c.name} ${c.phone} ${c.email} ${q}`} onSelect={() => go(`/app/contacts?contact=${c.id}`)} className={row}>
                <UserRound aria-hidden />
                <span className="flex-1 truncate">{c.name || fmt.phone(c.phone)}</span>
                <StatusBadge status={c.status} />
              </Command.Item>
            ))}
          </Command.Group>
        )}

        {sections.map((s, i) => (
          <Command.Group key={i} heading={s.title ?? "Pages"} className={group}>
            {s.items
              .filter((it) => !it.permission || can(me, it.permission))
              .map((it) => (
                <Command.Item key={it.href} value={`${it.label} ${it.keywords ?? ""}`} onSelect={() => go(it.href)} className={row}>
                  <it.icon aria-hidden />
                  <span className="flex-1">{it.label}</span>
                  <ArrowRight className="opacity-0 group-data-[selected=true]:opacity-100" aria-hidden />
                </Command.Item>
              ))}
          </Command.Group>
        ))}

        <Command.Group heading="Actions" className={group}>
          <Command.Item value="theme dark light switch" onSelect={() => setChoice(resolved === "dark" ? "light" : "dark")} className={row}>
            {resolved === "dark" ? <Sun aria-hidden /> : <Moon aria-hidden />}
            Switch to {resolved === "dark" ? "light" : "dark"} theme
          </Command.Item>
          {me.impersonating && (
            <Command.Item value="stop viewing as client back to admin" onSelect={() => stop.mutate()} className={row}>
              <Eye aria-hidden />
              Stop viewing as the client
            </Command.Item>
          )}
          <Command.Item value="sign out log out" onSelect={() => signOut.mutate()} className={row}>
            <LogOut aria-hidden />
            Sign out
          </Command.Item>
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  );
}
