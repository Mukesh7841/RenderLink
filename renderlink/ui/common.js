/* Shared helpers for both windows (Mac controller and render node). */
const ICONS = {
  logo: '<path d="M12 2 3 7v10l9 5 9-5V7z"/><path d="m3 7 9 5 9-5"/><path d="M12 12v10"/>',
  upload: '<path d="M12 16V4"/><path d="m6 10 6-6 6 6"/><path d="M4 20h16"/>',
  file: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  checkCircle: '<circle cx="12" cy="12" r="10"/><path d="m8 12 3 3 5-6"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  alert: '<path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
  alertCircle: '<circle cx="12" cy="12" r="10"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  play: '<path d="M7 4.5v15a1 1 0 0 0 1.5.9l12-7.5a1 1 0 0 0 0-1.8l-12-7.5A1 1 0 0 0 7 4.5z"/>',
  pause: '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>',
  stop: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
  plus: '<path d="M12 5v14"/><path d="M5 12h14"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  monitor: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/>',
  laptop: '<path d="M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v9H4z"/><path d="M2 19h20"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  film: '<rect x="2" y="3" width="20" height="18" rx="2"/><path d="M7 3v18M17 3v18M2 8h5M2 16h5M17 8h5M17 16h5"/>',
  zap: '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',
  gauge: '<path d="M12 14l4-4"/><path d="M3.3 19a10 10 0 1 1 17.4 0"/>',
  settings: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  music: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  cpu: '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>',
  wifi: '<path d="M5 12.6a10 10 0 0 1 14 0"/><path d="M8.5 16.1a5 5 0 0 1 7 0"/><path d="M2 8.8a15 15 0 0 1 20 0"/><path d="M12 20h.01"/>',
  wifiOff: '<path d="m2 2 20 20"/><path d="M8.5 16.1a5 5 0 0 1 7 0"/><path d="M5 12.6a10 10 0 0 1 4.2-2.4M19 12.6a10 10 0 0 0-2.2-1.6"/><path d="M12 20h.01"/>',
  power: '<path d="M18.4 6.6a9 9 0 1 1-12.8 0"/><path d="M12 2v10"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  trash: '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M6 6l1 14h10l1-14"/>',
  layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  external: '<path d="M14 3h7v7"/><path d="M10 14 21 3"/><path d="M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5"/>',
  split: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/>',
  timer: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2"/><path d="M9 2h6"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  key: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  sparkles: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/>',
  download: '<path d="M12 4v12"/><path d="m6 10 6 6 6-6"/><path d="M4 20h16"/>',
  sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
};
function icon(name, cls = "") {
  return `<svg class="icon ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}
const SPIN = `<svg class="icon spin" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-6.2-8.6"/></svg>`;

/* Entrance animations only once the page really paints frames (a hidden webview never gets stuck invisible). */
(function () {
  const tl = document.timeline, t0 = tl && tl.currentTime;
  setTimeout(() => { if (tl && tl.currentTime != null && t0 != null && tl.currentTime - t0 > 150) document.documentElement.classList.add("anim"); }, 400);
})();

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const img = (p, v) => p ? `/img?p=${encodeURIComponent(p)}${v ? "&v=" + encodeURIComponent(v) : ""}` : "";
const hasApi = () => !!(window.pywebview && window.pywebview.api);
const base = (p) => String(p || "").split(/[\\/]/).pop();
const fmtInt = (n) => (n == null ? "—" : Number(n).toLocaleString("en-US"));

async function api(action, data = {}) {
  const r = await fetch("/api/" + action, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
  return r.json();
}
/* Run an action: spinner on the button, errors as toast, confirm-needed replies as a dialog. */
async function act(action, data = {}, btn, confirmLabel = "Start anyway") {
  let old = null;
  if (btn && btn.classList) {
    old = btn.innerHTML;
    btn.classList.add("loading");
    btn.setAttribute("aria-busy", "true");
    const ic = btn.querySelector(".icon");
    if (ic) ic.outerHTML = SPIN;
  }
  try {
    let r = await api(action, data);
    if (r.confirm) {
      const yes = await confirmBox("Are you sure?", r.confirm, confirmLabel);
      if (!yes) return r;
      r = await api(action, { ...data, force: true });
    }
    if (!r.ok && r.error) toast({ kind: "error", title: "That didn't work", msg: r.error });
    return r;
  } catch (e) {
    toast({ kind: "error", title: "No response from RenderLink", msg: "The background engine is not answering. Reopen the app and try again." });
  } finally {
    if (btn && btn.classList) setTimeout(() => { btn.classList.remove("loading"); btn.removeAttribute("aria-busy"); if (old != null && btn.isConnected) btn.innerHTML = old; }, 200);
    poll(true);
  }
}

function fmtDur(s) {
  if (s == null || !isFinite(s)) return "—";
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  if (h) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m) return `${m}m ${String(sec).padStart(2, "0")}s`;
  return `${sec}s`;
}
function fmtBytes(b) {
  if (b == null) return "—";
  const u = ["B", "KB", "MB", "GB"]; let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return `${b.toFixed(i ? 1 : 0)} ${u[i]}`;
}
function ago(ts, now) {
  const s = (now || Date.now() / 1000) - ts;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

/* Identify a focused control across re-renders (buttons have no ids). */
function focusSig(n) {
  const d = n.dataset || {};
  return [n.tagName, d.act, d.key, d.path, d.id, d.zoom, n.getAttribute("href"), n.getAttribute("aria-label"), n.textContent.trim().slice(0, 40)].join("|");
}
/* Replace innerHTML only when it changed; keep focus, typing and scroll inside. */
function patch(el, html) {
  if (!el || el._html === html) return false;
  const a = document.activeElement;
  let keep = null, sig = null;
  if (a && el.contains(a) && a.id) keep = { id: a.id, v: a.value, s: a.selectionStart, e: a.selectionEnd };
  else if (a && el.contains(a) && a !== el) sig = focusSig(a);
  const openDetails = $$("details[id]", el).filter((d) => d.open).map((d) => d.id);
  el.innerHTML = html;
  el._html = html;
  openDetails.forEach((id) => { const d = document.getElementById(id); if (d) d.open = true; });
  if (sig) {
    const n = $$("button, a[href], input, summary", el).find((x) => focusSig(x) === sig);
    if (n) n.focus({ preventScroll: true });
  }
  if (keep) {
    const n = document.getElementById(keep.id);
    if (n) { if ("value" in n && keep.v != null && n.tagName === "INPUT") n.value = keep.v; n.focus({ preventScroll: true }); try { n.setSelectionRange(keep.s, keep.e); } catch (_) { } }
  }
  return true;
}

/* ---------- toasts ---------- */
const seenEvents = new Set(JSON.parse(sessionStorage.getItem("rl-seen") || "[]"));
let firstPoll = true;
function toast({ kind = "info", title, msg }) {
  const box = $("#toasts");
  if (!box) return;
  const t = document.createElement("div");
  const cls = kind === "error" ? "error" : ["ready", "pair", "bench"].includes(kind) ? "ok" : "";
  t.className = "toast " + cls;
  t.setAttribute("role", kind === "error" ? "alert" : "status");
  const ic = { error: "alertCircle", ready: "film", started: "play", pair: "link", test: "eye", bench: "gauge" }[kind] || "info";
  t.innerHTML = `<div class="ti">${icon(ic)}</div><div style="flex:1;min-width:0"><b>${esc(title)}</b>${msg ? `<p>${esc(msg)}</p>` : ""}</div>
    <button class="btn ghost icon-only sm" aria-label="Dismiss notification">${icon("x")}</button>`;
  const close = () => { t.classList.add("out"); setTimeout(() => t.remove(), 140); };
  t.querySelector("button").onclick = close;
  box.appendChild(t);
  if (kind !== "error") setTimeout(close, 5000);
  else setTimeout(close, 12000);
}
function handleEvents(events) {
  for (const e of events || []) {
    if (seenEvents.has(e.id)) continue;
    seenEvents.add(e.id);
    if (!firstPoll) toast(e);
  }
  sessionStorage.setItem("rl-seen", JSON.stringify([...seenEvents].slice(-200)));
}

/* ---------- dialogs (focus moves in, Tab stays in, Esc closes, focus returns) ---------- */
function openModal(inner, onClose) {
  const opener = document.activeElement;
  const m = document.createElement("div");
  m.className = "modal";
  m.innerHTML = inner;
  const dlg = m.firstElementChild;
  dlg.setAttribute("role", "dialog");
  dlg.setAttribute("aria-modal", "true");
  const h = dlg.querySelector("h2");
  if (h) { h.id = h.id || "dlg-" + Date.now(); dlg.setAttribute("aria-labelledby", h.id); }
  let closed = false;
  const close = () => {
    if (closed) return; closed = true;
    m.remove(); document.removeEventListener("keydown", key, true);
    if (opener && opener.isConnected) opener.focus();
    onClose && onClose();
  };
  const key = (e) => {
    if (e.key === "Escape") { e.preventDefault(); close(); }
    if (e.key === "Tab") {
      const f = $$('button:not([disabled]), input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])', m);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  };
  m.addEventListener("mousedown", (e) => { if (e.target === m) close(); });
  document.addEventListener("keydown", key, true);
  document.body.appendChild(m);
  setTimeout(() => { if (+getComputedStyle(m).opacity < 0.5) document.documentElement.classList.remove("anim"); }, 600);
  const f = m.querySelector("[data-autofocus]") || m.querySelector("button");
  f && f.focus();
  return { el: m, close };
}
function lightbox(src, caption, src2, caption2) {
  const one = (s, c) => `<figure><img src="${s}" alt="${esc(c)}"><figcaption>${esc(c)}</figcaption></figure>`;
  const m = openModal(`<div class="lightbox"><div class="bar-top"><h2 class="small" style="flex:1;font-weight:600">${src2 ? "Compare frames" : esc(caption)}</h2>
      <button class="btn icon-only" data-autofocus aria-label="Close preview">${icon("x")}</button></div>
    <div class="imgs">${one(src, caption)}${src2 ? one(src2, caption2) : ""}</div></div>`);
  m.el.querySelector("button").onclick = m.close;
}
function confirmBox(title, text, yes = "Continue", danger = false) {
  return new Promise((res) => {
    let answered = false;
    const m = openModal(`<div class="modal-card"><h2>${esc(title)}</h2><p>${esc(text)}</p>
      <div class="foot"><button class="btn ghost" data-no>Cancel</button><button class="btn ${danger ? "danger" : "primary"}" data-yes data-autofocus>${esc(yes)}</button></div></div>`,
      () => { if (!answered) res(false); });
    m.el.querySelector("[data-no]").onclick = () => m.close();
    m.el.querySelector("[data-yes]").onclick = () => { answered = true; res(true); m.close(); };
  });
}
async function copyText(text, btn) {
  try { await navigator.clipboard.writeText(text); }
  catch (_) { const t = document.createElement("textarea"); t.value = text; document.body.appendChild(t); t.select(); document.execCommand("copy"); t.remove(); }
  if (btn) { const o = btn.innerHTML; btn.innerHTML = icon("check") + " Copied"; setTimeout(() => { if (btn.isConnected) btn.innerHTML = o; }, 1600); }
  toast({ kind: "pair", title: "Copied to clipboard" });
}

/* Auto-update status line, shared by both windows. */
function updateLine(u) {
  if (!u) return "";
  if (u.disabled) return `Automatic updates off (${esc(u.disabled)}).`;
  const when = u.checked ? " · checked " + ago(u.checked) : "";
  return {
    "idle": "Checking for updates shortly…", "checking": "Checking for updates…", "up-to-date": `Up to date${when}.`,
    "downloading": `Downloading version ${esc(u.latest)}…`, "ready": `Version ${esc(u.staged)} downloaded. Installs automatically when nothing is rendering.`,
    "waiting": `Version ${esc(u.staged)} installs after the current frame.`, "installing": `Installing version ${esc(u.staged)}…`,
    "error": `Update check failed: ${esc(u.error)}. Retrying later.`,
  }[u.status] || "";
}

/* Delegated clicks: <button data-act="name" data-key="..."> and <button data-zoom="url"> */
document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-act]");
  if (t && t.tagName !== "INPUT" && window.onAct) { e.preventDefault(); window.onAct(t.dataset.act, t.dataset, t); return; }
  const th = e.target.closest("[data-zoom]");
  if (th) lightbox(th.dataset.zoom, th.dataset.cap || "", th.dataset.zoom2, th.dataset.cap2);
});

let polling = false, S = null;
async function poll(now) {
  if (polling && !now) return;
  polling = true;
  try {
    const r = await fetch("/api/state");
    S = await r.json();
    if (window._rlVersion && S.version && S.version !== window._rlVersion) { location.reload(); return; }   // engine updated
    window._rlVersion = window._rlVersion || S.version;
    window.render && window.render(S);
    handleEvents(S.events);
    firstPoll = false;
    $("#offline") && $("#offline").classList.add("hidden");
  } catch (e) {
    $("#offline") && $("#offline").classList.remove("hidden");
  } finally { polling = false; }
}
/* Poll fast only when it matters: 1 s while something runs and the window is visible,
   3 s when idle, 10 s when the window is hidden or minimised. */
let lastPoll = 0;
function pollEvery() {
  if (document.hidden) return 10000;
  const s = S || {};
  const active = (s.task && s.task.running) || (s.job && (s.role === "worker" || s.job.state === "running")) ||
    (s.bench && s.bench.state === "running") || s.current || (s.mac_worker && s.mac_worker.current) || (s.pending || []).length;
  return active ? 1000 : 3000;
}
setInterval(() => { if (Date.now() - lastPoll >= pollEvery() - 50) { lastPoll = Date.now(); poll(); } }, 500);
document.addEventListener("visibilitychange", () => { if (!document.hidden) { lastPoll = Date.now(); poll(true); } });
window.addEventListener("load", () => { lastPoll = Date.now(); poll(true); });
