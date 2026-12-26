"use client";

// Top bar: transparent over the hero, a solid edge once the page scrolls. "Open dashboard"
// for people who are signed in (the readable kd_csrf cookie), "Sign in" for everyone else.
import { Menu, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import { BRAND } from "@/content/brand";
import { cn } from "@/lib/cn";

const LINKS = [
  { href: "/#how", label: "How it works" },
  { href: "/#features", label: "Features" },
  { href: "/industries", label: "Industries" },
  { href: "/pricing", label: "Pricing" },
  { href: "/#faq", label: "FAQ" },
];

const signedIn = () => typeof document !== "undefined" && document.cookie.includes("kd_csrf=");

export function Logo({ className }: { className?: string }) {
  return (
    <Link href="/" className={cn("flex items-center gap-2 text-ink", className)} aria-label={`${BRAND.name} home`}>
      <span className="grid size-8 place-items-center rounded-lg bg-ink text-bg" aria-hidden>
        <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
          <path d="M4 12h1.5M8 8v8M12 5v14M16 8v8M19.5 12H20" />
        </svg>
      </span>
      <span className="font-display text-[22px] leading-none tracking-tight">{BRAND.name}</span>
    </Link>
  );
}

export function MarketingNav() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  const session = useSyncExternalStore(() => () => {}, signedIn, () => false);
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);

  return (
    <header className={cn("fixed inset-x-0 top-0 z-40 transition-[background-color,border-color] duration-300",
      scrolled || open ? "border-b border-border bg-bg/90 backdrop-blur-md" : "border-b border-transparent")}>
      <nav className="mx-auto flex h-16 max-w-[1200px] items-center gap-6 px-5 lg:px-8" aria-label="Main">
        <Logo />
        <ul className="ml-4 hidden items-center gap-1 lg:flex">
          {LINKS.map((l) => (
            <li key={l.href}>
              <Link href={l.href} className="rounded-md px-3 py-2 text-base text-ink-2 transition-colors hover:text-ink">{l.label}</Link>
            </li>
          ))}
        </ul>
        <div className="ml-auto hidden items-center gap-2 lg:flex">
          <Button asChild variant="ghost"><Link href={session ? "/app" : "/login"}>{session ? "Open dashboard" : "Sign in"}</Link></Button>
          <Button asChild variant="primary"><Link href="/demo">Book a demo</Link></Button>
        </div>
        <button type="button" className="ml-auto grid size-10 place-items-center rounded-md text-ink lg:hidden" aria-expanded={open}
          aria-controls="mobile-menu" aria-label={open ? "Close menu" : "Open menu"} onClick={() => setOpen(!open)}>
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </nav>
      {open && (
        <div id="mobile-menu" className="border-t border-border px-5 pb-6 pt-2 lg:hidden">
          <ul className="grid">
            {LINKS.map((l) => (
              <li key={l.href}><Link href={l.href} onClick={() => setOpen(false)} className="block border-b border-border py-3 text-md text-ink">{l.label}</Link></li>
            ))}
          </ul>
          <div className="mt-4 grid gap-2">
            <Button asChild variant="primary" size="lg"><Link href="/demo" onClick={() => setOpen(false)}>Book a demo</Link></Button>
            <Button asChild size="lg"><Link href={session ? "/app" : "/login"}>{session ? "Open dashboard" : "Sign in"}</Link></Button>
          </div>
        </div>
      )}
    </header>
  );
}
