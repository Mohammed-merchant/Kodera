"use client";

// The frame of both dashboards: sidebar (collapsible on desktop, a drawer on mobile), top bar with
// search, theme and account, the command palette, and the "viewing as client" banner.
import { ChevronsLeft, ChevronsRight, Menu as MenuIcon, Search } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Dialog as D } from "radix-ui";
import { useEffect, useState } from "react";

import { Button, IconButton } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/menu";
import { can, type Me } from "@/lib/auth";
import { cn } from "@/lib/cn";
import { DUR, SPRING, page } from "@/lib/motion";
import { useStoredValue } from "@/lib/stored";

import { CommandPalette } from "./command-palette";
import { Logo } from "./logo";
import { isActive, type NavSection } from "./nav";
import { AccountMenu } from "./account-menu";
import { IdleGuard } from "./idle-guard";

const COLLAPSE_KEY = "kd-sidebar-collapsed";

function SideNav({ sections, me, collapsed, onNavigate, area }: {
  sections: NavSection[];
  me: Me;
  collapsed: boolean;
  onNavigate?: () => void;
  area: string;
}) {
  const pathname = usePathname();
  return (
    <nav aria-label="Main" className="flex-1 overflow-y-auto px-2 py-3">
      {sections.map((section, si) => (
        <div key={si} className={cn(si > 0 && "mt-5")}>
          {section.title &&
            (collapsed ? (
              <div className="mx-2 mb-2 h-px bg-border" aria-hidden />
            ) : (
              <div className="mb-1.5 px-2.5 font-mono text-[11px] uppercase tracking-[0.14em] text-ink-3">{section.title}</div>
            ))}
          <ul className="grid gap-0.5">
            {section.items
              .filter((it) => !it.permission || can(me, it.permission))
              .map((it) => {
                const active = isActive(pathname, it.href);
                const link = (
                  <Link
                    href={it.href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "relative flex h-9 items-center gap-3 rounded-md px-2.5 text-base transition-colors duration-[140ms]",
                      active ? "bg-sunken font-medium text-ink" : "text-ink-2 hover:bg-sunken/60 hover:text-ink",
                      collapsed && "justify-center px-0",
                    )}
                  >
                    {active && (
                      <motion.span
                        layoutId={`nav-active-${area}`}
                        transition={SPRING}
                        className="absolute -left-2 top-1.5 bottom-1.5 w-0.5 rounded-full bg-accent"
                        aria-hidden
                      />
                    )}
                    <it.icon className="size-4 shrink-0" aria-hidden />
                    {!collapsed && <span className="min-w-0 truncate">{it.label}</span>}
                  </Link>
                );
                return (
                  <li key={it.href}>
                    {collapsed ? (
                      <Tooltip content={it.label} side="right">
                        {link}
                      </Tooltip>
                    ) : (
                      link
                    )}
                  </li>
                );
              })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

export function AppShell({
  area,
  me,
  sections,
  subtitle,
  banner,
  topbar,
  children,
}: {
  area: "admin" | "app";
  me: Me;
  sections: NavSection[];
  subtitle: React.ReactNode;
  banner?: React.ReactNode;
  topbar?: React.ReactNode;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const [collapsedValue, setCollapsedValue] = useStoredValue<"0" | "1">(COLLAPSE_KEY, "0");
  const collapsed = collapsedValue === "1";
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  const toggle = () => setCollapsedValue(collapsed ? "0" : "1");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const brand = (
    <div className={cn("flex h-14 shrink-0 items-center border-b border-border px-4", collapsed && "justify-center px-0")}>
      <Link href={area === "admin" ? "/admin" : "/app"} aria-label="Home" className="flex min-w-0 items-center gap-2.5">
        <Logo compact />
        {!collapsed && (
          <span className="grid min-w-0 leading-tight">
            <span className="text-base font-semibold tracking-tight text-ink">Kodera</span>
            <span className="truncate text-xs text-ink-3">{subtitle}</span>
          </span>
        )}
      </Link>
    </div>
  );

  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2">
        Skip to content
      </a>

      {/* Desktop sidebar. Width changes animate with Motion's layout (transform-based). */}
      <motion.aside
        layout
        transition={{ duration: DUR.layout, ease: [0.2, 0.8, 0.2, 1] }}
        className={cn(
          "sticky top-0 hidden h-screen shrink-0 flex-col border-r border-border bg-surface lg:flex",
          collapsed ? "w-16" : "w-60",
        )}
      >
        {brand}
        <SideNav sections={sections} me={me} collapsed={collapsed} area={area} />
        <div className={cn("border-t border-border p-2", collapsed && "flex justify-center")}>
          <IconButton label={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={toggle} size="icon-sm">
            {collapsed ? <ChevronsRight /> : <ChevronsLeft />}
          </IconButton>
        </div>
      </motion.aside>

      {/* Mobile drawer. */}
      <D.Root open={mobileOpen} onOpenChange={setMobileOpen}>
        <AnimatePresence>
          {mobileOpen && (
            <D.Portal forceMount>
              <D.Overlay asChild forceMount>
                <motion.div className="fixed inset-0 z-40 bg-overlay lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
              </D.Overlay>
              <D.Content asChild forceMount>
                <motion.aside
                  className="fixed inset-y-0 left-0 z-50 flex w-72 max-w-[85vw] flex-col border-r border-border bg-surface lg:hidden"
                  initial={{ x: "-100%" }}
                  animate={{ x: 0, transition: SPRING }}
                  exit={{ x: "-100%", transition: { duration: DUR.ui } }}
                >
                  <D.Title className="sr-only">Navigation</D.Title>
                  <D.Description className="sr-only">Pages of the dashboard</D.Description>
                  {brand}
                  <SideNav sections={sections} me={me} collapsed={false} area={`${area}-m`} onNavigate={() => setMobileOpen(false)} />
                </motion.aside>
              </D.Content>
            </D.Portal>
          )}
        </AnimatePresence>
      </D.Root>

      <motion.div layout="position" className="flex min-w-0 flex-1 flex-col">
        {banner}
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-bg/90 px-4 backdrop-blur-[6px] lg:px-8">
          <IconButton label="Open navigation" className="lg:hidden" onClick={() => setMobileOpen(true)}>
            <MenuIcon />
          </IconButton>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setPaletteOpen(true)}
            className="w-full max-w-72 justify-start gap-2 text-ink-3"
            aria-keyshortcuts="Control+K Meta+K"
          >
            <Search aria-hidden />
            <span className="flex-1 text-left">Search or jump to…</span>
            <kbd className="hidden rounded-sm border border-border px-1.5 font-mono text-[11px] text-ink-3 sm:inline">Ctrl K</kbd>
          </Button>
          <div className="ml-auto flex items-center gap-2">
            {topbar}
            <AccountMenu me={me} />
          </div>
        </header>
        <main id="main" tabIndex={-1} className="flex-1 px-4 py-6 focus:outline-none lg:px-8 lg:py-8">
          <motion.div key={pathname} variants={page} initial="hidden" animate="show" className="mx-auto max-w-[1360px]">
            {children}
          </motion.div>
        </main>
      </motion.div>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} area={area} sections={sections} me={me} />
      <IdleGuard minutes={me.idle_minutes ?? 0} />
    </div>
  );
}
