// Client dashboard (/app): one business sees its own calls, transcripts, appointments and leads.
// Developers open the same page for any client from the console (/app?tenant=<id>); the API then
// gets an X-Tenant header and every change is recorded under the developer's name.
import {
  accountBox, api, badge, bars, button, card, change, chipFilter, clear, closeDrawer, confirmBox,
  dialog, empty, errorState, field, fmt, h, icon, initials, input, kpi, label, lineChart,
  openDrawer, pageHead, pager, router, searchBox, seg, select, setTenantHeader, setTimezone, shell,
  table, tabs, textarea, toast, resetPassword, tempPassword, activityTable,
} from "/ui/ui.js";
import { agentForm } from "/ui/agent_form.js";

const tenantParam = new URLSearchParams(location.search).get("tenant");
let ctx, view, me;
const state = {
  days: 30,
  calls: { q: "", outcome: "", days: 0, page: 1 },
  appts: { view: "upcoming", q: "", page: 1 },
  leads: { status: "", q: "", page: 1 },
};
const SIZE = 25;
let current = "";

async function boot() {
  const root = document.getElementById("root");
  try {
    me = await api("/auth/api/me");
    if (me.scope === "platform") {
      if (!tenantParam) { location.replace("/console#/clients"); return; }
      setTenantHeader(tenantParam);
    }
    ctx = await api("/app/api/context");
  } catch (err) {
    if (err.status !== 401) clear(root, h("div", { class: "boot" }, errorState(err, () => location.reload())));
    return;
  }
  setTimezone(ctx.tenant.timezone);
  const t = ctx.tenant;
  const nav = [
    { href: "#/", text: "Overview", ic: "grid", match: /^\/$/ },
    { href: "#/calls", text: "Calls", ic: "phone", match: /^\/calls/ },
    { href: "#/appointments", text: "Appointments", ic: "calendar", match: /^\/appointments/ },
    { href: "#/leads", text: "Leads", ic: "target", match: /^\/leads/ },
    { section: "Settings" },
    { href: "#/agent", text: "AI agent", ic: "bot", match: /^\/agent/ },
    { href: "#/team", text: "Team", ic: "users", match: /^\/team/ },
  ];
  if (ctx.can.admin) nav.push({ href: "#/activity", text: "Activity log", ic: "list", match: /^\/activity/ });
  const banner = ctx.user.is_developer
    ? h("div", { class: "impersonate", role: "note" }, icon("shield"),
      h("span", null, `Developer view of ${t.name}. Changes are recorded under your name.`), h("span", { class: "spacer" }),
      h("a", { href: `/console#/clients/${t.id}` }, "Back to console"))
    : null;
  view = shell({
    brand: t.name, sub: `${label(t.industry)} · ${label(t.plan)} plan`, nav, banner,
    footer: accountBox(me),
  });
  clear(root, view.root);
  router([
    [/^\/$/, () => page("/", overview)],
    [/^\/calls$/, () => page("/calls", calls)],
    [/^\/calls\/(\d+)$/, (id) => { page("/calls", calls, true); callDrawer(id); }],
    [/^\/appointments$/, () => page("/appointments", appointments)],
    [/^\/appointments\/(\d+)$/, (id) => { page("/appointments", appointments, true); apptDrawer(id); }],
    [/^\/leads$/, () => page("/leads", leads)],
    [/^\/leads\/(\d+)$/, (id) => { page("/leads", leads, true); leadDrawer(id); }],
    [/^\/agent$/, () => page("/agent", agent)],
    [/^\/team$/, () => page("/team", team)],
    [/^\/activity$/, () => page("/activity", activity)],
  ], () => { location.hash = "#/"; });
}

// Render a page unless it is already showing (opening a row's panel keeps the list behind it).
function page(path, render, keep = false) {
  view.setActive(path);
  if (keep && current === path) return;
  if (!keep) closeDrawer();
  current = path;
  clear(view.content);
  view.content.classList.remove("fade-in"); void view.content.offsetWidth; view.content.classList.add("fade-in");
  render(view.content);
}
const back = (path) => () => { if (location.hash !== "#" + path) history.replaceState(null, "", "#" + path); };

// ---------- overview ----------
async function overview(el) {
  view.setCrumbs({ text: "Overview" });
  const greet = new Date().getHours() < 12 ? "Good morning" : new Date().getHours() < 17 ? "Good afternoon" : "Good evening";
  const body = h("div", null, loadingKpis());
  el.append(pageHead(`${greet}${me.name ? ", " + me.name.split(" ")[0] : ""}`,
    `What ${ctx.tenant.agent_name || "your AI agent"} did for ${ctx.tenant.name}.`,
    seg([[7, "7 days"], [30, "30 days"], [90, "90 days"]], state.days, (d) => { state.days = d; load(); }, "Period")), body);
  const load = async () => {
    try {
      const d = await api(`/app/api/overview?days=${state.days}`);
      const k = d.kpis, p = d.previous;
      clear(body,
        h("div", { class: "kpis" },
          kpi("Calls answered", fmt.num(k.calls), { ic: "phone", delta: change(k.calls, p.calls) }),
          kpi("Appointments booked", fmt.num(k.booked), { ic: "calendar", sub: `${fmt.pct(k.booking_rate)} of calls`, delta: change(k.booked, p.booked) }),
          kpi("Average call", fmt.dur(k.avg_duration_seconds), { ic: "clock" }),
          kpi("Agent reply time", fmt.ms(k.avg_response_ms), { ic: "activity", delta: change(k.avg_response_ms, p.avg_response_ms), invert: true }),
          kpi("Minutes this month", fmt.num(d.minutes_this_month), { ic: "wave", sub: `/ ${fmt.num(d.monthly_minutes)}`, meter: d.monthly_minutes ? d.minutes_this_month / d.monthly_minutes : 0 })),
        h("div", { class: "layout cols-2" },
          card("Calls per day", lineChart(d.series, { la: "Calls", lb: "Booked" }), { sub: `Last ${d.days} days` }),
          card("How calls ended", outcomeBars(d.outcomes), { sub: `${fmt.num(k.calls)} calls` })),
        h("div", { class: "layout halves", style: { marginTop: "16px" } },
          card("Upcoming appointments", upcomingList(d.upcoming), { flush: true, sub: `${fmt.num(d.upcoming_total)} booked ahead`, actions: h("a", { class: "btn sm ghost", href: "#/appointments" }, "View all", icon("right")) }),
          card("Recent calls", recentList(d.recent_calls), { flush: true, actions: h("a", { class: "btn sm ghost", href: "#/calls" }, "View all", icon("right")) })),
        h("div", { style: { marginTop: "16px" } }, card("Lead pipeline", funnel(d.lead_funnel), { sub: "Every caller becomes a lead", actions: h("a", { class: "btn sm ghost", href: "#/leads" }, "Open leads", icon("right")) })));
    } catch (err) { clear(body, errorState(err, load)); }
  };
  load();
}
function loadingKpis() {
  return h("div", { class: "kpis" }, Array.from({ length: 5 }, () => h("div", { class: "card kpi" }, h("div", { class: "skel", style: { width: "50%" } }), h("div", { class: "skel", style: { height: "28px", width: "70%" } }))));
}
const OUTCOME_COLORS = { booked: "var(--chart-1)", info: "var(--chart-2)", cancelled: "var(--bad)", silent: "var(--muted)" };
function outcomeBars(o) {
  const items = Object.entries(o).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ label: label(k), value: v, color: OUTCOME_COLORS[k] }));
  return items.length ? bars(items) : empty("phone", "No calls yet", "Outcomes appear after the first call.");
}
function funnel(f) {
  const order = ["new", "contacted", "qualified", "converted", "lost"];
  return h("div", { class: "grid-3" }, order.map((s) => h("a", { href: "#/leads", class: "card kpi", onclick: () => { state.leads.status = s; } },
    h("div", { class: "label" }, badge(s)), h("div", { class: "value" }, fmt.num(f[s] || 0)))));
}
function upcomingList(rows) {
  if (!rows.length) return empty("calendar", "No upcoming appointments", "Bookings made by the agent or your team appear here.");
  return h("ul", { class: "list" }, rows.map((a) => h("li", { class: "click", tabindex: "0", onclick: () => (location.hash = `#/appointments/${a.id}`), onkeydown: (e) => e.key === "Enter" && (location.hash = `#/appointments/${a.id}`) },
    h("div", { class: "when" }, h("b", null, fmt.day(a.slot_start)), h("span", null, fmt.mon(a.slot_start))),
    h("div", { class: "grow" }, h("b", { class: "truncate" }, a.name), h("span", { class: "truncate" }, `${fmt.time(a.slot_start)} · ${a.reason || "No reason given"}`)),
    a.via_call ? h("span", { class: "badge info" }, icon("bot"), "AI") : null)));
}
function recentList(rows) {
  if (!rows.length) return empty("phone", "No calls yet", "Calls appear here a few seconds after they end.");
  return h("ul", { class: "list" }, rows.map((c) => h("li", { class: "click", tabindex: "0", onclick: () => (location.hash = `#/calls/${c.id}`), onkeydown: (e) => e.key === "Enter" && (location.hash = `#/calls/${c.id}`) },
    h("div", { class: "avatar" }, icon("phone")),
    h("div", { class: "grow" }, h("b", { class: "num" }, fmt.phone(c.from)), h("span", null, `${fmt.dateTime(c.started_at)} · ${fmt.dur(c.duration_seconds)}`)),
    c.outcome ? badge(c.outcome) : badge(c.status))));
}

// ---------- calls ----------
async function calls(el) {
  view.setCrumbs({ text: "Calls" });
  const s = state.calls;
  const list = h("div");
  el.append(pageHead("Calls", "Every call the agent answered, with the full conversation.",
    h("a", { class: "btn", href: "/app/api/export/calls.csv" + q(), download: "calls.csv", onclick: exportGuard }, icon("download"), "Export CSV")),
  h("section", { class: "card" },
    h("div", { class: "toolbar" },
      searchBox("Search by phone number", s.q, (v) => { s.q = v; s.page = 1; load(); }),
      chipFilter([["", "All"], ["booked", "Booked"], ["info", "Info only"], ["cancelled", "Cancelled"], ["silent", "Silent"]], s.outcome, (v) => { s.outcome = v; s.page = 1; load(); }),
      h("span", { class: "spacer" }),
      h("label", { class: "sr", for: "period" }, "Period"),
      (() => { const p = select([["0", "All time"], ["1", "Today"], ["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"]], String(s.days), { id: "period", class: "input", style: { width: "auto" } }); p.addEventListener("change", () => { s.days = Number(p.value); s.page = 1; load(); }); return p; })()),
    list));
  const load = async () => {
    clear(list, h("div", { class: "card-body" }, h("div", { class: "skel", style: { height: "220px" } })));
    try {
      const d = await api(`/app/api/calls?q=${encodeURIComponent(s.q)}&outcome=${s.outcome}&days=${s.days}&page=${s.page}&size=${SIZE}`);
      clear(list, table([
        { label: "Caller", cell: (c) => h("div", { class: "primary-cell" }, h("b", { class: "num" }, fmt.phone(c.from)), h("span", null, label(c.direction))) },
        { label: "When", cell: (c) => h("span", { class: "nowrap" }, fmt.dateTime(c.started_at)) },
        { label: "Duration", cls: "r", cell: (c) => h("span", { class: "num" }, fmt.dur(c.duration_seconds)) },
        { label: "Outcome", cell: (c) => (c.outcome ? badge(c.outcome) : badge(c.status)) },
        { label: "Turns", cls: "r", cell: (c) => h("span", { class: "num" }, c.turns ?? "–") },
        { label: "Reply time", cls: "r", cell: (c) => h("span", { class: "num" }, fmt.ms(c.avg_response_ms)) },
      ], d.items, {
        caption: "Calls", onRow: (c) => (location.hash = `#/calls/${c.id}`),
        emptyState: empty("phone", s.q || s.outcome || s.days ? "No calls match" : "No calls yet", s.q || s.outcome || s.days ? "Try another filter." : "Calls appear here a few seconds after they end."),
      }), d.total > SIZE ? pager(s.page, SIZE, d.total, (p) => { s.page = p; load(); }) : null);
    } catch (err) { clear(list, errorState(err, load)); }
  };
  load();
}
function q() { return tenantParam ? `?tenant=${encodeURIComponent(tenantParam)}` : ""; }
// A download link cannot send the X-Tenant header, so developers fetch the file instead.
async function exportGuard(e) {
  if (!tenantParam) return;
  e.preventDefault();
  const a = e.currentTarget;
  try {
    const res = await fetch(a.getAttribute("href").split("?")[0], { headers: { "X-Tenant": tenantParam } });
    if (!res.ok) throw new Error(`Export failed (${res.status})`);
    const url = URL.createObjectURL(await res.blob());
    const link = h("a", { href: url, download: a.getAttribute("download") });
    document.body.append(link); link.click(); link.remove(); URL.revokeObjectURL(url);
  } catch (err) { toast(err.message, "bad"); }
}

async function callDrawer(id) {
  const d = openDrawer("Call", { onClose: back("/calls") });
  try {
    const r = await api(`/app/api/calls/${id}`);
    const c = r.call;
    d.title.textContent = `Call from ${c.from || "unknown number"}`;
    const timing = (t) => (t.response_ms != null ? [h("span", null, `reply ${fmt.ms(t.response_ms)}`),
      t.stt_ms != null ? h("span", null, `speech ${fmt.ms(t.stt_ms)}`) : null,
      t.llm_ms != null ? h("span", null, `think ${fmt.ms(t.llm_ms)}`) : null,
      t.tts_ms != null ? h("span", null, `voice ${fmt.ms(t.tts_ms)}`) : null] : null);
    const guard = r.events.find((e) => e.type === "call.summary")?.data?.guard_blocks;
    clear(d.body,
      h("div", { class: "row wrap" }, c.outcome ? badge(c.outcome) : badge(c.status), h("span", { class: "badge outline" }, icon("clock"), fmt.dur(c.duration_seconds)),
        guard ? h("span", { class: "badge warn" }, icon("shield"), `${guard} reply${guard > 1 ? "s" : ""} blocked by the safety guard`) : null),
      h("dl", { class: "dl" },
        h("dt", null, "Caller"), h("dd", { class: "num" }, c.from || "–"),
        h("dt", null, "Number called"), h("dd", { class: "num" }, c.to || "–"),
        h("dt", null, "Started"), h("dd", null, fmt.dateTime(c.started_at)),
        h("dt", null, "Agent reply time"), h("dd", null, fmt.ms(c.avg_response_ms) + " average")),
      r.lead ? h("a", { class: "card", href: `#/leads/${r.lead.id}`, style: { display: "flex", gap: "12px", alignItems: "center", padding: "12px 14px", textDecoration: "none" } },
        h("div", { class: "avatar" }, initials(r.lead.name || r.lead.phone)), h("div", { class: "grow", style: { flex: 1, minWidth: 0 } },
          h("div", { class: "small", style: { fontWeight: 500 } }, r.lead.name || "Unnamed lead"), h("div", { class: "tiny muted" }, `${r.lead.call_count} call(s) · lead ${label(r.lead.status).toLowerCase()}`)),
        badge(r.lead.status), icon("right")) : null,
      r.appointments.length ? h("div", null, h("div", { class: "section-title" }, "Booked in this call"),
        h("ul", { class: "list card" }, r.appointments.map((a) => h("li", null, icon("calendar"), h("div", { class: "grow" }, h("b", null, a.name), h("span", null, `${a.date} at ${a.time}${a.doctor ? " · " + a.doctor : ""}`)), badge(a.status))))) : null,
      h("div", null, h("div", { class: "section-title" }, `Conversation · ${r.turns.length} turns`),
        r.turns.length ? h("div", { class: "transcript" }, r.turns.map((t) => h("div", { class: "bubble " + (t.role === "caller" ? "caller" : "agent") },
          h("div", { class: "who" }, t.role === "caller" ? "Caller" : ctx.tenant.agent_name || "Agent"), t.text,
          h("div", { class: "meta" }, h("span", null, t.time), timing(t)))))
          : empty("msg", "No conversation recorded", "The caller hung up before speaking, or the call is still being saved.")));
  } catch (err) { clear(d.body, errorState(err, () => callDrawer(id))); }
}

// ---------- appointments ----------
async function appointments(el) {
  view.setCrumbs({ text: "Appointments" });
  const s = state.appts;
  const list = h("div"), tabBox = h("div");
  el.append(pageHead("Appointments", "Bookings made by the AI agent and by your team.",
    h("a", { class: "btn", href: "/app/api/export/appointments.csv", download: "appointments.csv", onclick: exportGuard }, icon("download"), "Export"),
    ctx.can.write ? button("New appointment", { kind: "primary", ic: "plus", onClick: () => newAppointment(load) }) : null),
  tabBox,
  h("section", { class: "card" }, h("div", { class: "toolbar" }, searchBox("Search name or phone", s.q, (v) => { s.q = v; s.page = 1; load(); })), list));
  const load = async () => {
    clear(list, h("div", { class: "card-body" }, h("div", { class: "skel", style: { height: "200px" } })));
    try {
      const d = await api(`/app/api/appointments?view=${s.view}&q=${encodeURIComponent(s.q)}&page=${s.page}&size=${SIZE}`);
      clear(tabBox, tabs([["upcoming", "Upcoming"], ["past", "Past"], ["cancelled", "Cancelled", d.counts.cancelled || 0], ["all", "All"]], s.view, (v) => { s.view = v; s.page = 1; load(); }));
      const hasDoctor = d.items.some((a) => a.doctor);
      clear(list, table([
        { label: "When", cell: (a) => h("div", { class: "primary-cell" }, h("b", { class: "nowrap" }, fmt.date(a.slot_start)), h("span", { class: "num" }, fmt.time(a.slot_start))) },
        { label: "Name", cell: (a) => h("div", { class: "primary-cell" }, h("b", null, a.name), h("span", { class: "num" }, a.phone)) },
        { label: "Reason", cell: (a) => h("span", { class: "truncate", style: { display: "block", maxWidth: "280px" } }, a.reason || "–") },
        hasDoctor ? { label: "With", cell: (a) => a.doctor || "–" } : null,
        { label: "Booked by", cell: (a) => (a.via_call ? h("span", { class: "badge info" }, icon("bot"), "AI agent") : h("span", { class: "badge" }, label(a.source))) },
        { label: "Status", cell: (a) => badge(a.status) },
      ].filter(Boolean), d.items, {
        caption: "Appointments", onRow: (a) => (location.hash = `#/appointments/${a.id}`),
        emptyState: empty("calendar", "No appointments here", s.view === "upcoming" ? "New bookings from calls appear here immediately." : "Try another tab."),
      }), d.total > SIZE ? pager(s.page, SIZE, d.total, (p) => { s.page = p; load(); }) : null);
    } catch (err) { clear(list, errorState(err, load)); }
  };
  state.reloadAppts = load;
  load();
}
function newAppointment(done, preset = {}) {
  const f = {
    name: field("Name", input({ required: true, maxlength: 100, value: preset.name || "", autocomplete: "off" })),
    phone: field("Phone", input({ required: true, type: "tel", maxlength: 32, value: preset.phone || "" })),
    slot: field("Date and time", input({ required: true, type: "datetime-local" }), { help: `In ${ctx.tenant.timezone.replace(/_/g, " ")} time` }),
    reason: field("Reason", input({ maxlength: 300 }), { help: "Optional" }),
  };
  const val = (k) => f[k].querySelector("input").value.trim();
  dialog("New appointment", h("div", { class: "grid-2" }, Object.values(f)), {
    submit: "Book",
    onSubmit: async (close) => {
      let bad = false;
      for (const k of ["name", "phone", "slot"]) { const miss = !val(k); f[k].setError(miss ? "Required" : ""); bad ||= miss; }
      if (bad) throw new Error("Fill in the required fields.");
      await api("/app/api/appointments", { method: "POST", body: { name: val("name"), phone: val("phone"), slot: val("slot"), reason: val("reason") } });
      close(); toast("Appointment booked"); done?.();
    },
  });
}
async function apptDrawer(id) {
  const d = openDrawer("Appointment", { onClose: back("/appointments") });
  try {
    const a = await api(`/app/api/appointments/${id}`);
    const render = (a) => {
      d.title.textContent = a.name;
      const slot = input({ type: "datetime-local", value: fmt.localInput(a.slot_start), disabled: !ctx.can.write });
      const set = async (body, msg) => {
        const next = await api(`/app/api/appointments/${a.id}`, { method: "PATCH", body });
        toast(msg); render(next); state.reloadAppts?.();
      };
      clear(d.body,
        h("div", { class: "row wrap" }, badge(a.status), a.via_call ? h("span", { class: "badge info" }, icon("bot"), "Booked by the AI agent") : h("span", { class: "badge" }, `Source: ${label(a.source)}`)),
        h("dl", { class: "dl" },
          h("dt", null, "When"), h("dd", null, `${fmt.date(a.slot_start)}, ${fmt.time(a.slot_start)}`),
          h("dt", null, "Phone"), h("dd", { class: "num" }, a.phone),
          h("dt", null, "Reason"), h("dd", null, a.reason || "–"),
          a.doctor ? [h("dt", null, "With"), h("dd", null, a.doctor)] : null,
          h("dt", null, "Created"), h("dd", null, fmt.dateTime(a.created_at))),
        ctx.can.write ? h("div", { class: "stack" },
          h("div", { class: "section-title" }, "Reschedule"),
          h("div", { class: "row" }, slot, button("Move", { ic: "clock", onClick: () => set({ slot: slot.value }, "Appointment moved") })),
          h("div", { class: "section-title" }, "Status"),
          h("div", { class: "row wrap" },
            a.status !== "completed" ? button("Mark completed", { ic: "check", onClick: () => set({ status: "completed" }, "Marked completed") }) : null,
            a.status !== "no_show" ? button("No-show", { ic: "alert", onClick: () => set({ status: "no_show" }, "Marked as no-show") }) : null,
            a.status !== "booked" ? button("Restore booking", { ic: "refresh", onClick: () => set({ status: "booked" }, "Booking restored") }) : null,
            a.status !== "cancelled" ? button("Cancel appointment", { kind: "danger", ic: "x", onClick: async () => { if (await confirmBox("Cancel this appointment?", `${a.name}, ${fmt.date(a.slot_start)} at ${fmt.time(a.slot_start)}. The slot becomes free for other callers.`, { submit: "Cancel appointment" })) await set({ status: "cancelled" }, "Appointment cancelled"); } }) : null))
          : h("p", { class: "muted small" }, "Your role can view appointments but not change them."));
    };
    render(a);
  } catch (err) { clear(d.body, errorState(err)); }
}
// ---------- leads ----------
async function leads(el) {
  view.setCrumbs({ text: "Leads" });
  const s = state.leads;
  const list = h("div"), chips = h("div");
  el.append(pageHead("Leads", "Everyone who called, and people your team added. Track them until they convert.",
    h("a", { class: "btn", href: "/app/api/export/leads.csv", download: "leads.csv", onclick: exportGuard }, icon("download"), "Export"),
    ctx.can.write ? button("Add lead", { kind: "primary", ic: "plus", onClick: () => newLead(load) }) : null),
  h("section", { class: "card" }, h("div", { class: "toolbar" }, searchBox("Search name, phone or e-mail", s.q, (v) => { s.q = v; s.page = 1; load(); }), chips), list));
  const load = async () => {
    clear(list, h("div", { class: "card-body" }, h("div", { class: "skel", style: { height: "200px" } })));
    try {
      const d = await api(`/app/api/leads?status=${s.status}&q=${encodeURIComponent(s.q)}&page=${s.page}&size=${SIZE}`);
      const total = Object.values(d.counts).reduce((a, b) => a + b, 0);
      clear(chips, chipFilter([["", "All", total], ...d.statuses.map((x) => [x, label(x), d.counts[x] || 0])], s.status, (v) => { s.status = v; s.page = 1; load(); }));
      clear(list, table([
        { label: "Lead", cell: (x) => h("div", { class: "row" }, h("div", { class: "avatar" }, initials(x.name || "#")), h("div", { class: "primary-cell" }, h("b", null, x.name || "Unnamed"), h("span", { class: "num" }, x.phone))) },
        { label: "Status", cell: (x) => badge(x.status) },
        { label: "Calls", cls: "r", cell: (x) => h("span", { class: "num" }, x.call_count) },
        { label: "Last contact", cell: (x) => h("span", { class: "nowrap", title: fmt.dateTime(x.last_contact_at) }, fmt.ago(x.last_contact_at)) },
        { label: "Source", cell: (x) => h("span", { class: "badge outline" }, x.source === "call" ? "Phone call" : "Added by team") },
      ], d.items, {
        caption: "Leads", onRow: (x) => (location.hash = `#/leads/${x.id}`),
        emptyState: empty("target", "No leads here", "Callers become leads automatically after each call."),
      }), d.total > SIZE ? pager(s.page, SIZE, d.total, (p) => { s.page = p; load(); }) : null);
    } catch (err) { clear(list, errorState(err, load)); }
  };
  state.reloadLeads = load;
  load();
}
function newLead(done) {
  const f = {
    name: field("Name", input({ maxlength: 100 })),
    phone: field("Phone", input({ type: "tel", required: true, maxlength: 32 })),
    email: field("E-mail", input({ type: "email", maxlength: 200 }), { help: "Optional" }),
    notes: field("Notes", textarea({ rows: 3, maxlength: 5000 }), { wide: true }),
  };
  const v = (k) => f[k].querySelector("input,textarea").value.trim();
  dialog("Add lead", h("div", { class: "grid-2" }, Object.values(f)), {
    submit: "Add lead",
    onSubmit: async (close) => {
      if (!v("phone")) { f.phone.setError("Required"); throw new Error("Enter a phone number."); }
      await api("/app/api/leads", { method: "POST", body: { name: v("name"), phone: v("phone"), email: v("email"), notes: v("notes") } });
      close(); toast("Lead added"); done?.();
    },
  });
}
async function leadDrawer(id) {
  const d = openDrawer("Lead", { onClose: back("/leads") });
  try {
    const r = await api(`/app/api/leads/${id}`);
    const x = r.lead;
    d.title.textContent = x.name || x.phone;
    const ro = !ctx.can.write;
    const name = input({ value: x.name, maxlength: 100, disabled: ro });
    const email = input({ type: "email", value: x.email, maxlength: 200, disabled: ro });
    const status = select(["new", "contacted", "qualified", "converted", "lost"], x.status, { disabled: ro });
    const notes = textarea({ rows: 5, maxlength: 5000, disabled: ro, placeholder: "What was discussed, next steps…" });
    notes.value = x.notes || "";
    clear(d.body,
      h("div", { class: "row wrap" }, badge(x.status), h("span", { class: "badge outline num" }, x.phone), h("span", { class: "badge outline" }, `${x.call_count} call${x.call_count === 1 ? "" : "s"}`),
        h("span", { class: "badge outline" }, `Last contact ${fmt.ago(x.last_contact_at)}`)),
      h("div", { class: "grid-2" }, field("Name", name), field("Status", status), field("E-mail", email, { wide: true }), field("Notes", notes, { wide: true })),
      h("div", null, h("div", { class: "section-title" }, "Calls"),
        r.calls.length ? h("ul", { class: "list card" }, r.calls.map((c) => h("li", { class: "click", tabindex: "0", onclick: () => (location.hash = `#/calls/${c.id}`) },
          icon("phone"), h("div", { class: "grow" }, h("b", null, fmt.dateTime(c.started_at)), h("span", null, fmt.dur(c.duration_seconds))), c.outcome ? badge(c.outcome) : null, icon("right"))))
          : h("p", { class: "muted small" }, "No calls from this number yet.")),
      h("div", null, h("div", { class: "section-title" }, "Appointments"),
        r.appointments.length ? h("ul", { class: "list card" }, r.appointments.map((a) => h("li", { class: "click", tabindex: "0", onclick: () => (location.hash = `#/appointments/${a.id}`) },
          icon("calendar"), h("div", { class: "grow" }, h("b", null, `${fmt.date(a.slot_start)}, ${fmt.time(a.slot_start)}`), h("span", null, a.reason || "–")), badge(a.status))))
          : h("p", { class: "muted small" }, "No appointments.")));
    d.setFoot(
      ctx.can.admin ? button("Delete", { kind: "ghost danger", ic: "trash", onClick: async () => {
        if (!(await confirmBox("Delete this lead?", "The lead and its notes are removed. Calls and appointments stay.", { submit: "Delete lead" }))) return;
        await api(`/app/api/leads/${x.id}`, { method: "DELETE" }); toast("Lead deleted"); closeDrawer(); state.reloadLeads?.();
      } }) : null,
      h("span", { class: "spacer" }),
      ctx.can.write ? button("New appointment", { ic: "calendar", onClick: () => newAppointment(() => leadDrawer(id), { name: name.value, phone: x.phone }) }) : null,
      ctx.can.write ? button("Save", { kind: "primary", ic: "check", onClick: async () => {
        await api(`/app/api/leads/${x.id}`, { method: "PATCH", body: { name: name.value, email: email.value, status: status.value, notes: notes.value } });
        toast("Lead saved"); state.reloadLeads?.();
      } }) : null);
  } catch (err) { clear(d.body, errorState(err)); }
}

// ---------- AI agent (business profile) ----------
async function agent(el) {
  view.setCrumbs({ text: "Settings" }, { text: "AI agent" });
  const body = h("div", null, h("div", { class: "skel", style: { height: "300px" } }));
  el.append(pageHead("AI agent", "What your agent knows about the business. Changes apply from the next call."), body);
  try {
    const p = await api("/app/api/profile");
    clear(body,
      ctx.can.write ? null : h("div", { class: "callout warn", style: { marginBottom: "16px" } }, icon("lock"), h("span", null, "Your role can view these settings but not change them.")),
      agentForm(p, { readOnly: !ctx.can.write, onSave: async (changes) => { const next = await api("/app/api/profile", { method: "PUT", body: changes }); toast("Saved. The next call uses it."); return next; } }));
  } catch (err) { clear(body, errorState(err)); }
}

// ---------- team ----------
async function team(el) {
  view.setCrumbs({ text: "Settings" }, { text: "Team" });
  const body = h("div");
  el.append(pageHead("Team", "People who can sign in to this dashboard.",
    ctx.can.admin ? button("Add person", { kind: "primary", ic: "plus", onClick: () => addMember(load) }) : null),
  h("section", { class: "card" }, body),
  h("div", { class: "grid-3", style: { marginTop: "16px" } },
    roleCard("admin", "Everything, including team members and their roles."),
    roleCard("manager", "Calls, appointments, leads and the AI agent settings."),
    roleCard("viewer", "Read-only access to calls, appointments and leads.")));
  const load = async () => {
    try {
      const d = await api("/app/api/team");
      clear(body, table([
        { label: "Person", cell: (u) => h("div", { class: "row" }, h("div", { class: "avatar round" }, initials(u.name || u.email)), h("div", { class: "primary-cell" }, h("b", null, u.name || "–"), h("span", null, u.email))) },
        { label: "Role", cell: (u) => (ctx.can.admin && u.id !== ctx.user.id ? roleSelect(u, load) : h("span", { class: "badge" }, label(u.role))) },
        { label: "Status", cell: (u) => badge(u.active ? "active" : "suspended", u.active ? "Active" : "Disabled") },
        { label: "Last sign-in", cell: (u) => fmt.ago(u.last_login_at) },
        { label: "", cls: "r", cell: (u) => (ctx.can.admin && u.id !== ctx.user.id ? memberActions(u, load) : u.id === ctx.user.id ? h("span", { class: "tiny muted" }, "You") : null) },
      ], d.items, { caption: "Team" }));
    } catch (err) { clear(body, errorState(err, load)); }
  };
  load();
}
const roleCard = (role, text) => h("div", { class: "card kpi" }, h("div", { class: "label" }, icon("shield"), label(role)), h("p", { class: "small muted" }, text));
function roleSelect(u, done) {
  const s = select(["admin", "manager", "viewer"], u.role, { "aria-label": `Role of ${u.email}`, style: { width: "auto", minHeight: "36px" } });
  s.addEventListener("change", async () => {
    try { await api(`/app/api/team/${u.id}`, { method: "PATCH", body: { role: s.value } }); toast(`${u.email} is now ${label(s.value).toLowerCase()}`); }
    catch (err) { toast(err.message, "bad"); s.value = u.role; }
    done();
  });
  return s;
}
function memberActions(u, done) {
  return h("div", { class: "row", style: { justifyContent: "flex-end" } },
    button("", { kind: "ghost icon sm", ic: "key", title: `Set a new password for ${u.email}`, onClick: () => resetPassword(`/app/api/team/${u.id}`, u.email) }),
    button(u.active ? "Disable" : "Enable", { kind: "ghost sm", onClick: async () => { await api(`/app/api/team/${u.id}`, { method: "PATCH", body: { active: !u.active } }); toast(u.active ? "Access disabled; signed out everywhere" : "Access enabled"); done(); } }),
    button("", { kind: "ghost icon sm danger", ic: "trash", title: `Remove ${u.email}`, onClick: async () => {
      if (!(await confirmBox("Remove this person?", `${u.email} will no longer be able to sign in.`, { submit: "Remove" }))) return;
      await api(`/app/api/team/${u.id}`, { method: "DELETE" }); toast("Removed"); done();
    } }));
}
function addMember(done) {
  const f = {
    name: field("Name", input({ maxlength: 100 })),
    email: field("E-mail", input({ type: "email", required: true, maxlength: 200 })),
    role: field("Role", select(["viewer", "manager", "admin"], "manager")),
    password: field("Temporary password", input({ class: "input mono", value: tempPassword() }), { help: "Share it privately. They can change it after signing in." }),
  };
  const v = (k) => f[k].querySelector("input,select").value.trim();
  dialog("Add person", h("div", { class: "grid-2" }, Object.values(f)), {
    submit: "Add person",
    onSubmit: async (close) => {
      try {
        await api("/app/api/team", { method: "POST", body: { name: v("name"), email: v("email"), role: v("role"), password: v("password") } });
      } catch (err) {
        const m = /^(email|password): (.*)$/.exec(err.message);
        if (m) { f[m[1]].setError(m[2]); }
        throw err;
      }
      close(); toast("Person added"); done();
    },
  });
}

// ---------- activity ----------
async function activity(el) {
  view.setCrumbs({ text: "Settings" }, { text: "Activity log" });
  const body = h("div");
  el.append(pageHead("Activity log", "Who changed what in this dashboard, newest first."), h("section", { class: "card" }, body));
  let page = 1;
  const load = async () => {
    try {
      const d = await api(`/app/api/activity?page=${page}`);
      clear(body, activityTable(d.items), d.total > 50 ? pager(page, 50, d.total, (p) => { page = p; load(); }) : null);
    } catch (err) { clear(body, errorState(err, load)); }
  };
  load();
}
boot();
