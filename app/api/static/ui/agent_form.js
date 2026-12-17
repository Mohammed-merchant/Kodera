// The agent configuration form. The client dashboard shows the business fields only; the developer
// console shows every field. An empty field means "use the server default" (shown as the
// placeholder), so clearing a field is how a value is reset.
import { DAYS, button, card, clear, dayPicker, field, h, icon, input, select, textarea } from "/ui/ui.js";

const SECTIONS = [
  ["identity", "Identity & greeting", "Who the agent is and the first thing callers hear."],
  ["facts", "Business facts", "What the agent may tell callers. Anything not written here, it will not make up."],
  ["hours", "Hours & booking", "When appointments can be booked, and how long each one is."],
  ["behaviour", "Behaviour", "How the agent talks. Applies from the next call."],
  ["voice", "Voice & timing", "Fine-tuning of the live call. Change only with care."],
  ["advanced", "Advanced prompt", "Replaces the built-in receptionist prompt for this client."],
];

const F = {
  agent_name: { s: "identity", label: "Agent name", max: 40, help: "The name the agent gives when asked." },
  business_name: { s: "identity", label: "Business name", max: 120 },
  contact_person: { s: "identity", label: "Doctor, owner or manager", max: 100, help: "Named when callers ask who they will see." },
  greeting: { s: "identity", label: "Greeting", type: "area", rows: 3, max: 400, wide: true, help: "{clinic} becomes the business name, {name} the agent name. Keep it under 20 words: callers hear it before anything else." },
  address: { s: "facts", label: "Address", max: 300, wide: true },
  pricing: { s: "facts", label: "Prices and fees", max: 300, wide: true, help: "For example: 500 rupees for a consultation, follow-ups free within 7 days." },
  knowledge: { s: "facts", label: "Knowledge base", type: "area", rows: 7, max: 4000, wide: true, help: "Services, policies, parking, insurance, FAQs. Short plain sentences work best." },
  open_days: { s: "hours", label: "Open days", type: "days", wide: true },
  sessions: { s: "hours", label: "Opening hours each open day", type: "sessions", wide: true, help: "Bookings are offered inside these hours only." },
  slot_minutes: { s: "hours", label: "Appointment length", type: "select", options: [5, 10, 15, 20, 30, 45, 60, 90, 120].map((m) => [String(m), `${m} minutes`]) },
  timezone: { s: "hours", label: "Time zone", type: "tz" },
  tone: { s: "behaviour", label: "Tone of voice", type: "select", options: [["", "Default (friendly receptionist)"], ["warm", "Warm and caring"], ["formal", "Polite and formal"], ["concise", "Very brief"]] },
  custom_instructions: { s: "behaviour", label: "Extra instructions", type: "area", rows: 6, max: 4000, wide: true, help: "Rules for this client only, e.g. \"Always ask if it is the first visit\". Added to the end of the prompt." },
  llm_max_tokens: { s: "voice", label: "Longest reply (tokens)", type: "number", min: 50, max: 2000, step: 10 },
  turn_wait_seconds: { s: "voice", label: "Wait after the caller pauses (seconds)", type: "number", min: 0.1, max: 2, step: 0.05, help: "Lower answers faster but may cut callers off." },
  idle_seconds: { s: "voice", label: "Hang up after silence (seconds)", type: "number", min: 10, max: 300, step: 5 },
  noise_suppression: { s: "voice", label: "Background noise suppression", type: "bool" },
  system_prompt_override: { s: "advanced", label: "Full system prompt", type: "code", max: 20000, wide: true, help: "Empty = built-in prompt. Placeholders: {agent} {business} {calendar} {today} {now} {address} {pricing} {hours}. Tone, knowledge and extra instructions are still added at the end." },
};

function timezones() {
  try { return Intl.supportedValuesOf("timeZone"); }
  catch { return ["Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Europe/London", "Europe/Berlin", "America/New_York", "America/Chicago", "America/Los_Angeles", "Australia/Sydney", "UTC"]; }
}

function sessionsEditor(initial, placeholder, disabled) {
  const list = h("div", { class: "stack tight" });
  const rows = [];
  const addRow = (value = "") => {
    const [a, b] = value.split("-");
    const start = input({ type: "time", value: a || "", "aria-label": "Opens at", disabled });
    const end = input({ type: "time", value: b || "", "aria-label": "Closes at", disabled });
    const row = h("div", { class: "row" }, start, h("span", { class: "muted" }, "to"), end,
      disabled ? null : h("button", { type: "button", class: "btn ghost icon", "aria-label": "Remove these hours", onclick: () => { row.remove(); rows.splice(rows.indexOf(entry), 1); list.dispatchEvent(new Event("input", { bubbles: true })); } }, icon("trash")));
    const entry = { row, get: () => (start.value && end.value ? `${start.value}-${end.value}` : "") };
    rows.push(entry);
    list.insertBefore(row, addBtn);
  };
  const addBtn = h("button", { type: "button", class: "btn sm", hidden: disabled, onclick: () => { addRow(); list.dispatchEvent(new Event("input", { bubbles: true })); } }, icon("plus"), "Add hours");
  list.append(addBtn);
  (initial && initial.length ? initial : []).forEach((v) => addRow(v));
  const hint = h("div", { class: "help" }, initial && initial.length ? "" : `Default: ${(placeholder || []).join(", ") || "none"}`);
  const wrap = h("div", { class: "stack tight" }, list, hint);
  wrap.getValue = () => rows.map((r) => r.get()).filter(Boolean);
  return wrap;
}

// payload: { values, defaults, editable } from the API. onSave(changes) -> new payload.
export function agentForm(payload, { readOnly = false, onSave, extraActions, onDirty } = {}) {
  const editable = new Set(payload.editable);
  const controls = {};
  const fields = {};
  const root = h("div", { class: "stack" });
  const initial = {};

  for (const [key, def] of Object.entries(F)) {
    if (!editable.has(key)) continue;
    const value = payload.values[key];
    const dflt = payload.defaults[key];
    const ph = dflt == null || dflt === "" ? "" : `Default: ${Array.isArray(dflt) ? dflt.join(", ") : dflt}`;
    let ctl, get;
    if (def.type === "area" || def.type === "code") {
      ctl = textarea({ rows: def.rows || 10, maxlength: def.max, placeholder: def.type === "code" ? "Empty: the built-in receptionist prompt is used." : ph, class: "input" + (def.type === "code" ? " code" : ""), disabled: readOnly, spellcheck: def.type === "code" ? "false" : null });
      ctl.value = value ?? "";
      get = () => ctl.value.trim() || null;
    } else if (def.type === "days") {
      ctl = dayPicker(value ?? dflt ?? []);
      if (readOnly) ctl.querySelectorAll("button").forEach((b) => (b.disabled = true));
      const start = JSON.stringify(value ?? dflt ?? []);
      get = () => { const v = ctl.getValue(); return JSON.stringify(v) === start && value == null ? null : v; };
    } else if (def.type === "sessions") {
      ctl = sessionsEditor(value, dflt, readOnly);
      get = () => { const v = ctl.getValue(); return v.length ? v : null; };
    } else if (def.type === "select") {
      const opts = def.options[0][0] === "" ? def.options : [["", ph || "Default"], ...def.options];
      ctl = select(opts, value == null ? "" : String(value), { disabled: readOnly });
      get = () => (ctl.value === "" ? null : key === "slot_minutes" ? Number(ctl.value) : ctl.value);
    } else if (def.type === "tz") {
      ctl = select([["", ph || "Default"], ...timezones().map((z) => [z, z.replace(/_/g, " ")])], value ?? "", { disabled: readOnly });
      get = () => ctl.value || null;
    } else if (def.type === "bool") {
      ctl = select([["", `Default (${dflt ? "on" : "off"})`], ["true", "On"], ["false", "Off"]], value == null ? "" : String(value), { disabled: readOnly });
      get = () => (ctl.value === "" ? null : ctl.value === "true");
    } else if (def.type === "number") {
      ctl = input({ type: "number", min: def.min, max: def.max, step: def.step, placeholder: ph, value: value ?? "", disabled: readOnly, inputmode: "decimal" });
      get = () => (ctl.value === "" ? null : Number(ctl.value));
    } else {
      ctl = input({ type: "text", maxlength: def.max, placeholder: ph, value: value ?? "", disabled: readOnly });
      get = () => ctl.value.trim() || null;
    }
    controls[key] = { ctl, get };
    fields[key] = def.type === "days" || def.type === "sessions"
      ? h("div", { class: "field", style: { gridColumn: "1 / -1" } }, h("span", { class: "label" }, def.label), ctl, def.help ? h("div", { class: "help" }, def.help) : null, h("div", { class: "err", hidden: true }))
      : field(def.label, ctl, { help: def.help, wide: def.wide });
    initial[key] = JSON.stringify(get());
  }

  for (const [sec, title, sub] of SECTIONS) {
    const keys = Object.keys(fields).filter((k) => F[k].s === sec);
    if (!keys.length) continue;
    root.append(card(title, h("div", { class: "grid-2" }, keys.map((k) => fields[k])), { sub }));
  }

  const changes = () => {
    const out = {};
    for (const [k, c] of Object.entries(controls)) {
      const now = JSON.stringify(c.get());
      if (now !== initial[k]) out[k] = c.get();
    }
    return out;
  };

  const bar = h("div", { class: "savebar", role: "region", "aria-label": "Unsaved changes", hidden: true });
  const errBox = h("div", { class: "form-error", role: "alert", hidden: true, tabindex: "-1" });
  root.prepend(errBox);
  const refresh = () => {
    const n = Object.keys(changes()).length;
    bar.hidden = !n || readOnly;
    onDirty?.(n > 0);
    clear(bar, icon("info"), h("span", null, `${n} unsaved change${n === 1 ? "" : "s"}`), h("span", { class: "spacer" }),
      extraActions ? extraActions(changes) : null,
      h("button", { type: "button", class: "btn sm", onclick: () => location.reload() }, "Discard"),
      button("Save changes", {
        kind: "primary sm", ic: "check",
        onClick: async () => {
          errBox.hidden = true;
          Object.values(fields).forEach((f) => f.setError?.(""));
          try {
            const next = await onSave(changes());
            for (const k of Object.keys(controls)) payload.values[k] = next.values[k];
            for (const [k, c] of Object.entries(controls)) initial[k] = JSON.stringify(c.get());
            refresh();
          } catch (err) {
            const m = /^([a-z_]+)(?:\.\d+)?: (.*)$/.exec(err.message || "");
            if (m && fields[m[1]]?.setError) { fields[m[1]].setError(m[2]); controls[m[1]].ctl.focus?.(); }
            else { errBox.hidden = false; clear(errBox, icon("alert"), h("span", null, err.message)); errBox.focus(); }
          }
        },
      }));
  };
  root.addEventListener("input", refresh);
  root.addEventListener("change", refresh);
  root.append(bar);
  root.changes = changes;
  return root;
}

export { DAYS };
