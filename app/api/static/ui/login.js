import { api, clear, h, icon, themeButton } from "/ui/ui.js";

const $ = (id) => document.getElementById(id);
$("theme").append(themeButton());
$("art-mark").append(icon("wave"));
const heights = [30, 55, 80, 45, 95, 60, 35, 70, 90, 50, 25, 65, 85, 40, 75, 55, 30, 60, 45, 80, 35, 50];
heights.forEach((v, i) => $("wave").append(h("span", { style: { "--h": v + "%", "--i": i } })));

const eye = $("eye"), pw = $("password");
const paintEye = () => clear(eye, icon(pw.type === "password" ? "eye" : "eyeoff"));
eye.addEventListener("click", () => {
  pw.type = pw.type === "password" ? "text" : "password";
  eye.setAttribute("aria-pressed", String(pw.type === "text"));
  eye.setAttribute("aria-label", pw.type === "text" ? "Hide password" : "Show password");
  paintEye(); pw.focus();
});
paintEye();
pw.addEventListener("keyup", (e) => { $("caps").hidden = !e.getModifierState?.("CapsLock"); });

// Already signed in: go straight to the right dashboard.
api("/auth/api/me").then((me) => location.replace(next() || me.home)).catch(() => {});

function next() {
  const n = new URLSearchParams(location.search).get("next") || "";
  return /^\/(console|app)([/?#]|$)/.test(n) ? n : "";
}

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("error"), btn = $("submit"), email = $("email");
  err.hidden = true;
  for (const el of [email, pw]) el.removeAttribute("aria-invalid");
  if (!email.value.trim() || !pw.value) {
    (email.value.trim() ? pw : email).setAttribute("aria-invalid", "true");
    showError("Enter your e-mail and password.");
    (email.value.trim() ? pw : email).focus();
    return;
  }
  btn.classList.add("loading");
  try {
    const res = await api("/auth/api/login", { method: "POST", body: { email: email.value.trim(), password: pw.value } });
    const target = next();
    // A developer may follow a link into a client dashboard; a client never into the console.
    location.href = target && (res.home === "/console" || target.startsWith("/app")) ? target : res.home;
  } catch (ex) {
    showError(ex.message);
    pw.select();
    $("form").classList.remove("shake"); void $("form").offsetWidth; $("form").classList.add("shake");
  } finally {
    btn.classList.remove("loading");
  }
  function showError(msg) { err.hidden = false; clear(err, icon("alert"), h("span", null, msg)); }
});
