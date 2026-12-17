/* RenderLink controller (Mac).
   Flow: Import .blend -> Check -> Preview on Mac -> Start render -> Live progress -> Video ready. */
$("#mark").innerHTML = icon("logo");
const MAC_NODE_CMD = "curl -fsSL https://raw.githubusercontent.com/Mukesh7841/RenderLink/main/install.sh | bash -s node";
let audioPath = null;
let hideJob = localStorage.getItem("rl-hide-job");
let route = "render";
let routeChanged = true;

const ROUTES = [
  { id: "render", label: "Render", icon: "zap" },
  { id: "devices", label: "Devices", icon: "monitor" },
  { id: "speed", label: "Speed test", icon: "gauge" },
  { id: "history", label: "History", icon: "history" },
];
function readRoute() {
  const r = (location.hash || "").replace(/^#\/?/, "") || "render";
  route = [...ROUTES.map((x) => x.id), "settings"].includes(r) ? r : "render";
  routeChanged = true;
}
window.addEventListener("hashchange", () => {
  readRoute();
  if (S) window.render(S);
  const h = $("#page h1");
  if (h) { h.setAttribute("tabindex", "-1"); h.focus({ preventScroll: true }); }
  $("#main").scrollTop = 0;
});
readRoute();

const isMac = (wid) => wid === "mac";
const who = (wid, j) => isMac(wid) ? "Mac" : ((j && j.workers && j.workers[wid] && j.workers[wid].name) || peerName(wid));
const tone = (wid) => (isMac(wid) ? "mac" : "pc");
function peerName(id) {
  const p = (S && S.peers || []).find((x) => x.id === id || x.short === id);
  return p ? cleanName(p.name) : "Render PC";
}
const cleanName = (n) => String(n || "").replace(/\s*\(host\)$/i, "");
const frameOf = (k) => parseInt(String(k).split("_")[1], 10);
const partOf = (k) => parseInt(String(k).slice(1), 10);
function arOf(res) { return res && res[0] && res[1] ? { ar: `${res[0]} / ${res[1]}`, portrait: res[1] > res[0] } : { ar: "16 / 9", portrait: false }; }

/* ---------- files ---------- */
async function pickFiles() {
  let files = [];
  if (hasApi()) files = await window.pywebview.api.pick_files();
  else {
    const t = prompt("Full path of each .blend file, one per line:");
    files = (t || "").split(/\n|,/).map((s) => s.trim()).filter(Boolean);
  }
  if (files && files.length) startImport(files);
}
function startImport(files) {
  const blends = files.filter((f) => f.toLowerCase().endsWith(".blend"));
  if (!blends.length) return toast({ kind: "error", title: "Only .blend files", msg: "Drop Blender scene files (.blend)." });
  localStorage.removeItem("rl-hide-job"); hideJob = null;
  audioPath = null;
  if (route !== "render") location.hash = "#/render";
  act("pack", { files: blends });
}
window.rlDropped = (files) => startImport(files);

/* ---------- actions ---------- */
window.onAct = async (a, d, btn) => {
  const job = S && S.job;
  switch (a) {
    case "pick": return pickFiles();
    case "discard":
      if (await confirmBox("Remove this file?", "It disappears from the screen. Your .blend, the packed copy and the preview frames stay on disk.", "Remove"))
        act("discard_draft");
      return;
    case "test-add": {
      const inp = $("#addFrame");
      const v = inp.value.trim();
      const err = $("#addFrameErr");
      if (!/^(\d+:)?\d+$/.test(v)) {
        inp.setAttribute("aria-invalid", "true");
        err.textContent = v ? "Use a frame number like 879, or scene:frame like 2:150." : "Enter a frame number.";
        inp.focus(); return;
      }
      inp.removeAttribute("aria-invalid"); err.textContent = "";
      const r = await act("test", { add: v }, btn);
      if (r && r.ok) { inp.value = ""; } else if (r && r.error) { inp.setAttribute("aria-invalid", "true"); err.textContent = r.error; }
      return;
    }
    case "test-redo": return act("test", { redo: true }, btn);
    case "cancel": return act("cancel_task", {}, btn);
    case "audio":
      audioPath = hasApi() ? await window.pywebview.api.pick_audio() : (prompt("Path to an audio file (wav/mp3/m4a):") || null);
      return poll(true);
    case "audio-clear": audioPath = null; return poll(true);
    case "render": return act("render", { audio: audioPath }, btn, "Render on Mac only");
    case "stop":
      if (await confirmBox("Stop this render?", "Machines finish their current frame and stop. Nothing is deleted; Resume continues where it stopped.", "Stop render", true))
        act("stop", { job: job.id }, btn);
      return;
    case "resume": return act("resume", { job: job.id }, btn);
    case "redo": return act("redo", { job: job.id, keys: [d.key] }, btn);
    case "redo-all": return act("redo", { job: job.id, keys: job.warnings.map((w) => w.key) }, btn);
    case "ignore": return act("ignore", { job: job.id, keys: [d.key] }, btn);
    case "ignore-all": return act("ignore", { job: job.id, keys: job.warnings.map((w) => w.key) }, btn);
    case "open": return act("open", { path: d.path });
    case "reveal": return act("open", { path: d.path, reveal: true });
    case "new-job": localStorage.setItem("rl-hide-job", job.id); hideJob = job.id; act("discard_draft"); return;
    case "remake": {
      const au = hasApi() ? await window.pywebview.api.pick_audio() : prompt("Audio file path (leave empty for no audio):");
      return act("remake_video", { job: job.id, audio: au || "" }, btn);
    }
    case "retry-video": return act("remake_video", { job: job.id }, btn);
    case "allow": return act("allow", { id: d.id, name: d.name }, btn);
    case "deny": return act("deny", { id: d.id }, btn);
    case "remove-peer":
      if (await confirmBox(`Remove ${d.name}?`, "It stops receiving work. To link it again, send it the connect code.", "Remove device", true))
        act("remove_peer", { id: d.id });
      return;
    case "copy": return copyText(btn.dataset.text || S.code, btn);
    case "bench": return act("bench", { n: 10 }, btn);
    case "go": location.hash = "#/" + d.to; return;
    case "pick-blender": {
      if (!hasApi()) return;
      const p = await window.pywebview.api.pick_blender();
      if (p) $("#sBl").value = p;
      return;
    }
    case "pick-out": {
      if (!hasApi() || !window.pywebview.api.pick_folder) return;
      const p = await window.pywebview.api.pick_folder();
      if (p) $("#sOut").value = p;
      return;
    }
    case "save-settings": return saveSettings(btn);
    case "check-update": return act("check_update", {}, btn);
    case "install-update":
      if (await confirmBox("Install the update now?", "RenderLink restarts in a few seconds. A running render pauses briefly and continues where it stopped.", "Install and restart"))
        act("install_update", {}, btn);
      return;
    case "quit":
      if (await confirmBox("Quit RenderLink?", "A running render stops after the current frame and continues next time you open the app. Render devices get no new work meanwhile.", "Quit", true)) {
        await api("quit"); window.close();
      }
      return;
  }
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.id === "addFrame") { e.preventDefault(); if (e.isComposing) return; window.onAct("test-add", {}, $('[data-act="test-add"]')); }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "macRenders") act("settings", { mac_renders: e.target.checked });
});

/* ---------- small pieces ---------- */
function pipeline(n) {
  const names = ["Import", "Check", "Preview", "Render", "Deliver"];
  return `<ol class="pipeline" aria-label="Progress">${names.map((t, i) =>
    `<li class="${i < n ? "done" : i === n ? "now" : ""}" ${i === n ? 'aria-current="step"' : ""}><span class="b">${i < n ? icon("check", "sm") : i + 1}</span>${t}${i < n ? '<span class="sr-only"> (done)</span>' : ""}</li>`).join("")}</ol>`;
}
function notes(items, cls, ic) { return items.map((m) => `<div class="note ${cls}">${icon(ic)}<div class="wrap-any">${esc(m)}</div></div>`).join(""); }
function splitMsg(m) { const i = m.indexOf(": "); return i > 0 && i < 60 ? [m.slice(0, i), m.slice(i + 2)] : [null, m]; }
function taskBar(t, cancel = true) {
  if (!t || !t.running) return "";
  const pct = Math.round((t.frac || 0) * 100);
  return `<div class="stack" role="status" aria-live="polite">
    <div class="row">${SPIN}<b class="grow" style="flex:1;font-size:14px">${esc(t.msg)}</b><span class="muted num small">${pct}%</span>
    ${cancel ? `<button class="btn ghost sm" data-act="cancel">${icon("x")} Cancel</button>` : ""}</div>
    <div class="bar thin ${pct ? "" : "indet"}"><i class="b" style="width:${pct}%"></i></div></div>`;
}
function headActions(html) { return `<div class="actions">${html}</div>`; }
function chipState(state, assembling) {
  if (assembling) return `<span class="chip info live"><span class="dot"></span>Encoding video</span>`;
  return { running: `<span class="chip accent live"><span class="dot"></span>Rendering</span>`, stopped: `<span class="chip warn"><span class="dot"></span>Stopped</span>`, done: `<span class="chip ok"><span class="dot"></span>Complete</span>` }[state] || `<span class="chip">${esc(state)}</span>`;
}

/* ---------- Render: empty ---------- */
function viewEmpty(s) {
  const recent = (s.history || []).slice(0, 3);
  return `<div class="page-head"><div class="t"><div class="eyebrow">${icon("zap", "sm")} Render</div><h1>Start a render</h1>
      <p class="sub">Drop your Blender scenes. RenderLink checks them, previews a few frames on this Mac, then renders on both machines and brings the video back.</p></div></div>
    <section class="drop enter" id="dropzone" aria-labelledby="drop-h">
      <div class="glyph">${icon("upload")}</div>
      <h2 id="drop-h" style="font-size:22px">Drop .blend files here</h2>
      <p>One file or a whole reel of scenes. Several files become one video, in name order.</p>
      <div class="row wrap" style="justify-content:center"><button class="btn primary lg" data-act="pick">${icon("file")} Choose files</button></div>
      <p class="xs muted">Nothing goes to other devices until you start the render.</p>
    </section>
    <section class="card enter"><div class="how">
      <div class="s"><span class="n">1</span><div><b>Check</b><span>Blender version, camera, frame range, missing textures and output settings.</span></div></div>
      <div class="s"><span class="n">2</span><div><b>Preview</b><span>First, middle and last frame at final quality, plus any frame you pick.</span></div></div>
      <div class="s"><span class="n">3</span><div><b>Render</b><span>Split into chunks across both machines, resumes after any crash, then encoded to MP4.</span></div></div>
    </div></section>
    ${recent.length ? `<section class="card enter"><div class="card-h"><h2>Recent renders</h2><button class="btn ghost sm" data-act="go" data-to="history">View all</button></div>${historyList(recent, s)}</section>` : ""}`;
}

/* ---------- Render: draft (check + preview) ---------- */
function viewDraft(d, t, s) {
  const checking = ["checking", "packing"].includes(d.state);
  const tests = d.tests || {};
  const keys = [...(d.default_tests || []), ...(d.extra_tests || [])].filter((k, i, a) => a.indexOf(k) === i);
  const done = keys.filter((k) => tests[k] && tests[k].jpg);
  const step = checking || d.state === "error" ? 1 : done.length < keys.length ? 2 : 3;
  const parts = d.parts || [];
  const p0 = parts[0] || {};
  const { ar, portrait } = arOf(p0.resolution);
  const testing = t.running && t.kind === "test";
  const total = d.total_frames || parts.reduce((a, p) => a + p.frame_end - p.frame_start + 1, 0);
  const g = d.gpu || {};
  const sub = [`${d.files.length} file${d.files.length > 1 ? "s" : ""}`, d.blender_version && "Blender " + d.blender_version, g.backend && `${g.backend} GPU`].filter(Boolean).join(" · ");
  const status = d.state === "packed" ? `<span class="chip ok"><span class="dot"></span>Checks passed</span>` : d.state === "error" ? `<span class="chip bad"><span class="dot"></span>Needs fixing</span>` : `<span class="chip info live"><span class="dot"></span>Checking</span>`;

  let h = `<div class="page-head"><div class="t"><div class="eyebrow">${icon("file", "sm")} New render ${status}</div><h1>${esc(d.name)}</h1><p class="sub">${esc(sub)}</p></div>
      ${headActions(`<button class="btn ghost" data-act="discard">${icon("trash")} Remove</button>`)}</div>
    ${pipeline(step)}`;

  if (checking || (t.running && t.kind === "pack")) h += `<section class="card enter">${taskBar(t, false)}<p class="help" style="margin-top:12px">Blender opens each file in the background with scripts disabled, checks it, and saves a packed copy. Your original file is never changed.</p></section>`;
  if (d.errors && d.errors.length) {
    h += `<section class="card enter" aria-labelledby="err-h"><div class="card-h">${icon("alertCircle")}<h2 id="err-h">Fix ${d.errors.length === 1 ? "this" : "these " + d.errors.length + " issues"} before rendering</h2></div>
      <div class="stack">${notes(d.errors, "err", "alertCircle")}</div>
      <div class="row" style="margin-top:16px"><button class="btn primary" data-act="pick">${icon("file")} Choose files again</button><span class="help">Fix it in Blender, save, then import again.</span></div></section>`;
  }
  if (d.state !== "packed") return h;

  // left: preview frames
  let left = `<section class="card enter" aria-labelledby="pv-h"><div class="card-h"><h2 id="pv-h">Preview frames</h2>
      <button class="btn sm" data-act="test-redo" ${t.running ? "disabled" : ""}>${icon("refresh")} Render again</button></div>
    <p class="card-sub">Rendered on this Mac at final quality. Click a frame to view it full size.</p>`;
  if (testing) left += `<div style="margin-bottom:16px">${taskBar(t)}</div>`;
  if (!t.running && t.error && t.kind === "test") left += `<div style="margin-bottom:16px">${notes([t.error], "err", "alertCircle")}</div>`;
  left += `<div class="frames ${portrait ? "portrait" : ""}" style="--ar:${ar}">`;
  keys.forEach((k, i) => {
    const te = tests[k], f = frameOf(k), part = partOf(k);
    const lbl = (parts.length > 1 ? `S${part + 1} · ` : "") + f;
    const role = i === 0 && (d.default_tests || []).includes(k) ? "First" : (d.default_tests || []).indexOf(k) === 1 ? "Middle" : (d.default_tests || []).indexOf(k) === 2 ? "Last" : "Custom";
    let cell;
    if (te && te.jpg) cell = `<button class="thumb" data-zoom="${img(te.png || te.jpg, te.ts)}" data-cap="Frame ${f} · ${te.secs}s on Mac" aria-label="View frame ${f} full size"><img src="${img(te.jpg, te.ts)}" alt="Preview of frame ${f}"></button>`;
    else if (te && te.error) cell = `<div class="thumb err"><div class="center">${icon("alertCircle")}<span>Frame ${f} failed<br>${esc(te.error)}</span></div></div>`;
    else cell = `<div class="thumb pending ${testing ? "busy" : ""}" aria-busy="${testing}"><div class="center">${testing ? "Rendering…" : "Waiting"}</div></div>`;
    left += `<div class="frame-cell">${cell}<div class="meta"><span>${role} · <b class="text-2">${esc(lbl)}</b></span><span>${te && te.secs ? te.secs + "s" : ""}</span></div></div>`;
  });
  left += `<div class="frame-cell"><div class="add-frame" style="aspect-ratio:${ar}">
      <label for="addFrame" class="label">Add a frame</label>
      <div class="row"><input id="addFrame" class="input num" inputmode="numeric" autocomplete="off" placeholder="${parts.length > 1 ? "2:150" : p0.frame_start + Math.round((p0.frame_end - p0.frame_start) / 3)}" aria-describedby="addFrameErr addFrameHelp">
      <button class="btn icon-only" data-act="test-add" aria-label="Render this frame" ${t.running ? "disabled" : ""}>${icon("plus")}</button></div>
      <span id="addFrameErr" class="err-text" aria-live="polite"></span>
      <span id="addFrameHelp" class="help">${parts.length > 1 ? "scene:frame, e.g. 2:150" : `${p0.frame_start}–${p0.frame_end}`}</span>
    </div><div class="meta"><span>&nbsp;</span></div></div></div></section>`;

  // right: scene, checks, render
  const avg = done.length ? done.reduce((a, k) => a + tests[k].secs, 0) / done.length : null;
  const ratio = s.bench && s.bench.ratio;
  const online = (s.peers || []).filter((p) => p.connected && p.worker.alive && p.worker.version_match !== false);
  let sceneCard = `<section class="card enter" aria-labelledby="sc-h"><div class="card-h"><h2 id="sc-h">Scene</h2>${parts.length > 1 ? `<span class="chip">${parts.length} scenes</span>` : ""}</div>
    <dl class="kv">
      <dt>Frames</dt><dd>${fmtInt(total)}${parts.length === 1 ? ` <span class="muted" style="font-weight:500">(${p0.frame_start}–${p0.frame_end})</span>` : ""}</dd>
      <dt>Resolution</dt><dd>${p0.resolution ? p0.resolution.join(" × ") : "—"}</dd>
      <dt>Frame rate</dt><dd>${p0.fps ?? "—"} fps</dd>
      <dt>Length</dt><dd>${p0.fps ? fmtDur(total / p0.fps) : "—"}</dd>
      <dt>Engine</dt><dd>${esc((p0.engine || "—").replace("BLENDER_", "").replace("_NEXT", ""))}</dd>
      <dt>Samples</dt><dd>${p0.samples ?? "—"}</dd>
      <dt>Camera</dt><dd>${esc(p0.camera || "—")}</dd>
    </dl>
    ${parts.length > 1 ? `<details id="scenesList" style="margin-top:12px"><summary>All scenes</summary><div class="list" style="margin-top:4px">${parts.map((p, i) => `<div class="it"><span class="chip">${i + 1}</span><div class="grow"><div class="t">${esc(p.label)}</div><div class="s num">${p.frame_start}–${p.frame_end} · ${esc(p.camera || "no camera")} · ${p.samples ?? "?"} samples</div></div></div>`).join("")}</div></details>` : ""}
    <p class="help" style="margin-top:12px">Samples, resolution and look are never changed. Frames are saved as PNG and the right GPU is picked on each machine.</p></section>`;

  const warns = d.warnings || [];
  let checksCard = `<section class="card enter" aria-labelledby="ck-h"><div class="card-h"><h2 id="ck-h">Checks</h2>${warns.length ? `<span class="chip warn">${warns.length} to review</span>` : `<span class="chip ok">${icon("check", "sm")} All clear</span>`}</div>
    ${warns.length ? `<div class="stack">${warns.map((w) => { const [who_, m] = splitMsg(w); return `<div class="note warn">${icon("alert")}<div class="wrap-any">${who_ && parts.length > 1 ? `<b>${esc(who_)}</b><br>` : ""}${esc(m)}</div></div>`; }).join("")}</div>`
      : `<div class="note ok">${icon("checkCircle")}<div>Camera, frame range, textures and caches all found.</div></div>`}</section>`;

  const est = avg ? avg * total : null;
  const right = `<section class="card enter" aria-labelledby="go-h" style="border-color:var(--accent-line)"><div class="card-h"><h2 id="go-h">Render</h2></div>
    <dl class="kv">
      <dt>Mac alone</dt><dd>${est ? "≈ " + fmtDur(est) : `<span class="muted" style="font-weight:500">after preview</span>`}</dd>
      <dt>With ${online.length > 1 ? "all devices" : "render PC"}</dt><dd>${est && ratio ? "≈ " + fmtDur(est / (1 + ratio)) : `<span class="muted" style="font-weight:500">${ratio ? "after preview" : "run a speed test"}</span>`}</dd>
      <dt>Renders on</dt><dd>${s.settings.mac_renders ? '<span class="chip mac">Mac</span> ' : ""}${online.length ? online.map((p) => `<span class="chip pc">${esc(cleanName(p.name))}</span>`).join(" ") : `<span class="chip warn">No device online</span>`}</dd>
    </dl>
    <div class="divider"></div>
    <div class="row wrap" style="justify-content:space-between">
      <span class="label">Audio <span class="muted" style="font-weight:500">(optional)</span></span>
      ${audioPath ? `<span class="row" style="min-width:0"><span class="chip info wrap-any" title="${esc(audioPath)}">${icon("music", "sm")} ${esc(base(audioPath))}</span><button class="btn ghost icon-only sm" data-act="audio-clear" aria-label="Remove audio">${icon("x")}</button></span>`
      : `<button class="btn ghost sm" data-act="audio">${icon("music")} Add audio</button>`}
    </div>
    <button class="btn primary lg block" style="margin-top:16px" data-act="render" ${t.running ? "disabled" : ""}>${icon("play")} Start render</button>
    <p class="help" style="margin-top:10px">${done.length < keys.length ? "Preview frames are still rendering. You can start anyway." : "Nothing is sent to other devices until you press this."}</p></section>`;

  return h + `<div class="grid two"><div class="stack lg">${left}</div><div class="stack lg">${right}${checksCard}${sceneCard}</div></div>`;
}

/* ---------- Render: live job ---------- */
function deviceCard(wid, w, j) {
  const cur = w.current && w.current.frame != null ? w.current.frame : null;
  let st;
  if (!w.alive) st = `<span class="chip bad"><span class="dot"></span>${w.connected === false ? "Offline" : "Not responding"}</span>`;
  else if (w.version_ok === false) st = `<span class="chip bad">Version mismatch</span>`;
  else if (w.paused) st = `<span class="chip warn"><span class="dot"></span>Paused</span>`;
  else if (w.stale && j.state === "running") st = `<span class="chip ${tone(wid)} live" title="Still connected. Waiting for its latest update."><span class="dot"></span>Rendering · ${ago(w.age)}</span>`;
  else if (cur != null && j.state === "running") st = `<span class="chip ${tone(wid)} live"><span class="dot"></span>Frame ${cur}</span>`;
  else st = `<span class="chip"><span class="dot"></span>${w.current && w.current.waiting && j.state === "running" ? esc(w.current.waiting) : "Idle"}</span>`;
  const transit = !isMac(wid) && w.frames > (w.received || 0) ? `<p class="small text-2" style="margin-top:6px">${fmtInt(w.frames - (w.received || 0))} rendered frames on the way to this Mac</p>` : "";
  const sum = Object.values(j.workers).reduce((a, x) => a + (x.frames || 0), 0);
  const share = sum ? Math.round((w.frames / sum) * 100) : 0;
  return `<div class="device ${tone(wid)}">
    <div class="top"><div class="avatar ${tone(wid)}">${icon(isMac(wid) ? "laptop" : "monitor")}</div>
      <div class="grow"><b>${esc(isMac(wid) ? "This Mac" : cleanName(w.name))}</b><span>${esc(w.gpu && w.gpu.backend ? w.gpu.backend + (w.gpu.gpus && w.gpu.gpus[0] ? " · " + w.gpu.gpus[0] : "") : isMac(wid) ? "Mac" : "Render PC")}</span></div>${st}</div>
    <div class="nums"><div><div class="k">Frames</div><div class="v">${fmtInt(w.frames)}</div></div><div><div class="k">Per frame</div><div class="v">${w.avg ? w.avg + "s" : "—"}</div></div><div><div class="k">Share</div><div class="v">${share}%</div></div></div>${transit}
  </div>`;
}
function ago(sec) { sec = Math.max(0, Math.round(sec || 0)); return sec < 90 ? `${sec}s ago` : `${Math.round(sec / 60)} min ago`; }
function frameMap(j) {
  const cm = j.chunk_map || [];
  if (!cm.length) return "";
  const size = cm[0] ? cm[0][4] : 10;
  const cells = cm.map(([part, a, b, n, tot, by]) => {
    const cls = [by ? tone(by) : "", n >= tot ? "done" : "", by && n < tot && j.state === "running" ? "work" : ""].join(" ");
    const lbl = `${j.parts.length > 1 ? "Scene " + (part + 1) + ", " : ""}frames ${a}–${b}: ${n} of ${tot}${by ? " · " + who(by, j) : " · not started"}`;
    return `<div class="c ${cls}" title="${esc(lbl)}"><i style="height:${Math.round((n / tot) * 100)}%"></i></div>`;
  }).join("");
  const byW = {};
  cm.forEach((c) => { if (c[5]) byW[c[5]] = (byW[c[5]] || 0) + 1; });
  const summary = Object.entries(byW).map(([w, n]) => `${who(w, j)} has ${n} chunks`).join(", ");
  return `<section class="card enter" aria-labelledby="fm-h"><div class="card-h"><h2 id="fm-h">Frame map</h2><span class="muted small num">${j.chunks_done} / ${j.chunks_total} chunks</span></div>
    <p class="card-sub">Each square is a chunk of ${size} frames. Colour shows which machine renders it; fill shows how far it got.</p>
    <div class="fmap" role="img" aria-label="${esc(j.chunks_done + " of " + j.chunks_total + " chunks complete. " + summary)}">${cells}</div>
    <div class="legend" style="margin-top:14px"><span><i class="swatch mac"></i>Mac</span><span><i class="swatch pc"></i>Render PC</span><span><i class="swatch idle"></i>Not started</span></div></section>`;
}
function viewJob(j, t, s) {
  const complete = j.state === "done" && j.video;
  const pct = j.total ? Math.floor((j.rendered / j.total) * 100) : 0;
  const pctA = j.total ? (j.arrived / j.total) * 100 : 0;
  const elapsed = (j.done_at || s.now) - (j.started_at || j.created);
  const { ar, portrait } = arOf(j.resolution);
  const speed = elapsed > 30 && j.rendered ? (j.rendered / elapsed) * 60 : null;
  const sub = [`${fmtInt(j.total)} frames`, j.resolution && j.resolution.join(" × "), j.fps && j.fps + " fps", j.parts.length > 1 && j.parts.length + " scenes"].filter(Boolean).join(" · ");

  let actions = "";
  if (j.state === "running") actions = `<button class="btn danger" data-act="stop">${icon("stop")} Stop</button>`;
  if (j.state === "stopped") actions = `<button class="btn primary" data-act="resume">${icon("play")} Resume</button>`;
  if (complete) actions = `<button class="btn" data-act="new-job">${icon("plus")} New render</button>`;
  let h = `<div class="page-head"><div class="t"><div class="eyebrow">${icon("zap", "sm")} Render ${chipState(j.state, j.assembling)}</div><h1>${esc(j.name)}</h1><p class="sub">${esc(sub)}</p></div>${headActions(actions)}</div>
    ${pipeline(complete ? 5 : j.assembling || (j.state === "done") ? 4 : 3)}`;

  if (complete) {
    const v = j.video;
    h += `<section class="done-hero ${portrait ? "portrait" : ""} enter">
      <div class="player"><video controls preload="metadata" src="${img(v.mp4, v.ts)}" aria-label="Rendered video ${esc(j.name)}"></video></div>
      <div class="card stack lg"><div class="row"><div class="avatar" style="background:var(--success-soft);color:var(--success);border-color:rgba(52,211,153,.3)">${icon("checkCircle")}</div><div><h2>Video ready</h2><p class="small muted">${ago(j.done_at || v.ts, s.now)}</p></div></div>
        <dl class="kv"><dt>Frames</dt><dd>${fmtInt(j.total)}</dd><dt>Total time</dt><dd>${fmtDur(elapsed)}</dd><dt>File size</dt><dd>${fmtBytes(v.size)}</dd><dt>Audio</dt><dd>${v.audio ? esc(base(v.audio)) : "None"}</dd>
          ${Object.entries(j.workers).filter(([, w]) => w.frames).map(([id, w]) => `<dt>${esc(isMac(id) ? "Mac" : cleanName(w.name))}</dt><dd>${fmtInt(w.frames)} frames</dd>`).join("")}</dl>
        <div class="stack">
          <button class="btn primary block" data-act="open" data-path="${esc(v.mp4)}">${icon("external")} Open in player</button>
          <div class="row wrap"><button class="btn" style="flex:1 1 130px" data-act="reveal" data-path="${esc(v.mp4)}">${icon("folder")} Show in Finder</button><button class="btn" style="flex:1 1 130px" data-act="open" data-path="${esc(v.frames)}">${icon("film")} PNG frames</button></div>
          <button class="btn ghost block" data-act="remake">${icon("music")} Re-encode with audio</button>
        </div>
        <p class="help">The PNG folder starts at 0000.png, ready for <span class="mono">finish.py</span>.</p></div></section>`;
  }

  // progress
  let left = "";
  if (!complete) {
    left += `<section class="card enter" aria-labelledby="pg-h"><h2 id="pg-h" class="sr-only">Progress</h2>
      <div class="progress-hero"><div><div class="big-pct num" role="img" aria-label="${pct} percent rendered">${pct}<small>%</small></div><div class="small muted" style="margin-top:6px">${fmtInt(j.rendered)} of ${fmtInt(j.total)} frames</div></div>
        <div class="stack"><div class="bar" aria-hidden="true"><i class="a" style="width:${pct}%"></i><i class="b" style="width:${pctA.toFixed(1)}%"></i></div>
          <div class="legend"><span><i class="swatch" style="background:var(--accent)"></i>On this Mac: <b class="num">${fmtInt(j.arrived)}</b></span><span><i class="swatch" style="background:rgba(255,138,61,.35)"></i>Rendered: <b class="num">${fmtInt(j.rendered)}</b></span></div></div></div>
      <div class="stats" style="margin-top:20px">
        <div class="stat"><div class="k">${icon("timer", "sm")} Time left</div><div class="v">${j.state === "running" ? fmtDur(j.eta) : "—"}</div></div>
        <div class="stat"><div class="k">${icon("clock", "sm")} Elapsed</div><div class="v">${fmtDur(elapsed)}</div></div>
        <div class="stat"><div class="k">${icon("activity", "sm")} Speed</div><div class="v">${speed ? speed.toFixed(1) : "—"} <small>frames/min</small></div></div>
      </div>
      ${j.assembling ? `<div class="note info" style="margin-top:16px">${SPIN}<div>All frames are in. Encoding the MP4…</div></div>` : ""}
      ${j.state === "stopped" ? `<div class="note warn" style="margin-top:16px">${icon("pause")}<div>Stopped. Finished frames are safe. Press <b>Resume</b> to continue.</div></div>` : ""}
    </section>`;
    left += frameMap(j);
  }
  if (j.error) left += `<div class="note err">${icon("alertCircle")}<div style="flex:1">${esc(j.error)}</div><button class="btn sm" data-act="retry-video">${icon("refresh")} Retry</button></div>`;
  if (j.errors && j.errors.length) left += `<div class="stack">${j.errors.map((e) => `<div class="note err">${icon("alertCircle")}<div class="wrap-any"><b>${esc(who(e.worker, j))}</b><pre>${esc(e.msg)}</pre></div></div>`).join("")}</div>`;

  if (j.first) {
    const f = j.first;
    const v = f.verdict || "";
    const tn = v === "OK" ? "ok" : v.startsWith("Large") ? "bad" : v ? "warn" : "";
    left += `<section class="card enter" aria-labelledby="ff-h"><div class="card-h"><h2 id="ff-h">First frame from ${esc(who(f.worker, j))}</h2>
        ${v ? `<span class="chip ${tn}">${icon(tn === "ok" ? "check" : "alert", "sm")} ${tn === "ok" ? "Matches preview" : esc(v)}${f.diff != null ? ` · ${(f.diff * 100).toFixed(1)}% diff` : ""}</span>` : ""}</div>
      <div class="compare ${portrait ? "portrait" : ""}" style="--ar:${ar}">
        <div class="side"><div class="label"><i class="swatch mac"></i>Mac preview${f.test_key ? " · frame " + frameOf(f.test_key) : ""}</div>${f.test_jpg ? `<button class="thumb" style="--ar:${ar}" data-zoom="${img(f.test_jpg)}" data-cap="Mac preview" data-zoom2="${img(f.jpg)}" data-cap2="${esc(who(f.worker, j))} · frame ${f.frame}" aria-label="Compare frames side by side"><img src="${img(f.test_jpg)}" alt="Mac preview frame"></button>` : `<div class="thumb pending" style="--ar:${ar}"><div class="center">No preview of this frame</div></div>`}</div>
        <div class="side"><div class="label"><i class="swatch ${tone(f.worker)}"></i>${esc(who(f.worker, j))} · frame ${f.frame}</div><button class="thumb" style="--ar:${ar}" data-zoom="${img(f.test_jpg || f.jpg)}" data-cap="Mac preview" data-zoom2="${f.test_jpg ? img(f.jpg) : ""}" data-cap2="${esc(who(f.worker, j))} · frame ${f.frame}" aria-label="Compare frames side by side"><img src="${img(f.jpg)}" alt="First rendered frame"></button></div>
      </div>${tn && tn !== "ok" ? `<div class="note warn" style="margin-top:16px">${icon("alert")}<div>The frames look different. Open them side by side. If something is wrong, press <b>Stop</b>.</div></div>` : ""}</section>`;
  }

  if (j.warnings && j.warnings.length) {
    left += `<section class="card enter" aria-labelledby="ow-h" style="border-color:rgba(251,191,36,.35)"><div class="card-h">${icon("alert")}<h2 id="ow-h">${j.warnings.length} frame${j.warnings.length > 1 ? "s" : ""} look wrong</h2>
        <button class="btn ghost sm" data-act="ignore-all">They're fine</button><button class="btn sm" data-act="redo-all">${icon("refresh")} Re-render all</button></div>
      <p class="card-sub">Much darker, brighter or different from the frames around them. Re-render moves the old file to a "rejected" folder; nothing is deleted.</p>
      <div class="frames sm ${portrait ? "portrait" : ""}" style="--ar:${ar}">${j.warnings.map((w) => {
        const f = frameOf(w.key);
        return `<div class="frame-cell"><button class="thumb bad" ${w.jpg ? `data-zoom="${img(w.jpg)}" data-cap="Frame ${f}: ${esc(w.reason)}"` : ""} aria-label="View frame ${f}">${w.jpg ? `<img src="${img(w.jpg)}" alt="Frame ${f}">` : ""}<span class="tag">${f}</span></button>
          <span class="xs" style="color:var(--warning)">${esc(w.reason)}</span>
          <div class="row" style="gap:6px"><button class="btn sm" style="flex:1" data-act="redo" data-key="${w.key}">Re-render</button><button class="btn ghost sm" data-act="ignore" data-key="${w.key}" aria-label="Frame ${f} is fine">${icon("check")}</button></div></div>`;
      }).join("")}</div></section>`;
  }

  if (j.recent && j.recent.length) {
    left += `<section class="card enter" aria-labelledby="lf-h"><div class="card-h"><h2 id="lf-h">Latest frames</h2>${j.state === "running" ? `<span class="chip accent live"><span class="dot"></span>Live</span>` : ""}</div>
      <div class="frames sm ${portrait ? "portrait" : ""}" style="--ar:${ar}">${j.recent.map((r) => `<button class="thumb" data-zoom="${img(r.jpg)}" data-cap="Frame ${r.frame} · ${esc(who(r.worker, j))}" aria-label="View frame ${r.frame}"><img src="${img(r.jpg)}" alt="Frame ${r.frame}" loading="lazy"><span class="tag">${r.frame}</span><span class="tag r"><i class="swatch ${tone(r.worker)}"></i>${isMac(r.worker) ? "Mac" : "PC"}</span></button>`).join("")}</div></section>`;
  } else if (!complete) {
    const remote = Object.values(j.workers).some((w) => !w.local && w.usable);
    left += `<section class="card"><div class="empty"><div class="avatar">${SPIN}</div><b>Waiting for the first frame</b><span class="small">${remote ? "The render devices are receiving the scene file." : "Render devices start as soon as they come online. The Mac is working meanwhile."}</span></div></section>`;
  }

  // right column
  let right = `<section class="card enter" aria-labelledby="dv-h"><div class="card-h"><h2 id="dv-h">Machines</h2></div><div class="stack">${Object.entries(j.workers).filter(([, w]) => w.frames || w.usable || w.alive).map(([id, w]) => deviceCard(id, w, j)).join("") || `<p class="small muted">No machine is available.</p>`}</div></section>`;
  const ev = (j.events || []).slice().reverse();
  if (ev.length) right += `<section class="card enter" aria-labelledby="ac-h"><div class="card-h"><h2 id="ac-h">Activity</h2></div><div class="list">${ev.map((e) => `<div class="it" style="align-items:flex-start"><div class="avatar" style="width:32px;height:32px;border-radius:9px">${icon({ started: "play", ready: "film", error: "alertCircle", bench: "gauge" }[e.kind] || "info", "sm")}</div><div class="grow"><div class="t" style="white-space:normal">${esc(e.title)}</div><div class="s">${esc(e.msg)}</div><div class="s">${ago(e.ts, s.now)}</div></div></div>`).join("")}</div></section>`;
  if (complete) return h + (left ? `<div class="grid two"><div class="stack lg">${left}</div><div class="stack lg">${right}</div></div>` : "");
  return h + `<div class="grid two"><div class="stack lg">${left}</div><div class="stack lg">${right}</div></div>`;
}

/* ---------- Devices ---------- */
function peerStatus(p) {
  const w = p.worker;
  if (!p.connected) return ["bad", "Offline"];
  if (!w.alive) return ["warn", "Not responding"];
  if (w.version_match === false) return ["bad", "Version mismatch"];
  if (w.paused) return ["warn", "Paused"];
  if (w.stale) return ["pc", "Rendering · update " + ago(w.age)];
  if (w.busy) return ["pc", "Rendering"];
  return ["ok", "Ready"];
}
function viewDevices(s) {
  const g = (s.draft && s.draft.gpu) || s.mac_worker.gpu || {};
  let h = `<div class="page-head"><div class="t"><div class="eyebrow">${icon("monitor", "sm")} Devices</div><h1>Machines</h1><p class="sub">This Mac controls the render and can render too. Render PCs link once with a code and then work on their own.</p></div></div>`;
  for (const p of s.pending || []) {
    h += `<section class="request enter" aria-labelledby="rq-${esc(p.short)}"><div class="row"><div class="avatar accent">${icon("monitor")}</div><div style="flex:1;min-width:0"><h2 id="rq-${esc(p.short)}" style="font-size:16px">${esc(cleanName(p.name))} wants to connect</h2><p class="small text-2">${p.address ? "From " + esc(p.address) + " · " : ""}Only allow a device you sent the code to.</p></div></div>
      <div class="row"><button class="btn primary" data-act="allow" data-id="${esc(p.id)}" data-name="${esc(p.name)}">${icon("check")} Allow</button><button class="btn ghost" data-act="deny" data-id="${esc(p.id)}">Decline</button></div></section>`;
  }
  if (s.st.state !== "running") h += `<div class="note ${s.st.state === "missing" ? "err" : "info"}">${s.st.state === "missing" ? icon("alertCircle") : SPIN}<div>${esc(s.st.error || "Starting the connection engine…")}</div></div>`;

  h += `<div class="grid half">`;
  h += `<section class="card enter" aria-labelledby="tm-h"><div class="card-h"><div class="avatar mac">${icon("laptop")}</div><h2 id="tm-h">This Mac</h2>${s.mac_worker.current && s.mac_worker.current.frame != null ? `<span class="chip mac live"><span class="dot"></span>Frame ${s.mac_worker.current.frame}</span>` : `<span class="chip ok"><span class="dot"></span>Online</span>`}</div>
    <dl class="kv"><dt>Name</dt><dd>${esc(cleanName(s.name))}</dd><dt>Blender</dt><dd>${esc(s.blender.version || "Not found")}</dd><dt>GPU</dt><dd>${esc(g.backend ? g.backend + (g.gpus && g.gpus[0] ? " · " + g.gpus[0] : "") : "Detected on first render")}</dd>
      <dt>ffmpeg</dt><dd>${s.ffmpeg ? '<span class="chip ok">Installed</span>' : '<span class="chip bad">Missing</span>'}</dd></dl>
    <div class="divider"></div>
    <label class="switch"><input type="checkbox" id="macRenders" ${s.settings.mac_renders ? "checked" : ""}><span class="track"></span><span class="lbl">Render on this Mac too<small>Off: the Mac only coordinates and builds the video.</small></span></label>
    ${s.mac_worker.error ? `<div class="note err" style="margin-top:12px">${icon("alertCircle")}<div><pre>${esc(s.mac_worker.error)}</pre></div></div>` : ""}</section>`;

  for (const p of s.peers || []) {
    const w = p.worker, [tn, txt] = peerStatus(p);
    h += `<section class="card enter" aria-labelledby="pc-${esc(p.short)}"><div class="card-h"><div class="avatar pc">${icon("monitor")}</div><h2 id="pc-${esc(p.short)}">${esc(cleanName(p.name))}</h2><span class="chip ${tn}"><span class="dot"></span>${txt}</span></div>
      <dl class="kv"><dt>Blender</dt><dd>${esc(w.blender || "Unknown")}${w.version_match === true ? ` <span class="chip ok" style="margin-left:4px">${icon("check", "sm")} match</span>` : ""}</dd><dt>GPU</dt><dd>${esc(w.gpu && w.gpu.gpus && w.gpu.gpus.length ? w.gpu.gpus.join(", ") : w.gpu && w.gpu.backend || "Detected on first render")}</dd>
        <dt>RenderLink</dt><dd>${w.app ? esc(w.app) + (w.app !== s.version ? ' <span class="chip warn" style="margin-left:4px">updating</span>' : "") : "—"}</dd><dt>Connection</dt><dd>${p.connected ? esc((p.type || "").includes("relay") ? "Relayed" : "Direct") : "—"}</dd><dt>Last seen</dt><dd>${w.age != null ? ago(s.now - w.age, s.now) : "Never"}</dd></dl>
      ${w.version_match === false ? `<div class="note err" style="margin-top:12px">${icon("alertCircle")}<div>Blender ${esc(w.blender)} on this PC, ${esc(s.blender.version)} on the Mac. Install the same version on both; renders will not start until they match.</div></div>` : ""}
      ${p.connected && p.completion != null && p.completion < 100 ? `<div class="stack" style="margin-top:12px;gap:6px"><div class="row small"><span class="muted" style="flex:1">Sending scene files</span><span class="num">${p.completion.toFixed(0)}% · ${fmtBytes(p.need_bytes)} left</span></div><div class="bar thin"><i class="b" style="width:${p.completion}%"></i></div></div>` : ""}
      <div class="divider"></div><div class="row"><span class="spacer"></span><button class="btn ghost sm" style="color:var(--danger)" data-act="remove-peer" data-id="${esc(p.id)}" data-name="${esc(cleanName(p.name))}">${icon("trash")} Remove device</button></div></section>`;
  }
  h += `</div>`;

  h += `<section class="card enter" aria-labelledby="add-h"><div class="card-h"><div class="avatar accent">${icon("plus")}</div><h2 id="add-h">${(s.peers || []).length ? "Link another device" : "Link a render device"}</h2></div>
    <div class="how" style="margin-bottom:20px">
      <div class="s"><span class="n">1</span><div><b>Install</b><span>Copy the setup for their computer and send it. Windows: they download the file and double-click it. Mac: they paste the command into Terminal.</span>
        <span class="row wrap" style="margin-top:8px;gap:8px"><button class="btn sm" data-act="copy" data-text="https://github.com/Mukesh7841/RenderLink/releases/latest/download/RenderLink-Setup.bat">${icon("copy")} Windows link</button><button class="btn sm" data-act="copy" data-text="${esc(MAC_NODE_CMD)}">${icon("copy")} Mac command</button></span></div></div>
      <div class="s"><span class="n">2</span><div><b>Send the code</b><span>Copy the code below and send it on WhatsApp.</span></div></div>
      <div class="s"><span class="n">3</span><div><b>Allow</b><span>They paste it; a request appears here. Press Allow.</span></div></div></div>
    ${s.code ? `<label class="label" for="codeBox">Connect code</label><div class="code-box" style="margin-top:6px"><code id="codeBox">${esc(s.code)}</code><button class="btn" data-act="copy">${icon("copy")} Copy</button></div>
      <p class="help" style="margin-top:8px">${icon("lock", "sm")} Works across different networks. Files travel encrypted, straight between the two machines. No device can join without your Allow.</p>` : `<div class="note info">${SPIN}<div>Generating the code…</div></div>`}</section>`;
  return h;
}

/* ---------- Speed test ---------- */
function viewSpeed(s) {
  const b = s.bench;
  const packed = s.draft && s.draft.state === "packed";
  let h = `<div class="page-head"><div class="t"><div class="eyebrow">${icon("gauge", "sm")} Speed test</div><h1>How fast are your render devices?</h1>
      <p class="sub">Every linked device and the Mac render the same 10 frames of your current scene. To finish a 3.5-hour render in about an hour, the render devices together need to be about 3.5× the Mac, or 2.5× with the Mac helping.</p></div>
    ${headActions(`<button class="btn primary" data-act="bench" ${!packed || s.task.running ? "disabled" : ""}>${icon("zap")} Run speed test</button>`)}</div>`;
  if (!packed) h += `<div class="note info">${icon("info")}<div>Import a .blend on the <a href="#/render">Render</a> page first. The test uses its frames.</div></div>`;
  if (s.task.running && s.task.kind === "bench") h += `<section class="card">${taskBar(s.task, false)}</section>`;
  if (!b) return h + `<section class="card"><div class="empty"><div class="avatar">${icon("gauge")}</div><b>No speed test yet</b><span class="small">Results appear here while the test runs.</span></div></section>`;
  const rs = Object.entries(b.results || {}).sort(([a], [c]) => (a === "mac" ? -1 : c === "mac" ? 1 : 0));
  const max = Math.max(...rs.map(([, r]) => r.avg || 0), 0.001);
  h += `<section class="card enter" aria-labelledby="br-h"><div class="card-h"><h2 id="br-h">Seconds per frame</h2><span class="muted small">${esc(b.name)} · ${ago(b.created, s.now)}</span>${b.state === "running" ? `<span class="chip accent live"><span class="dot"></span>Running</span>` : ""}</div>
    <p class="card-sub">Shorter bar is faster.</p><div class="stack lg">${rs.map(([id, r]) => `<div class="bench-bar"><span class="row" style="min-width:0"><i class="swatch ${tone(id)}"></i><b class="wrap-any">${esc(isMac(id) ? "Mac" : cleanName(r.name))}</b></span>
      <div class="track" role="img" aria-label="${r.avg ? r.avg + " seconds per frame" : "running"}"><i style="width:${r.avg ? (r.avg / max) * 100 : 0}%;background:var(--${tone(id)})"></i></div><span class="num small" style="text-align:right">${r.avg ? r.avg + " s" + ((b.speeds || {})[id] ? ` · ${b.speeds[id].toFixed(1)}×` : "") : `${r.frames}/${r.of}`}</span></div>
      ${(r.errors || []).map((e) => `<div class="err-text">${esc(e)}</div>`).join("")}`).join("") || `<p class="small muted">Waiting for the first frames…</p>`}</div></section>`;
  if (b.verdict) {
    const good = b.ratio >= 3.5, near = !good && (b.ratio + 1 >= 3.5 || b.ratio >= 2.5);
    h += `<section class="verdict enter" style="border-color:${good ? "rgba(52,211,153,.35)" : near ? "rgba(251,191,36,.35)" : "rgba(248,113,113,.35)"}"><div class="x" style="color:var(--${good ? "success" : near ? "warning" : "danger"})">${b.ratio ? b.ratio.toFixed(1) + "×" : ""}</div><div><b>${good ? "Fast enough on its own" : near ? "Close, with the Mac helping" : "Not fast enough"}</b><p class="small text-2" style="margin-top:2px">${esc(b.verdict)}</p></div></section>`;
  }
  return h;
}

/* ---------- History ---------- */
function historyList(hs, s) {
  return `<div class="list">${hs.map((j) => `<div class="it"><div class="avatar">${icon(j.video ? "film" : "clock")}</div><div class="grow"><div class="t">${esc(j.name)}</div><div class="s">${ago(j.created, s.now)} · ${fmtInt(j.total)} frames</div></div>
    ${j.video ? `<button class="btn sm" data-act="open" data-path="${esc(j.video.mp4)}">${icon("play")} Play</button>` : chipState(j.state)}</div>`).join("")}</div>`;
}
function viewHistory(s) {
  const hs = s.history || [];
  let h = `<div class="page-head"><div class="t"><div class="eyebrow">${icon("history", "sm")} History</div><h1>Past renders</h1><p class="sub">Frames and videos stay on disk; RenderLink never deletes them.</p></div></div>`;
  if (!hs.length) return h + `<section class="card"><div class="empty"><div class="avatar">${icon("film")}</div><b>No renders yet</b><span class="small">Finished renders show up here.</span><button class="btn primary" data-act="go" data-to="render">${icon("zap")} Start a render</button></div></section>`;
  return h + `<section class="card flush enter"><table class="table"><thead><tr><th scope="col">Name</th><th scope="col">Started</th><th scope="col" class="r">Frames</th><th scope="col">Status</th><th scope="col" class="r"><span class="sr-only">Actions</span></th></tr></thead><tbody>
    ${hs.map((j) => `<tr><td class="name">${esc(j.name)}</td><td class="muted">${ago(j.created, s.now)}</td><td class="r num">${fmtInt(j.total)}</td><td>${chipState(j.state)}</td>
      <td class="r"><div class="row" style="justify-content:flex-end">${j.video ? `<button class="btn sm" data-act="open" data-path="${esc(j.video.mp4)}">${icon("play")} Play</button><button class="btn ghost icon-only sm" data-act="reveal" data-path="${esc(j.video.mp4)}" aria-label="Show ${esc(j.name)} in Finder">${icon("folder")}</button>` : ""}</div></td></tr>`).join("")}
  </tbody></table></section>`;
}

/* ---------- Settings (built once per visit so typing is never overwritten) ---------- */
function viewSettings(s) {
  const st = s.settings;
  return `<div class="page-head"><div class="t"><div class="eyebrow">${icon("settings", "sm")} Settings</div><h1>Settings</h1></div>
      ${headActions(`<button class="btn primary" data-act="save-settings">${icon("check")} Save changes</button>`)}</div>
    <section class="card enter" aria-labelledby="sg-h"><div class="card-h"><h2 id="sg-h">General</h2></div><div class="stack lg">
      <div class="field"><label for="sName">Machine name</label><input id="sName" class="input" value="${esc(st.name)}" autocomplete="off"><span class="help">Shown on the render PC.</span></div>
      <div class="field"><label for="sBl">Blender</label><div class="row"><input id="sBl" class="input mono" value="${esc(s.blender.path || "")}" spellcheck="false"><button class="btn" data-act="pick-blender">Browse…</button></div>
        <span class="help">Version ${esc(s.blender.version || "unknown")}. The render PC must run the same major.minor version.</span></div></div></section>
    <section class="card enter" aria-labelledby="sr-h"><div class="card-h"><h2 id="sr-h">Rendering</h2></div><div class="grid half">
      <div class="field"><label for="sChunk">Chunk size</label><input id="sChunk" class="input num" type="number" min="1" max="200" value="${st.chunk_size}" inputmode="numeric"><span class="help">Frames per chunk. Smaller chunks balance work better; 10 is a good default.</span></div>
      <div class="field"><label for="sCrf">Video quality (CRF)</label><input id="sCrf" class="input num" type="number" min="0" max="35" value="${st.crf}" inputmode="numeric"><span class="help">Lower is better quality and a bigger file. 16 is visually lossless.</span></div></div></section>
    <section class="card enter" aria-labelledby="so-h"><div class="card-h"><h2 id="so-h">Output</h2></div>
      <div class="field"><label for="sOut">Output folder</label><div class="row"><input id="sOut" class="input mono" value="${esc(st.output_dir)}" spellcheck="false">${hasApi() && window.pywebview.api.pick_folder ? `<button class="btn" data-act="pick-out">Browse…</button>` : ""}</div><span class="help">Each render gets its own folder with the MP4 and the PNG frames.</span></div></section>
    <section class="card enter" aria-labelledby="sa-h"><div class="card-h"><h2 id="sa-h">About &amp; updates</h2></div>
      <dl class="kv"><dt>Version</dt><dd>RenderLink ${esc(s.version)}</dd><dt>Data folder</dt><dd class="mono" style="font-weight:500">${esc(s.home)}</dd></dl>
      <div class="row wrap" style="margin-top:14px"><p class="small text-2" id="updLine" style="flex:1;min-width:240px" role="status">${updateLine(s.update)}</p>
        <button class="btn sm" data-act="check-update" ${s.update && s.update.disabled ? "disabled" : ""}>${icon("refresh")} Check now</button>
        <button class="btn primary sm ${s.update && s.update.staged ? "" : "hidden"}" id="installBtn" data-act="install-update">${icon("download")} Install now</button></div>
      <p class="help" style="margin-top:6px">New versions published on GitHub install automatically on this Mac and on every linked PC. Renders continue where they stopped.</p>
      <details id="logDetails" style="margin-top:12px"><summary>Activity log</summary><div class="log" id="logbox"></div></details></section>
    <section class="card enter" aria-labelledby="sm-h"><div class="card-h"><div class="avatar accent">${icon("zap")}</div><h2 id="sm-h">Use with Claude Code</h2></div>
      <p class="small text-2">Let Claude Code import a .blend, check the preview, start the render and hand you the MP4. Run this once in Terminal, then start a new Claude Code session:</p>
      <div class="code-box" style="margin-top:10px"><code class="wrap-any" style="font-size:12px">${esc(s.mcp_cmd || "")}</code><button class="btn" data-act="copy" data-text="${esc(s.mcp_cmd || "")}">${icon("copy")} Copy</button></div>
      <p class="help" style="margin-top:8px">${icon("lock", "sm")} Claude works only on this Mac and can never link or remove devices; that stays with you.</p></section>
    <section class="card enter" aria-labelledby="sq-h" style="border-color:rgba(248,113,113,.25)"><div class="card-h"><h2 id="sq-h">Quit</h2></div>
      <div class="row wrap"><p class="small text-2" style="flex:1;min-width:240px">Closing the window keeps RenderLink running in the background. Quit stops it completely.</p><button class="btn danger" data-act="quit">${icon("power")} Quit RenderLink</button></div></section>`;
}
async function saveSettings(btn) {
  const chunk = +$("#sChunk").value, crf = +$("#sCrf").value;
  if (!(chunk >= 1 && chunk <= 200)) { $("#sChunk").setAttribute("aria-invalid", "true"); $("#sChunk").focus(); return toast({ kind: "error", title: "Chunk size must be 1–200" }); }
  if (!(crf >= 0 && crf <= 35)) { $("#sCrf").setAttribute("aria-invalid", "true"); $("#sCrf").focus(); return toast({ kind: "error", title: "CRF must be 0–35" }); }
  $$("[aria-invalid]").forEach((n) => n.removeAttribute("aria-invalid"));
  const data = { name: $("#sName").value.trim(), chunk_size: chunk, crf, output_dir: $("#sOut").value.trim() };
  if ($("#sBl").value && $("#sBl").value !== S.blender.path) data.blender_path = $("#sBl").value.trim();
  const r = await act("settings", data, btn);
  if (r && r.ok) toast({ kind: "pair", title: "Settings saved" });
}

/* ---------- chrome ---------- */
function renderNav(s) {
  const pend = (s.pending || []).length;
  const running = s.job && s.job.state === "running";
  patch($("#nav"), ROUTES.map((r) => `<a href="#/${r.id}" ${route === r.id ? 'aria-current="page"' : ""}>${icon(r.icon)}<span>${r.label}</span>${r.id === "devices" && pend ? `<b class="count" aria-label="${pend} pending request">${pend}</b>` : ""}${r.id === "render" && running ? `<span class="sr-only">(rendering)</span><i class="swatch" style="margin-left:auto;background:var(--accent);border-radius:50%;width:8px;height:8px"></i>` : ""}</a>`).join("") +
    `<div class="nav-label">System</div><a href="#/settings" ${route === "settings" ? 'aria-current="page"' : ""}>${icon("settings")}<span>Settings</span></a>`);
  const mw = s.mac_worker.current;
  const peers = s.peers || [];
  patch($("#nodes"), `<div class="node-mini"><div class="avatar mac" style="width:32px;height:32px;border-radius:9px">${icon("laptop", "sm")}</div><div class="who"><b>This Mac</b><span>${mw && mw.frame != null ? "Frame " + mw.frame : s.settings.mac_renders ? "Ready" : "Coordinating"}</span></div><span class="swatch" style="background:var(--success);border-radius:50%;width:8px;height:8px" aria-hidden="true"></span></div>` +
    (peers.length ? peers.map((p) => { const [tn, txt] = peerStatus(p); return `<a class="node-mini" href="#/devices" style="text-decoration:none;color:inherit"><div class="avatar pc" style="width:32px;height:32px;border-radius:9px">${icon("monitor", "sm")}</div><div class="who"><b>${esc(cleanName(p.name))}</b><span>${p.worker.current && p.worker.current.frame != null && tn === "pc" ? "Frame " + p.worker.current.frame : txt}</span></div><span class="swatch" style="background:var(--${tn === "pc" ? "pc" : tn === "ok" ? "success" : tn === "warn" ? "warning" : "danger"});border-radius:50%;width:8px;height:8px" aria-hidden="true"></span></a>`; }).join("")
      : `<a class="node-mini" href="#/devices" style="text-decoration:none;color:inherit"><div class="avatar" style="width:32px;height:32px;border-radius:9px">${icon("plus", "sm")}</div><div class="who"><b>No render device</b><span>Link one</span></div></a>`));
}

window.render = (s) => {
  $("#who").textContent = cleanName(s.name) || "Controller";
  $("#offline").innerHTML = `${icon("wifiOff")}<span>The RenderLink engine is not responding. Reopen the app; renders resume where they stopped.</span>`;
  renderNav(s);
  const d = s.draft, j = s.job, t = s.task;
  let html;
  if (route === "render") {
    const showJob = j && j.id !== hideJob && (!d || d.published === j.id || j.state === "running" || j.state === "stopped");
    if (d && !d.published && !(j && j.state === "running" && d.created < j.created)) html = viewDraft(d, t, s);
    else if (showJob) html = viewJob(j, t, s);
    else html = viewEmpty(s);
    if (t.running && t.kind === "publish") html = `<section class="card">${taskBar(t, false)}</section>` + html;
  } else if (route === "devices") html = viewDevices(s);
  else if (route === "speed") html = viewSpeed(s);
  else if (route === "history") html = viewHistory(s);
  else if (route === "settings") {
    if (routeChanged) patch($("#page"), viewSettings(s));
    patch($("#logbox"), esc((s.logs || []).join("\n")));
    patch($("#updLine"), updateLine(s.update));
    const ib = $("#installBtn"); if (ib) ib.classList.toggle("hidden", !(s.update && s.update.staged));
    routeChanged = false;
    return;
  }
  routeChanged = false;
  const vid = $("#page video");
  if (vid && !vid.paused) return;          // never interrupt playback
  patch($("#page"), html);
  const dz = $("#dropzone");
  if (dz && !dz._wired) {
    dz._wired = true;
    ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, () => dz.classList.remove("over")));
    dz.addEventListener("drop", (e) => { e.preventDefault(); if (!hasApi()) toast({ kind: "error", title: "Use Choose files", msg: "Dropped files only work in the app window." }); });
  }
};
