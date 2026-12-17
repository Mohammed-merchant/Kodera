// Formatting for people. Times are shown in the client's own time zone (tenant.timezone), so a
// clinic in Mumbai sees 5:30 PM whatever zone the developer's laptop is in.

let zone: string | undefined;

export function setDisplayTimeZone(tz: string | undefined) {
  try {
    if (tz) new Intl.DateTimeFormat("en-IN", { timeZone: tz });
    zone = tz;
  } catch {
    zone = undefined;
  }
}

const dtf = (opts: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-IN", { timeZone: zone, ...opts });

export const fmt = {
  number: (n: number | null | undefined) => (n == null ? "–" : new Intl.NumberFormat("en-IN").format(n)),
  percent: (x: number | null | undefined, digits = 0) =>
    x == null ? "–" : `${(x * 100).toFixed(digits)}%`,
  money: (minor: number, currency = "INR") =>
    new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 0 }).format(minor / 100),
  dateTime: (iso: string | null | undefined) =>
    iso ? dtf({ day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(iso)) : "–",
  date: (iso: string | null | undefined) =>
    iso ? dtf({ weekday: "short", day: "numeric", month: "short" }).format(new Date(iso)) : "–",
  time: (iso: string | null | undefined) =>
    iso ? dtf({ hour: "numeric", minute: "2-digit" }).format(new Date(iso)) : "–",
  duration(seconds: number | null | undefined) {
    if (seconds == null) return "–";
    const m = Math.floor(seconds / 60);
    const s = seconds % 60;
    return m ? `${m}:${String(s).padStart(2, "0")}` : `0:${String(s).padStart(2, "0")}`;
  },
  ms: (n: number | null | undefined) => (n == null ? "–" : n >= 1000 ? `${(n / 1000).toFixed(1)} s` : `${Math.round(n)} ms`),
  ago(iso: string | null | undefined) {
    if (!iso) return "never";
    const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 45) return "just now";
    const steps: [number, string][] = [
      [86400 * 30, "mo"],
      [86400, "d"],
      [3600, "h"],
      [60, "min"],
    ];
    for (const [size, unit] of steps) if (s >= size) return `${Math.floor(s / size)} ${unit} ago`;
    return "just now";
  },
  /** +91 98765 43210 style, digits kept as given otherwise. */
  phone(p: string | null | undefined) {
    if (!p) return "–";
    const m = /^\+91(\d{5})(\d{5})$/.exec(p);
    return m ? `+91 ${m[1]} ${m[2]}` : p;
  },
};

export const initials = (s: string | null | undefined) =>
  (s ?? "?")
    .trim()
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("") || "?";
