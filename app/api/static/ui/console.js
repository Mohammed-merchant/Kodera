// Developer console (/console): every client on the platform, their AI agent configuration,
// phone numbers and users, live calls, the developer team, the audit log and system health.
import {
  accountBox, activityTable, api, badge, button, card, chipFilter, clear, closeDrawer, confirmBox,
  dialog, empty, errorState, field, fmt, h, icon, initials, input, kpi, label, lineChart,
  pageHead, pager, resetPassword, router, searchBox, select, seg, shell, table, tabs, tempPassword,
  toast,
} from "/ui/ui.js";
import { agentForm } from "/ui/agent_form.js";

let view, me;
let current = "";
const state = { days: 30, clients: { q: "", status: "" }, liveTimer: null };

async function boot() {
  const root = document.getElementById("root");
  try {
    me = await api("/auth/api/me");
  } catch (err) {
    if (err.status !== 401) clear(root, h("div", { class: "boot" }, errorState(err, () => location.reload())));
    return;
  }
  if (me.scope !== "platform") { location.replace("/app"); return; }
  view = shell({
    brand: "Kodera Console", sub: "Developer workspace",
    nav: [
      { href: "#/", text: "Overview", ic: "grid", match: /^\/$/ },
      { href: "#/clients", text: "Clients", ic: "building", match: /^\/clients/ },
      { href: "#/live", text: "Live calls", ic: "radio", match: /^\/live/ },
      { section: "Platform" },
      { href: "#/team", text: "Developers", ic: "users", match: /^\/team/ },
      { href: "#/audit", text: "Audit log", ic: "list", match: /^\/audit/ },
      { href: "#/system", text: "System", ic: "server", match: /^\/system/ },
    ],
    footer: accountBox(me),
  });
  clear(root, view.root);
  router([
    [/^\/$/, () => page("/", overview)],
    [/^\/clients$/, () => page("/clients", clients)],
    [/^\/clients\/(\d+)(?:\/(\w+))?$/, (id, tab) => page(`/clients/${id}`, (el) => client(el, id, tab || "summary"), `/clients/${id}/${tab || "summary"}`)],
    [/^\/live$/, () => page("/live", live)],
    [/^\/team$/, () => page("/team", team)],
    [/^\/audit$/, () => page("/audit", audit)],
    [/^\/system$/, () => page("/system", system)],
  ], () => { location.hash = "#/"; });
}

function page(path, render, key = path) {
  view.setActive(path);
  if (current === key) return;
  closeDrawer();
  clearInterval(state.liveTimer);
  current = key;
  clear(view.content);
  view.content.classList.remove("fade-in"); void view.content.offsetWidth; view.content.classList.add("fade-in");
  render(view.content);
}
const canWrite = () => me.role === "owner" || me.role === "developer";

// ---------- overview ----------
async function overview(el) {
  view.setCrumbs({ text: "Overview" });
  const body = h("div", null, h("div", { class: "skel", style: { height: "320px" } }));
  el.append(pageHead("Platform overview", "Every client, every call, in one place.",
    seg([[7, "7 days"], [30, "30 days"], [90, "90 days"]], state.days, (d) => { state.days = d; load(); }, "Period"),
    canWrite() ? button("New client", { kind: "primary", ic: "plus", onClick: () => newClient() }) : null), body);
  const load = async () => {
    try {
      const d = await api(`/platform/api/overview?days=${state.days}`);
      const k = d.kpis;
      clear(body,
        h("div", { class: "kpis" },
          kpi("Clients", fmt.num(k.tenants), { ic: "building", sub: `${fmt.num(k.active_tenants)} active` }),
          kpi("Calls answered", fmt.num(k.calls), { ic: "phone" }),
          kpi("Booked", fmt.num(k.booked), { ic: "calendar", sub: `${fmt.pct(k.booking_rate)} of calls` }),
          kpi("Talk minutes", fmt.num(k.minutes), { ic: "wave" }),
          kpi("New leads", fmt.num(k.new_leads), { ic: "target" }),
          kpi("Users", fmt.num(k.users), { ic: "users" })),
        d.near_limit.length ? h("div", { class: "callout warn", style: { marginBottom: "16px" } }, icon("alert"),
          h("span", null, `${d.near_limit.length} client${d.near_limit.length > 1 ? "s are" : " is"} above 80% of their monthly minutes: `,
            d.near_limit.map((t, i) => [i ? ", " : "", h("a", { href: `#/clients/${t.id}` }, t.name)]))) : null,
        h("div", { class: "layout cols-2" },
          card("Calls per day, all clients", lineChart(d.series), { sub: `Last ${d.days} days` }),
          card("Recent activity", d.recent_activity.length ? h("ul", { class: "list" }, d.recent_activity.map((a) => h("li", null,
            h("div", { class: "avatar round" }, initials(a.who)),
            h("div", { class: "grow" }, h("b", { class: "mono small" }, a.action), h("span", { class: "truncate" }, `${a.who || "system"}${a.tenant ? " · " + a.tenant : ""} · ${fmt.ago(a.at)}`)))))
            : empty("list", "No activity yet"), { flush: true, actions: h("a", { class: "btn sm ghost", href: "#/audit" }, "All", icon("right")) })),
        h("div", { style: { marginTop: "16px" } }, card("Clients by volume", clientUsageTable(d.tenants), { flush: true, sub: `Last ${d.days} days` })));
    } catch (err) { clear(body, errorState(err, load)); }
  };
  load();
}
function usageMeter(used, allowed) {
  const pct = allowed ? Math.min(1, used / allowed) : 0;
  return h("div", { style: { minWidth: "140px" } },
    h("div", { class: "tiny muted num" }, `${fmt.num(used)} / ${fmt.num(allowed)} min`),
    h("div", { class: "meter" + (pct >= 0.95 ? " bad" : pct >= 0.8 ? " warn" : ""), role: "meter", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(Math.round(pct * 100)), "aria-label": "Minutes used this month" },
      h("span", { style: { width: `${pct * 100}%` } })));
}
function clientUsageTable(rows) {
  return table([
    { label: "Client", cell: (t) => h("div", { class: "row" }, h("div", { class: "avatar" }, initials(t.name)), h("div", { class: "primary-cell" }, h("b", null, t.name), h("span", null, label(t.industry)))) },
    { label: "Status", cell: (t) => badge(t.status) },
    { label: "Calls", cls: "r", cell: (t) => h("span", { class: "num" }, fmt.num(t.calls)) },
    { label: "Booked", cls: "r", cell: (t) => h("span", { class: "num" }, fmt.num(t.booked)) },
    { label: "Minutes this month", cell: (t) => usageMeter(t.minutes_this_month, t.monthly_minutes) },
  ], rows, { caption: "Clients by volume", onRow: (t) => (location.hash = `#/clients/${t.id}`), emptyState: empty("building", "No clients yet") });
}

// ---------- clients ----------
async function clients(el) {
  view.setCrumbs({ text: "Clients" });
  const s = state.clients;
  const list = h("div");
  el.append(pageHead("Clients", "Each client has its own AI agent, phone numbers, team and data.",
    canWrite() ? button("New client", { kind: "primary", ic: "plus", onClick: () => newClient() }) : null),
  h("section", { class: "card" }, h("div", { class: "toolbar" },
    searchBox("Search clients", s.q, (v) => { s.q = v; load(); }),
    chipFilter([["", "All"], ["active", "Active"], ["trial", "Trial"], ["suspended", "Suspended"]], s.status, (v) => { s.status = v; load(); })), list));
  const load = async () => {
    try {
      const d = await api(`/platform/api/tenants?q=${encodeURIComponent(s.q)}&status=${s.status}`);
      clear(list, table([
        { label: "Client", cell: (t) => h("div", { class: "row" }, h("div", { class: "avatar" }, initials(t.name)), h("div", { class: "primary-cell" }, h("b", null, t.name), h("span", { class: "mono" }, t.slug))) },
        { label: "Industry", cell: (t) => label(t.industry) },
        { label: "Plan", cell: (t) => h("span", { class: "badge outline" }, label(t.plan)) },
        { label: "Status", cell: (t) => badge(t.status) },
        { label: "Numbers", cls: "r", cell: (t) => h("span", { class: "num" }, t.numbers) },
        { label: "Users", cls: "r", cell: (t) => h("span", { class: "num" }, t.users) },
        { label: "Created", cell: (t) => fmt.date(t.created_at) },
        { label: "", cls: "r", cell: (t) => h("a", { class: "btn sm ghost", href: `/app?tenant=${t.id}`, title: `Open ${t.name}'s dashboard` }, icon("external"), "Dashboard") },
      ], d.items, { caption: "Clients", onRow: (t) => (location.hash = `#/clients/${t.id}`), emptyState: empty("building", "No clients match", "Create one with New client.") }));
    } catch (err) { clear(list, errorState(err, load)); }
  };
  load();
}

const INDUSTRIES = ["healthcare", "dental", "salon", "real_estate", "education", "hospitality", "automotive", "legal", "finance", "retail", "other"];
const PLANS = ["trial", "starter", "growth", "enterprise"];
function newClient() {
  const f = {
    name: field("Business name", input({ required: true, maxlength: 120 })),
    slug: field("Short id", input({ maxlength: 48, class: "input mono", placeholder: "made from the name" }), { help: "Lower-case letters, digits, dashes. Used in the stream URL: ?tenant=<id>" }),
    industry: field("Industry", select(INDUSTRIES, "healthcare")),
    plan: field("Plan", select(PLANS, "starter")),
    monthly_minutes: field("Minutes per month", input({ type: "number", min: 0, value: 1000 })),
    contact_email: field("Billing contact e-mail", input({ type: "email", maxlength: 200 }), { help: "Optional" }),
  };
  const a = {
    admin_name: field("Name", input({ maxlength: 100 })),
    admin_email: field("E-mail", input({ type: "email", maxlength: 200 })),
    admin_password: field("Temporary password", input({ class: "input mono", value: tempPassword() }), { wide: true, help: "Share it privately; they can change it after signing in." }),
  };
  const all = { ...f, ...a };
  const v = (k) => all[k].querySelector("input,select").value.trim();
  dialog("New client", h("div", { class: "stack" },
    h("div", { class: "grid-2" }, Object.values(f)),
    h("div", null, h("div", { class: "section-title" }, "First admin of the client (optional)"), h("div", { class: "grid-2" }, Object.values(a)))), {
    submit: "Create client",
    onSubmit: async (close) => {
      if (!v("name")) { f.name.setError("Required"); throw new Error("Enter the business name."); }
      const body = Object.fromEntries(Object.keys(all).map((k) => [k, v(k)]));
      body.monthly_minutes = Number(body.monthly_minutes || 0);
      if (!body.admin_email) { delete body.admin_password; }
      try {
        const t = await api("/platform/api/tenants", { method: "POST", body });
        close(); toast(`${t.name} created`); location.hash = `#/clients/${t.id}/agent`;
      } catch (err) {
        const m = /^([a-z_]+): (.*)$/.exec(err.message);
        if (m && all[m[1]]) all[m[1]].setError(m[2]);
        throw err;
      }
    },
  });
}

// ---------- one client ----------
async function client(el, id, tab) {
  const body = h("div", null, h("div", { class: "skel", style: { height: "300px" } }));
  el.append(body);
  let d;
  try { d = await api(`/platform/api/tenants/${id}`); }
  catch (err) { clear(body, errorState(err)); return; }
  const t = d.tenant;
  view.setCrumbs({ text: "Clients", href: "#/clients" }, { text: t.name });
  clear(body,
    pageHead(t.name, `${label(t.industry)} · ${label(t.plan)} plan · ${t.slug}`,
      badge(t.status),
      h("a", { class: "btn", href: `/app?tenant=${t.id}` }, icon("external"), "Open client dashboard")),
    tabs([["summary", "Summary"], ["agent", "AI agent"], ["numbers", "Phone numbers", d.numbers.length], ["users", "Users", d.users.length], ["activity", "Activity"]],
      tab, (v) => { history.replaceState(null, "", `#/clients/${id}/${v}`); current = `/clients/${id}/${v}`; renderTab(v); }),
    h("div", { id: "tab" }));
  const tabEl = body.querySelector("#tab");
  const renderTab = (v) => {
    clear(tabEl);
    ({ summary, agent: agentTab, numbers, users, activity: clientActivity })[v]?.(tabEl, d, id);
  };
  renderTab(tab);
}

function summary(el, d, id) {
  const t = d.tenant, u = d.usage;
  const ro = !canWrite();
  const f = {
    name: field("Business name", input({ value: t.name, maxlength: 120, disabled: ro })),
    industry: field("Industry", select(INDUSTRIES, t.industry, { disabled: ro })),
    plan: field("Plan", select(PLANS, t.plan, { disabled: ro })),
    status: field("Status", select([["active", "Active"], ["trial", "Trial"], ["suspended", "Suspended (users cannot sign in)"]], t.status, { disabled: ro || d.routing.default })),
    monthly_minutes: field("Minutes per month", input({ type: "number", min: 0, value: t.monthly_minutes, disabled: ro })),
    contact_email: field("Billing contact", input({ type: "email", value: t.contact_email, disabled: ro })),
  };
  const v = (k) => f[k].querySelector("input,select").value.trim();
  el.append(
    h("div", { class: "kpis" },
      kpi("Minutes this month", fmt.num(u.minutes_this_month), { ic: "wave", sub: `/ ${fmt.num(u.monthly_minutes)}`, meter: u.monthly_minutes ? u.minutes_this_month / u.monthly_minutes : 0 }),
      kpi("Calls, all time", fmt.num(u.calls_total), { ic: "phone", sub: u.last_call_at ? `last ${fmt.ago(u.last_call_at)}` : "none yet" }),
      kpi("Appointments, all time", fmt.num(u.appointments_total), { ic: "calendar" }),
      kpi("Phone numbers", fmt.num(d.numbers.length), { ic: "hash" })),
    h("div", { class: "layout cols-2" },
      card("Account", h("div", { class: "stack" }, h("div", { class: "grid-2" }, Object.values(f)),
        ro ? null : h("div", { class: "row" }, h("span", { class: "spacer" }), button("Save account", { kind: "primary", ic: "check", onClick: async () => {
          await api(`/platform/api/tenants/${id}`, { method: "PATCH", body: { name: v("name"), industry: v("industry"), plan: v("plan"), status: v("status"), monthly_minutes: Number(v("monthly_minutes")), contact_email: v("contact_email") } });
          toast("Account saved"); current = ""; location.hash = `#/clients/${id}/summary`; window.dispatchEvent(new HashChangeEvent("hashchange"));
        } })))),
      card("How calls reach this client", h("div", { class: "stack" },
        h("p", { class: "small" }, "A call is routed to this client when the number dialled is one of its phone numbers, or when the Exotel Voicebot URL carries its id:"),
        h("pre", { class: "prompt" }, `wss://YOUR_DOMAIN/ws/exotel${d.routing.stream_hint}`),
        d.routing.default ? h("div", { class: "callout" }, icon("info"), h("span", null, "This is the default client: calls to numbers no client owns are answered as this client.")) : null,
        d.numbers.length ? h("div", { class: "chips" }, d.numbers.map((n) => h("span", { class: "badge outline num" }, n.number))) : h("p", { class: "muted small" }, "No numbers yet. Add one in Phone numbers.")))));
}

function agentTab(el, d, id) {
  const preview = h("div", { class: "stack" }, h("p", { class: "small muted" }, "See the exact greeting and system prompt the agent will use, including unsaved changes."));
  let form;
  const runPreview = async () => {
    const p = await api(`/platform/api/tenants/${id}/agent/preview`, { method: "POST", body: form.changes() });
    clear(preview,
      h("div", null, h("div", { class: "section-title" }, "Greeting"), h("div", { class: "bubble agent" }, p.greeting)),
      h("div", null, h("div", { class: "section-title" }, `System prompt · ${fmt.num(p.prompt_chars)} characters · about ${fmt.num(p.approx_tokens)} tokens`), h("pre", { class: "prompt" }, p.prompt)));
  };
  form = agentForm(d.agent, {
    readOnly: !canWrite(),
    onSave: async (changes) => { const next = await api(`/platform/api/tenants/${id}/agent`, { method: "PUT", body: changes }); toast("Saved. Live from the next call."); return next; },
  });
  const clientEditable = new Set(d.client_fields);
  el.append(
    h("div", { class: "callout", style: { marginBottom: "16px" } }, icon("info"),
      h("span", null, `The client's own admins can edit: ${[...clientEditable].map(label).join(", ")}. Behaviour, timing and the prompt are developer-only. Empty fields use the server defaults.`)),
    h("div", { class: "layout cols-2" }, form,
      h("div", { style: { position: "sticky", top: "76px", alignSelf: "start" } },
        card("Preview", preview, { actions: button("Refresh", { kind: "sm", ic: "refresh", onClick: runPreview }) }))));
  runPreview().catch(() => {});
}

function numbers(el, d, id) {
  const ro = !canWrite();
  const num = input({ type: "tel", placeholder: "+91 80 1234 5678", maxlength: 32, "aria-label": "Phone number" });
  const lab = input({ placeholder: "Label, e.g. Main line", maxlength: 60, "aria-label": "Label" });
  const reload = () => { current = ""; window.dispatchEvent(new HashChangeEvent("hashchange")); };
  el.append(card("Phone numbers", h("div", null,
    ro ? null : h("div", { class: "toolbar" }, num, lab, button("Add number", { kind: "primary", ic: "plus", onClick: async () => {
      await api(`/platform/api/tenants/${id}/numbers`, { method: "POST", body: { number: num.value, label: lab.value } });
      toast("Number added. Calls to it now reach this client."); reload();
    } })),
    table([
      { label: "Number", cell: (n) => h("b", { class: "num" }, n.number) },
      { label: "Label", cell: (n) => n.label || "–" },
      { label: "", cls: "r", cell: (n) => (ro ? null : button("", { kind: "ghost icon sm danger", ic: "trash", title: `Remove ${n.number}`, onClick: async () => {
        if (!(await confirmBox("Remove this number?", `Calls to ${n.number} will go to the default client.`, { submit: "Remove" }))) return;
        await api(`/platform/api/tenants/${id}/numbers/${n.id}`, { method: "DELETE" }); toast("Number removed"); reload();
      } })) },
    ], d.numbers, { caption: "Phone numbers", emptyState: empty("hash", "No numbers yet", "Add the carrier number (ExoPhone) that should ring this client's agent.") })),
  { flush: true, sub: "Numbers are matched on their last 10 digits." }));
}

function users(el, d, id) {
  const ro = !canWrite();
  const reload = () => { current = ""; window.dispatchEvent(new HashChangeEvent("hashchange")); };
  el.append(card("Client users", table([
    { label: "Person", cell: (u) => h("div", { class: "row" }, h("div", { class: "avatar round" }, initials(u.name || u.email)), h("div", { class: "primary-cell" }, h("b", null, u.name || "–"), h("span", null, u.email))) },
    { label: "Role", cell: (u) => h("span", { class: "badge" }, label(u.role)) },
    { label: "Status", cell: (u) => badge(u.active ? "active" : "suspended", u.active ? "Active" : "Disabled") },
    { label: "Last sign-in", cell: (u) => fmt.ago(u.last_login_at) },
    { label: "", cls: "r", cell: (u) => (ro ? null : h("div", { class: "row", style: { justifyContent: "flex-end" } },
      button("", { kind: "ghost icon sm", ic: "key", title: `New password for ${u.email}`, onClick: () => resetPassword(`/platform/api/tenants/${id}/users/${u.id}`, u.email) }),
      button(u.active ? "Disable" : "Enable", { kind: "ghost sm", onClick: async () => { await api(`/platform/api/tenants/${id}/users/${u.id}`, { method: "PATCH", body: { active: !u.active } }); toast("Saved"); reload(); } }))) },
  ], d.users, { caption: "Client users", emptyState: empty("users", "No users yet", "Add the client's first admin.") }),
  { flush: true, actions: ro ? null : button("Add user", { kind: "primary sm", ic: "plus", onClick: () => addClientUser(id, reload) }) }));
}
function addClientUser(id, done) {
  const f = {
    name: field("Name", input({ maxlength: 100 })),
    email: field("E-mail", input({ type: "email", maxlength: 200 })),
    role: field("Role", select(["admin", "manager", "viewer"], "admin")),
    password: field("Temporary password", input({ class: "input mono", value: tempPassword() })),
  };
  const v = (k) => f[k].querySelector("input,select").value.trim();
  dialog("Add client user", h("div", { class: "grid-2" }, Object.values(f)), {
    submit: "Add user",
    onSubmit: async (close) => {
      try { await api(`/platform/api/tenants/${id}/users`, { method: "POST", body: { name: v("name"), email: v("email"), role: v("role"), password: v("password") } }); }
      catch (err) { const m = /^(email|password): (.*)$/.exec(err.message); if (m) f[m[1]].setError(m[2]); throw err; }
      close(); toast("User added"); done();
    },
  });
}
async function clientActivity(el, d, id) {
  const box = h("section", { class: "card" }, h("div", { class: "card-body" }, h("div", { class: "skel", style: { height: "160px" } })));
  el.append(box);
  try { const r = await api(`/platform/api/audit?tenant_id=${id}`); clear(box, activityTable(r.items)); }
  catch (err) { clear(box, errorState(err)); }
}

// ---------- live calls ----------
function live(el) {
  view.setCrumbs({ text: "Live calls" });
  const box = h("section", { class: "card" });
  const stamp = h("span", { class: "tiny muted", "aria-live": "polite" });
  el.append(pageHead("Live calls", "Calls in progress right now, on every client. Refreshes every 5 seconds.", stamp), box);
  const load = async () => {
    try {
      const d = await api("/platform/api/live");
      stamp.textContent = `Updated ${new Date().toLocaleTimeString()}`;
      clear(box, d.error ? errorState(new Error(d.error)) : table([
        { label: "", cell: () => h("span", { class: "badge good" }, h("span", { class: "dot live" }), "Live") },
        { label: "Client", cell: (c) => h("a", { href: `#/clients/${c.tenant_id}` }, c.tenant || `#${c.tenant_id}`) },
        { label: "Caller", cell: (c) => h("span", { class: "num" }, c.caller || "–") },
        { label: "Started", cell: (c) => fmt.time(c.started_at) },
        { label: "Call", cell: (c) => h("span", { class: "mono tiny muted" }, `…${c.call_sid}`) },
      ], d.items, { caption: "Live calls", emptyState: empty("radio", "No calls right now", "Calls appear here the moment the agent picks up.") }));
    } catch (err) { clear(box, errorState(err, load)); }
  };
  load();
  state.liveTimer = setInterval(() => { if (!document.hidden) load(); }, 5000);
}

// ---------- developer team ----------
async function team(el) {
  view.setCrumbs({ text: "Developers" });
  const body = h("div");
  const head = h("div");
  el.append(head, h("section", { class: "card" }, body),
    h("div", { class: "grid-3", style: { marginTop: "16px" } },
      roleCard("owner", "Everything, including adding and removing developers."),
      roleCard("developer", "Create and configure every client: agent, numbers, users."),
      roleCard("support", "Read-only. Can open client dashboards to help, cannot change anything.")));
  const load = async () => {
    try {
      const d = await api("/platform/api/team");
      clear(head, pageHead("Developers", "People who can sign in to this console.",
        d.can_manage ? button("Add developer", { kind: "primary", ic: "plus", onClick: () => addDev(load) }) : null));
      clear(body, table([
        { label: "Person", cell: (u) => h("div", { class: "row" }, h("div", { class: "avatar round" }, initials(u.name || u.email)), h("div", { class: "primary-cell" }, h("b", null, u.name || "–"), h("span", null, u.email))) },
        { label: "Role", cell: (u) => (d.can_manage && u.id !== d.me ? devRole(u, load) : h("span", { class: "badge" }, label(u.role))) },
        { label: "Status", cell: (u) => badge(u.active ? "active" : "suspended", u.active ? "Active" : "Disabled") },
        { label: "Last sign-in", cell: (u) => fmt.ago(u.last_login_at) },
        { label: "", cls: "r", cell: (u) => (u.id === d.me ? h("span", { class: "tiny muted" }, "You") : d.can_manage ? h("div", { class: "row", style: { justifyContent: "flex-end" } },
          button("", { kind: "ghost icon sm", ic: "key", title: `New password for ${u.email}`, onClick: () => resetPassword(`/platform/api/team/${u.id}`, u.email) }),
          button(u.active ? "Disable" : "Enable", { kind: "ghost sm", onClick: async () => { await api(`/platform/api/team/${u.id}`, { method: "PATCH", body: { active: !u.active } }); toast("Saved"); load(); } })) : null) },
      ], d.items, { caption: "Developers" }));
    } catch (err) { clear(body, errorState(err, load)); }
  };
  load();
}
const roleCard = (role, text) => h("div", { class: "card kpi" }, h("div", { class: "label" }, icon("shield"), label(role)), h("p", { class: "small muted" }, text));
function devRole(u, done) {
  const s = select(["owner", "developer", "support"], u.role, { "aria-label": `Role of ${u.email}`, style: { width: "auto", minHeight: "36px" } });
  s.addEventListener("change", async () => {
    try { await api(`/platform/api/team/${u.id}`, { method: "PATCH", body: { role: s.value } }); toast("Role changed"); }
    catch (err) { toast(err.message, "bad"); }
    done();
  });
  return s;
}
function addDev(done) {
  const f = {
    name: field("Name", input({ maxlength: 100 })),
    email: field("E-mail", input({ type: "email", maxlength: 200 })),
    role: field("Role", select(["developer", "support", "owner"], "developer")),
    password: field("Temporary password", input({ class: "input mono", value: tempPassword() })),
  };
  const v = (k) => f[k].querySelector("input,select").value.trim();
  dialog("Add developer", h("div", { class: "grid-2" }, Object.values(f)), {
    submit: "Add developer",
    onSubmit: async (close) => {
      try { await api("/platform/api/team", { method: "POST", body: { name: v("name"), email: v("email"), role: v("role"), password: v("password") } }); }
      catch (err) { const m = /^(email|password): (.*)$/.exec(err.message); if (m) f[m[1]].setError(m[2]); throw err; }
      close(); toast("Developer added"); done();
    },
  });
}

// ---------- audit, system ----------
async function audit(el) {
  view.setCrumbs({ text: "Audit log" });
  const body = h("div");
  el.append(pageHead("Audit log", "Every change made in either dashboard, by anyone."), h("section", { class: "card" }, body));
  let page = 1;
  const load = async () => {
    try {
      const d = await api(`/platform/api/audit?page=${page}`);
      clear(body, activityTable(d.items, true), d.total > 50 ? pager(page, 50, d.total, (p) => { page = p; load(); }) : null);
    } catch (err) { clear(body, errorState(err, load)); }
  };
  load();
}
async function system(el) {
  view.setCrumbs({ text: "System" });
  const body = h("div");
  el.append(pageHead("System", "Health of the services every call depends on.", button("Check again", { ic: "refresh", onClick: () => load() })), body);
  const svc = (name, s, good, warn) => {
    const ms = s.ms;
    const tone = !s.ok ? "bad" : ms > warn ? "warn" : ms > good ? "info" : "good";
    return h("div", { class: "card kpi" }, h("div", { class: "label" }, icon("server"), name),
      h("div", { class: "value" }, s.ok ? fmt.ms(ms) : "Down"), h("div", null, badge(tone === "good" ? "ok" : tone === "bad" ? "failed" : "trial", s.ok ? (tone === "good" ? "Healthy" : "Slow") : s.error)));
  };
  const load = async () => {
    try {
      const d = await api("/platform/api/health");
      clear(body,
        h("div", { class: "kpis" }, svc("Postgres", d.postgres, 10, 50), svc("Redis", d.redis, 5, 25)),
        card("Server configuration", h("dl", { class: "dl" },
          h("dt", null, "Environment"), h("dd", null, label(d.config.environment)),
          h("dt", null, "Carrier"), h("dd", null, label(d.config.carrier)),
          h("dt", null, "Booking backend"), h("dd", null, label(d.config.booking_backend)),
          h("dt", null, "Voice agent"), h("dd", null, d.config.voice_agent ? badge("active", "On") : badge("suspended", "Off")),
          h("dt", null, "Language model"), h("dd", { class: "mono" }, d.config.llm_model)), { sub: "Set in the server's .env; shared by all clients" }));
    } catch (err) { clear(body, errorState(err, load)); }
  };
  load();
}

boot();
