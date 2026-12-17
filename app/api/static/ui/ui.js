// Kodera UI kit: shared by the login page, the developer console and the client dashboard.
// No framework and no build step. Every piece of text from the server (caller names,
// transcripts...) goes into the page with textContent, never as HTML.

// ---------- DOM ----------
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "style" && typeof v === "object") {
        // CSSOM, not a style="" attribute: the page's CSP allows no inline style attributes.
        for (const [p, val] of Object.entries(v)) {
          if (val == null) continue;
          if (p.startsWith("--")) el.style.setProperty(p, String(val)); else el.style[p] = val;
        }
      }
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else if (k === "html") throw new Error("no raw HTML");
      else if (v === true) el.setAttribute(k, "");
      else el.setAttribute(k, String(v));
    }
  }
  add(el, kids);
  return el;
}
function add(el, kids) {
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
}
export const $ = (sel, root = document) => root.querySelector(sel);
export function clear(el, ...kids) { el.replaceChildren(); add(el, kids); return el; }

// ---------- icons (Lucide, ISC licence) ----------
const P = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/>',
  phone: '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>',
  calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  user: '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
  target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
  bot: '<path d="M12 8V4H8"/><rect x="4" y="8" width="16" height="12" rx="2"/><path d="M2 14h2M20 14h2M15 13v2M9 13v2"/>',
  building: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4M8 6h.01M16 6h.01M12 6h.01M12 10h.01M12 14h.01M16 10h.01M16 14h.01M8 10h.01M8 14h.01"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  right: '<path d="m9 18 6-6-6-6"/>',
  left: '<path d="m15 18-6-6 6-6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  alert: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4M12 17h.01"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
  external: '<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  trash: '<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  edit: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
  eye: '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
  eyeoff: '<path d="M9.88 9.88a3 3 0 1 0 4.24 4.24M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68M6.61 6.61A13.53 13.53 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61M2 2l20 20"/>',
  key: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6M15.5 7.5l3 3L22 7l-3-3"/>',
  hash: '<path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/>',
  server: '<rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><path d="M6 6h.01M6 18h.01"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  radio: '<path d="M4.9 19.1C1 15.2 1 8.8 4.9 4.9M7.8 16.2c-2.3-2.3-2.3-6.1 0-8.5M16.2 7.8c2.3 2.3 2.3 6.1 0 8.5M19.1 4.9C23 8.8 23 15.1 19.1 19"/><circle cx="12" cy="12" r="2"/>',
  sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
  up: '<path d="M7 17 17 7M7 7h10v10"/>',
  downr: '<path d="M7 7l10 10M17 7v10H7"/>',
  lock: '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  wave: '<path d="M2 10v3M6 6v11M10 3v18M14 8v7M18 5v13M22 10v3"/>',
  store: '<path d="M3 9h18l-1.5-5h-15Z"/><path d="M5 9v11h14V9M9 20v-6h6v6"/>',
  msg: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
};
export function icon(name, cls = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", ("i " + cls).trim());
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  svg.innerHTML = P[name] || P.info; // fixed strings above, never server data
  return svg;
}

// ---------- API ----------
let extraHeaders = {};
export function setTenantHeader(id) { extraHeaders = id ? { "X-Tenant": String(id) } : {}; }

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}
export async function api(path, { method = "GET", body, signal } = {}) {
  const opts = { method, headers: { Accept: "application/json", ...extraHeaders }, credentials: "same-origin", signal };
  if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(path, opts); }
  catch (e) { if (e.name === "AbortError") throw e; throw new ApiError(0, "No connection. Check your network and try again."); }
  // Signed out: go to the sign-in page, unless we are on it already (that would reload it forever).
  if (res.status === 401 && location.pathname !== "/login" && !path.startsWith("/auth/api/login")) {
    location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search + location.hash);
    throw new ApiError(401, "Signed out");
  }
  const type = res.headers.get("content-type") || "";
  const data = type.includes("json") ? await res.json().catch(() => ({})) : null;
  if (!res.ok) throw new ApiError(res.status, errorText(data) || `Request failed (${res.status})`);
  return data;
}
function errorText(data) {
  if (!data) return "";
  const d = data.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0]) {
    const loc = (d[0].loc || []).filter((x) => x !== "body").join(".");
    return (loc ? loc + ": " : "") + (d[0].msg || "invalid value").replace(/^Value error, /, "");
  }
  return "";
}

// ---------- theme ----------
export function initTheme() {
  const saved = localStorage.getItem("kodera-theme");
  const dark = saved ? saved === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}
export function themeButton(cls = "btn ghost icon") {
  const btn = h("button", { type: "button", class: cls, "aria-label": "Switch light or dark theme", title: "Theme" });
  const paint = () => clear(btn, icon(document.documentElement.dataset.theme === "dark" ? "sun" : "moon"));
  btn.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("kodera-theme", next);
    paint();
    window.dispatchEvent(new Event("themechange"));
  });
  paint();
  return btn;
}

// ---------- formatting ----------
let TZ = undefined;
export function setTimezone(tz) {
  try { new Intl.DateTimeFormat(undefined, { timeZone: tz }); TZ = tz; } catch { TZ = undefined; }
}
const f = (opts) => new Intl.DateTimeFormat(undefined, { timeZone: TZ, ...opts });
export const fmt = {
  num: (n) => (n == null ? "–" : Number(n).toLocaleString()),
  pct: (x) => (x == null ? "–" : (x * 100).toFixed(x >= 0.1 || x === 0 ? 0 : 1) + "%"),
  dateTime: (iso) => (iso ? f({ day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(iso)) : "–"),
  date: (iso) => (iso ? f({ weekday: "short", day: "numeric", month: "short" }).format(new Date(iso)) : "–"),
  time: (iso) => (iso ? f({ hour: "numeric", minute: "2-digit" }).format(new Date(iso)) : "–"),
  day: (iso) => (iso ? f({ day: "numeric" }).format(new Date(iso)) : ""),
  mon: (iso) => (iso ? f({ month: "short" }).format(new Date(iso)) : ""),
  dur(s) {
    if (s == null) return "–";
    const m = Math.floor(s / 60), r = s % 60;
    return m ? `${m}m ${String(r).padStart(2, "0")}s` : `${r}s`;
  },
  ms: (n) => (n == null ? "–" : n >= 1000 ? (n / 1000).toFixed(1) + " s" : Math.round(n) + " ms"),
  ago(iso) {
    if (!iso) return "never";
    const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60) return "just now";
    const units = [[86400 * 30, "mo"], [86400, "d"], [3600, "h"], [60, "min"]];
    for (const [sec, u] of units) if (s >= sec) return `${Math.floor(s / sec)} ${u} ago`;
    return "just now";
  },
  phone: (p) => p || "–",
  // A datetime-local input value (client's own clock) from an ISO time.
  localInput(iso) {
    if (!iso) return "";
    const parts = Object.fromEntries(f({ year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
      .formatToParts(new Date(iso)).map((p) => [p.type, p.value]));
    return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
  },
};
export const initials = (s) => (s || "?").trim().split(/\s+|@/).slice(0, 2).map((w) => w[0] || "").join("") || "?";

// Outcome / status → badge
const TONE = {
  booked: "good", converted: "good", active: "good", completed: "good", ok: "good",
  cancelled: "bad", lost: "bad", suspended: "bad", failed: "bad", no_show: "warn",
  info: "info", contacted: "info", trial: "warn", qualified: "violet", new: "",
  silent: "", ringing: "info", "in-progress": "info", live: "good",
};
const LABEL = { no_show: "No-show", info: "Info only", "in-progress": "In progress", real_estate: "Real estate" };
export const label = (s) => LABEL[s] || (s ? String(s).charAt(0).toUpperCase() + String(s).slice(1).replace(/_/g, " ") : "–");
export function badge(status, text) {
  return h("span", { class: "badge " + (TONE[status] ?? "") }, h("span", { class: "dot" }), text || label(status));
}

// ---------- toasts ----------
let toastBox;
export function toast(message, kind = "") {
  toastBox ||= document.body.appendChild(h("div", { class: "toasts", role: "status", "aria-live": "polite" }));
  const t = h("div", { class: "toast " + kind }, icon(kind === "bad" ? "alert" : "check"), h("span", null, message),
    h("button", { class: "x", type: "button", "aria-label": "Dismiss", onclick: () => t.remove() }, icon("x")));
  toastBox.append(t);
  setTimeout(() => t.remove(), kind === "bad" ? 7000 : 3500);
}

// ---------- buttons with a busy state ----------
export function button(text, { kind = "", ic, onClick, type = "button", title, disabled } = {}) {
  const b = h("button", { type, class: "btn " + kind, title, disabled },
    h("span", { class: "spin", "aria-hidden": "true" }), ic ? icon(ic) : null, text ? h("span", { class: "bt" }, text) : null);
  if (!text && title) b.setAttribute("aria-label", title);
  if (onClick) b.addEventListener("click", async (e) => {
    b.classList.add("loading"); b.setAttribute("aria-busy", "true");
    try { await onClick(e); } catch (err) { if (err?.name !== "AbortError") toast(err.message || String(err), "bad"); }
    finally { b.classList.remove("loading"); b.removeAttribute("aria-busy"); }
  });
  return b;
}

// ---------- form fields ----------
let uid = 0;
export function field(labelText, control, { help, wide } = {}) {
  const id = control.id || (control.id = "f" + ++uid);
  const helpEl = help ? h("div", { class: "help", id: id + "-help" }, help) : null;
  const err = h("div", { class: "err", id: id + "-err", hidden: true });
  control.setAttribute("aria-describedby", [helpEl && id + "-help", id + "-err"].filter(Boolean).join(" "));
  const wrap = h("div", { class: "field", style: wide ? { gridColumn: "1 / -1" } : null }, h("label", { for: id }, labelText), control, helpEl, err);
  wrap.setError = (msg) => {
    err.hidden = !msg; err.textContent = msg || "";
    control.setAttribute("aria-invalid", msg ? "true" : "false");
  };
  return wrap;
}
export const input = (attrs = {}) => h("input", { class: "input", ...attrs });
export const textarea = (attrs = {}) => h("textarea", { class: "input", ...attrs });
export function select(options, value, attrs = {}) {
  const s = h("select", { class: "input", ...attrs },
    options.map((o) => { const [v, t] = Array.isArray(o) ? o : [o, label(o)]; return h("option", { value: v }, t); }));
  if (value != null) s.value = value;
  return s;
}
export function toggle(text, checked) {
  const cb = h("input", { type: "checkbox", role: "switch" });
  cb.checked = !!checked;
  return { el: h("label", { class: "switch" }, cb, h("span", null, text)), input: cb };
}

// ---------- dialog ----------
// A modal form. onSubmit(close) may throw: its message is shown inside the dialog.
export function dialog(title, body, { submit = "Save", danger = false, onSubmit, cancel = "Cancel" } = {}) {
  const errBox = h("div", { class: "form-error", role: "alert", hidden: true });
  const ok = button(submit, { kind: danger ? "danger solid" : "primary", type: "submit" });
  const form = h("form", { method: "dialog", novalidate: true },
    h("div", { class: "modal-head" }, h("h2", null, title), h("span", { class: "spacer" }),
      h("button", { type: "button", class: "btn ghost icon sm", "aria-label": "Close", onclick: () => close() }, icon("x"))),
    h("div", { class: "modal-body" }, errBox, body),
    h("div", { class: "modal-foot" }, h("button", { type: "button", class: "btn", onclick: () => close() }, cancel), ok));
  const dlg = h("dialog", { class: "modal", "aria-label": title }, form);
  const close = () => { dlg.close(); dlg.remove(); };
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.hidden = true;
    ok.classList.add("loading");
    try { await onSubmit?.(close); }
    catch (err) { errBox.hidden = false; clear(errBox, icon("alert"), h("span", null, err.message || String(err))); errBox.focus?.(); }
    finally { ok.classList.remove("loading"); }
  });
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
  document.body.append(dlg);
  dlg.showModal();
  dlg.querySelector("input, select, textarea")?.focus();
  return { close, dialog: dlg };
}
export function confirmBox(title, message, { submit = "Confirm", danger = true } = {}) {
  return new Promise((resolve) => {
    let done = false;
    const d = dialog(title, h("p", null, message), {
      submit, danger, onSubmit: (close) => { done = true; resolve(true); close(); },
    });
    d.dialog.addEventListener("close", () => { if (!done) resolve(false); });
  });
}

// ---------- drawer (detail panel) ----------
let drawerEl, overlayEl, lastFocus, onDrawerClose;
export function openDrawer(title, { onClose } = {}) {
  if (!drawerEl) {
    overlayEl = document.body.appendChild(h("div", { class: "overlay", onclick: () => closeDrawer() }));
    drawerEl = document.body.appendChild(h("aside", { class: "drawer", role: "dialog", "aria-modal": "true", tabindex: "-1" }));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && drawerEl.classList.contains("open") && !document.querySelector("dialog[open]")) closeDrawer(); });
  }
  lastFocus = document.activeElement;
  onDrawerClose = onClose;
  const titleEl = h("h2", { id: "drawer-title" }, title);
  const body = h("div", { class: "drawer-body" }, skeleton(6));
  const foot = h("div", { class: "drawer-foot", hidden: true });
  clear(drawerEl,
    h("div", { class: "drawer-head" }, titleEl, h("span", { class: "spacer" }),
      h("button", { class: "btn ghost icon", type: "button", "aria-label": "Close panel", onclick: () => closeDrawer() }, icon("x"))),
    body, foot);
  drawerEl.setAttribute("aria-labelledby", "drawer-title");
  requestAnimationFrame(() => { drawerEl.classList.add("open"); overlayEl.classList.add("show"); drawerEl.focus(); });
  return { body, foot, title: titleEl, setFoot: (...kids) => { foot.hidden = !kids.length; clear(foot, ...kids); } };
}
export function closeDrawer() {
  if (!drawerEl?.classList.contains("open")) return;
  drawerEl.classList.remove("open"); overlayEl.classList.remove("show");
  lastFocus?.focus?.();
  const cb = onDrawerClose; onDrawerClose = null; cb?.();
}

// ---------- loading / empty ----------
export function skeleton(lines = 4) {
  return h("div", { class: "stack tight", "aria-busy": "true", "aria-label": "Loading" },
    Array.from({ length: lines }, (_, i) => h("div", { class: "skel", style: { width: `${90 - (i % 3) * 18}%`, height: "16px" } })));
}
export function empty(ic, title, text, action) {
  return h("div", { class: "empty" }, h("div", { class: "ico" }, icon(ic, "lg")), h("b", null, title), text ? h("p", { class: "small" }, text) : null, action || null);
}
export function errorState(err, retry) {
  return empty("alert", "Could not load this", err.message || String(err), retry ? button("Try again", { ic: "refresh", onClick: retry }) : null);
}

// ---------- table ----------
// columns: [{ label, cell(row) -> node|text, cls, width }]
export function table(columns, rows, { onRow, emptyState, caption } = {}) {
  if (!rows.length) return emptyState || empty("list", "Nothing here yet");
  const tbody = h("tbody", null, rows.map((r) => {
    const tr = h("tr", null, columns.map((c) => h("td", { class: c.cls || null }, c.cell(r))));
    if (onRow) {
      tr.className = "click"; tr.tabIndex = 0;
      tr.addEventListener("click", (e) => { if (!e.target.closest("button, a, input, select")) onRow(r); });
      tr.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === tr) { e.preventDefault(); onRow(r); } });
    }
    return tr;
  }));
  return h("div", { class: "table-wrap" }, h("table", { class: "t" }, caption ? h("caption", { class: "sr" }, caption) : null,
    h("thead", null, h("tr", null, columns.map((c) => h("th", { class: c.cls || null, scope: "col", style: c.width ? { width: c.width } : null }, c.label)))),
    tbody));
}
export function pager(page, size, total, go) {
  const pages = Math.max(1, Math.ceil(total / size));
  const from = total ? (page - 1) * size + 1 : 0, to = Math.min(total, page * size);
  return h("div", { class: "pager" }, h("span", null, `${fmt.num(from)}–${fmt.num(to)} of ${fmt.num(total)}`), h("span", { class: "spacer" }),
    h("button", { class: "btn sm icon", type: "button", "aria-label": "Previous page", disabled: page <= 1, onclick: () => go(page - 1) }, icon("left")),
    h("span", { class: "tiny" }, `Page ${page} / ${pages}`),
    h("button", { class: "btn sm icon", type: "button", "aria-label": "Next page", disabled: page >= pages, onclick: () => go(page + 1) }, icon("right")));
}
export function chipFilter(options, value, onPick) {
  const wrap = h("div", { class: "chips", role: "group", "aria-label": "Filter" });
  const paint = (v) => {
    clear(wrap, options.map(([val, text, count]) => h("button", {
      type: "button", class: "chip", "aria-pressed": String(val === v),
      onclick: () => { paint(val); onPick(val); },
    }, text, count != null ? h("span", { class: "count" }, fmt.num(count)) : null)));
  };
  paint(value);
  return wrap;
}
export function searchBox(placeholder, value, onInput) {
  let t;
  const inp = input({ type: "search", placeholder, value: value || "", "aria-label": placeholder });
  inp.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => onInput(inp.value), 280); });
  return h("div", { class: "search" }, icon("search"), inp);
}

// ---------- KPI tile ----------
export function kpi(labelText, value, { sub, delta, invert, ic, meter } = {}) {
  let d = null;
  if (delta != null && isFinite(delta)) {
    const good = invert ? delta < 0 : delta > 0;
    const cls = Math.abs(delta) < 0.005 ? "flat" : good ? "up" : "down";
    d = h("span", { class: "delta " + cls }, icon(delta >= 0 ? "up" : "downr"), `${delta >= 0 ? "+" : ""}${(delta * 100).toFixed(0)}% vs previous`);
  }
  let m = null;
  if (meter != null) {
    const pct = Math.min(1, meter);
    m = h("div", { class: "meter" + (pct >= 0.95 ? " bad" : pct >= 0.8 ? " warn" : ""), role: "meter", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(Math.round(pct * 100)), "aria-label": labelText }, h("span", { style: { width: `${pct * 100}%` } }));
  }
  return h("div", { class: "card kpi" }, h("div", { class: "label" }, ic ? icon(ic) : null, labelText),
    h("div", { class: "value" }, value, sub ? h("small", null, " " + sub) : null), d, m);
}
export const change = (cur, prev) => (prev ? (cur - prev) / prev : null);

// ---------- line chart (two series), with focusable points and a data table for screen readers ----------
export function lineChart(series, { a = "calls", b = "booked", la = "Calls", lb = "Booked" } = {}) {
  const wrap = h("div", { class: "chart" });
  const W = 800, H = 240, L = 36, R = 8, T = 12, B = 28;
  const n = series.length;
  const max = Math.max(4, ...series.map((d) => d[a]));
  const nice = Math.ceil(max / 4) * 4;
  const x = (i) => L + (n <= 1 ? 0 : (i * (W - L - R)) / (n - 1));
  const y = (v) => T + (H - T - B) * (1 - v / nice);
  const ns = "http://www.w3.org/2000/svg";
  const s = (tag, attrs) => { const el = document.createElementNS(ns, tag); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); return el; };
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `${la} and ${lb.toLowerCase()} per day` });
  const grid = s("g", { class: "grid" }), axis = s("g", { class: "axis" });
  for (let k = 0; k <= 4; k++) {
    const v = (nice / 4) * k;
    grid.append(s("line", { x1: L, x2: W - R, y1: y(v), y2: y(v) }));
    const t = s("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }); t.textContent = String(v); axis.append(t);
  }
  const every = Math.ceil(n / 7);
  series.forEach((d, i) => {
    if (i % every && i !== n - 1) return;
    const t = s("text", { x: x(i), y: H - 8, "text-anchor": i === 0 ? "start" : i === n - 1 ? "end" : "middle" });
    t.textContent = new Date(d.date + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
    axis.append(t);
  });
  const path = (key) => series.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d[key]).toFixed(1)}`).join("");
  svg.append(grid, axis,
    s("path", { d: `${path(a)}L${x(n - 1)},${y(0)}L${x(0)},${y(0)}Z`, class: "a1" }),
    s("path", { d: path(a), class: "s1", fill: "none", "stroke-width": "2.25", "vector-effect": "non-scaling-stroke" }),
    s("path", { d: path(b), class: "s2", fill: "none", "stroke-width": "2", "vector-effect": "non-scaling-stroke" }));
  const cursor = s("line", { class: "cursor", y1: T, y2: H - B, opacity: "0" });
  const p1 = s("circle", { r: "4", class: "pt pt1", opacity: "0" }), p2 = s("circle", { r: "4", class: "pt pt2", opacity: "0" });
  svg.append(cursor, p1, p2);
  const tip = h("div", { class: "tip", style: { opacity: 0 } });
  const show = (i) => {
    const d = series[i];
    cursor.setAttribute("x1", x(i)); cursor.setAttribute("x2", x(i)); cursor.setAttribute("opacity", "1");
    p1.setAttribute("cx", x(i)); p1.setAttribute("cy", y(d[a])); p1.setAttribute("opacity", "1");
    p2.setAttribute("cx", x(i)); p2.setAttribute("cy", y(d[b])); p2.setAttribute("opacity", "1");
    const rect = svg.getBoundingClientRect();
    tip.style.left = `${(x(i) / W) * rect.width}px`; tip.style.top = `${(y(d[a]) / H) * rect.height}px`; tip.style.opacity = 1;
    clear(tip, new Date(d.date + "T00:00:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }), h("br"),
      `${la} `, h("b", null, d[a]), ` · ${lb} `, h("b", null, d[b]));
  };
  const hide = () => { tip.style.opacity = 0; [cursor, p1, p2].forEach((e) => e.setAttribute("opacity", "0")); };
  const hit = s("rect", { x: L, y: T, width: W - L - R, height: H - T - B, class: "hit", tabindex: "0", "aria-label": "Chart: use left and right arrow keys to read each day" });
  let idx = n - 1;
  hit.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    idx = Math.max(0, Math.min(n - 1, Math.round(((px - L) / (W - L - R)) * (n - 1))));
    show(idx);
  });
  hit.addEventListener("pointerleave", hide);
  hit.addEventListener("focus", () => show(idx));
  hit.addEventListener("blur", hide);
  hit.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") { idx = Math.max(0, idx - 1); show(idx); e.preventDefault(); }
    if (e.key === "ArrowRight") { idx = Math.min(n - 1, idx + 1); show(idx); e.preventDefault(); }
  });
  svg.append(hit);
  const sr = h("table", { class: "sr" }, h("caption", null, `${la} and ${lb} per day`),
    h("tr", null, h("th", null, "Date"), h("th", null, la), h("th", null, lb)),
    series.map((d) => h("tr", null, h("td", null, d.date), h("td", null, d[a]), h("td", null, d[b]))));
  wrap.append(svg, tip, sr);
  return h("div", { class: "stack tight" }, h("div", { class: "legend" }, h("span", null, h("i"), la), h("span", null, h("i", { class: "dash" }), lb)), wrap);
}
export function bars(items) {
  // items: [{ label, value, tone? }]
  const max = Math.max(1, ...items.map((i) => i.value));
  return h("div", { class: "bars" }, items.map((i) => h("div", { class: "bar-row" },
    h("span", { class: "truncate" }, i.label),
    h("div", { class: "track", role: "presentation" }, h("div", { class: "fill", style: { width: `${(i.value / max) * 100}%`, background: i.color || null } })),
    h("span", { class: "v" }, fmt.num(i.value)))));
}

// ---------- router (#/path/params) ----------
export function router(routes, notFound) {
  const run = () => {
    const path = location.hash.replace(/^#/, "") || "/";
    for (const [pattern, fn] of routes) {
      const m = path.match(pattern);
      if (m) return fn(...m.slice(1).map(decodeURIComponent));
    }
    notFound?.(path);
  };
  window.addEventListener("hashchange", run);
  run();
  return run;
}

// ---------- app shell ----------
// nav: [{ section } | { href, text, ic, match }]
export function shell({ brand, sub, nav, footer, banner }) {
  const side = h("aside", { class: "side", "aria-label": "Main navigation" });
  const scrim = h("div", { class: "scrim", onclick: () => toggleNav(false) });
  const crumbs = h("div", { class: "crumbs" });
  const topActions = h("div", { class: "row" });
  const content = h("main", { class: "content", id: "content", tabindex: "-1" });
  const menuBtn = h("button", { class: "btn ghost icon menu-btn", type: "button", "aria-label": "Open menu", "aria-expanded": "false", onclick: () => toggleNav(true) }, icon("menu"));
  const toggleNav = (open) => {
    side.classList.toggle("open", open); scrim.classList.toggle("show", open);
    menuBtn.setAttribute("aria-expanded", String(open));
    if (open) side.querySelector("a")?.focus();
  };
  const navEl = h("nav");
  const links = [];
  for (const item of nav) {
    if (item.section) { navEl.append(h("div", { class: "nav-label" }, item.section)); continue; }
    const a = h("a", { class: "nav-item", href: item.href, onclick: () => toggleNav(false) }, icon(item.ic), h("span", null, item.text), item.count ? h("span", { class: "count" }, item.count) : null);
    a._match = item.match;
    links.push(a); navEl.append(a);
  }
  clear(side, h("div", { class: "brand" }, h("div", { class: "mark" }, icon("wave")), h("div", { class: "truncate" }, h("b", { class: "truncate" }, brand), h("small", null, sub))), navEl, footer ? h("div", { class: "side-foot" }, footer) : null);
  const top = h("header", { class: "topbar" }, menuBtn, crumbs, h("span", { class: "spacer" }), topActions);
  const root = h("div", { class: "shell" },
    h("a", { href: "#content", class: "sr", onfocus: (e) => e.target.classList.remove("sr"), onblur: (e) => e.target.classList.add("sr") }, "Skip to content"),
    side, scrim, h("div", { class: "main" }, banner || null, top, content));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && side.classList.contains("open")) toggleNav(false); });
  return {
    root, content, topActions,
    setCrumbs(...parts) {
      clear(crumbs, parts.map((p, i) => {
        const last = i === parts.length - 1;
        const node = last ? h("b", { class: "truncate" }, p.text) : h("a", { href: p.href }, p.text);
        return i ? [icon("right"), node] : node;
      }));
      document.title = parts.map((p) => p.text).reverse().join(" · ") + " · Kodera";
    },
    setActive(path) {
      for (const a of links) {
        const on = a._match ? a._match.test(path) : a.getAttribute("href") === "#" + path;
        if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      }
    },
  };
}
export function pageHead(title, desc, ...actions) {
  return h("div", { class: "page-head" }, h("div", null, h("h1", null, title), desc ? h("p", null, desc) : null),
    actions.length ? h("div", { class: "actions" }, actions) : null);
}
export function card(title, body, { sub, actions, flush } = {}) {
  return h("section", { class: "card" },
    title ? h("div", { class: "card-head" }, h("div", null, h("h2", null, title), sub ? h("div", { class: "sub" }, sub) : null),
      actions ? h("div", { class: "actions" }, actions) : null) : null,
    h("div", { class: "card-body" + (flush ? " flush" : "") }, body));
}
export function tabs(items, value, onPick) {
  const el = h("div", { class: "tabs", role: "tablist" });
  const paint = (v) => clear(el, items.map(([val, text, count]) => h("button", {
    type: "button", role: "tab", "aria-selected": String(val === v), tabindex: val === v ? "0" : "-1",
    onclick: () => { paint(val); onPick(val); },
    onkeydown: (e) => {
      const i = items.findIndex((x) => x[0] === val);
      const j = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : -1;
      if (j >= 0 && j < items.length) { e.preventDefault(); paint(items[j][0]); onPick(items[j][0]); el.children[j].focus(); }
    },
  }, text, count != null ? h("span", { class: "count" }, fmt.num(count)) : null)));
  paint(value);
  return el;
}
export function seg(items, value, onPick, ariaLabel) {
  const el = h("div", { class: "seg", role: "group", "aria-label": ariaLabel });
  const paint = (v) => clear(el, items.map(([val, text]) => h("button", { type: "button", "aria-pressed": String(val === v), onclick: () => { paint(val); onPick(val); } }, text)));
  paint(value);
  return el;
}

// The account menu at the bottom of the sidebar: who is signed in, password, sign out.
export function accountBox(me, { extra } = {}) {
  const box = h("div", { class: "stack tight" });
  const who = h("div", { class: "row", style: { padding: "4px 4px 8px" } },
    h("div", { class: "avatar round" }, initials(me.name || me.email)),
    h("div", { class: "truncate", style: { minWidth: 0, flex: 1 } },
      h("div", { class: "small truncate", style: { fontWeight: 500 } }, me.name || me.email),
      h("div", { class: "tiny muted truncate" }, label(me.role))),
    themeButton("btn ghost icon sm"));
  box.append(extra || "", who, h("div", { class: "row" },
    button("Password", { kind: "ghost sm", ic: "key", onClick: () => changePassword() }),
    h("span", { class: "spacer" }),
    button("Sign out", { kind: "ghost sm", ic: "logout", onClick: async () => { await api("/auth/api/logout", { method: "POST" }); location.href = "/login"; } })));
  return box;
}
export function changePassword() {
  const cur = input({ type: "password", autocomplete: "current-password", required: true });
  const nw = input({ type: "password", autocomplete: "new-password", required: true, minlength: 10 });
  dialog("Change password", h("div", { class: "stack" }, field("Current password", cur),
    field("New password", nw, { help: "At least 10 characters, mixing two of: lower case, upper case, digits, symbols. Other browsers are signed out." })), {
    submit: "Change password",
    onSubmit: async (close) => { await api("/auth/api/password", { method: "POST", body: { current: cur.value, new: nw.value } }); close(); toast("Password changed"); },
  });
}

// Show a server error next to the field it names ("admin_email: ...").
export function fieldErrors(fields, err) {
  Object.values(fields).forEach((f) => f.setError?.(""));
  const m = /^([a-z_]+)(?:\.\d+)?: (.*)$/.exec(err.message || "");
  if (m && fields[m[1]]) { fields[m[1]].setError(m[2]); fields[m[1]].querySelector("input,select,textarea")?.focus(); return true; }
  return false;
}

export const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export function dayPicker(selected) {
  let value = new Set(selected || []);
  const el = h("div", { class: "daypick", role: "group", "aria-label": "Open days" });
  DAYS.forEach((d, i) => el.append(h("button", {
    type: "button", "aria-pressed": String(value.has(i)),
    onclick: (e) => { value.has(i) ? value.delete(i) : value.add(i); e.currentTarget.setAttribute("aria-pressed", String(value.has(i))); el.dispatchEvent(new Event("input", { bubbles: true })); },
  }, d)));
  el.getValue = () => [...value].sort();
  return el;
}

// ---------- shared by both dashboards ----------
export function resetPassword(path, email) {
  const pw = input({ type: "text", autocomplete: "new-password", value: tempPassword(), class: "input mono" });
  dialog("Set a new password", h("div", { class: "stack" }, h("p", { class: "small muted" }, `For ${email}. Give it to them privately; they are signed out of every browser.`), field("New password", pw)), {
    submit: "Set password",
    onSubmit: async (close) => { await api(path, { method: "PATCH", body: { password: pw.value } }); close(); toast("Password set"); },
  });
}
export function tempPassword() {
  const a = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
  const r = crypto.getRandomValues(new Uint32Array(14));
  return Array.from(r, (n) => a[n % a.length]).join("") + "7k";
}

export function activityTable(items, withTenant = false) {
  return table([
    { label: "When", cell: (a) => h("span", { class: "nowrap", title: fmt.dateTime(a.at) }, fmt.ago(a.at)) },
    { label: "Who", cell: (a) => a.who || "system" },
    withTenant ? { label: "Client", cell: (a) => a.tenant || "–" } : null,
    { label: "Action", cell: (a) => h("span", { class: "badge outline mono" }, a.action) },
    { label: "Target", cell: (a) => h("span", { class: "mono small" }, a.target || "–") },
    { label: "Details", cell: (a) => h("span", { class: "tiny muted mono truncate", style: { display: "block", maxWidth: "320px" } }, a.data && Object.keys(a.data).length ? JSON.stringify(a.data) : "") },
  ].filter(Boolean), items, { caption: "Activity", emptyState: empty("list", "No activity yet", "Changes made in the dashboard appear here.") });
}


initTheme();
