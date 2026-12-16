/* RenderLink render node (friend's PC): paste the code once, then it works on its own. Pause any time. */
$("#mark").innerHTML = icon("logo");
const cleanName = (n) => String(n || "").replace(/\s*\(host\)$/i, "");

window.onAct = async (a, d, btn) => {
  switch (a) {
    case "connect": {
      const inp = $("#code");
      const v = inp.value.replace(/\s+/g, "");
      const err = $("#codeErr");
      if (!v) { inp.setAttribute("aria-invalid", "true"); err.textContent = "Paste the code you received. It starts with RL-."; inp.focus(); return; }
      const r = await act("connect", { code: v }, btn);
      if (r && !r.ok) { inp.setAttribute("aria-invalid", "true"); err.textContent = r.error || ""; inp.focus(); }
      else { inp.removeAttribute("aria-invalid"); err.textContent = ""; }
      return;
    }
    case "paste": {
      try { const t = await navigator.clipboard.readText(); if (t) { $("#code").value = t.trim(); $("#code").focus(); } }
      catch (_) { $("#code").focus(); toast({ title: "Press Ctrl+V to paste", msg: "Clipboard access was blocked." }); }
      return;
    }
    case "pause": return act("pause", {}, btn);
    case "resume": return act("resume", {}, btn);
    case "open": return act("open", { path: d.path });
    case "blender": {
      const p = hasApi() ? await window.pywebview.api.pick_blender() : prompt("Full path to blender.exe:");
      if (p) act("settings", { blender_path: p });
      return;
    }
    case "quit":
      if (await confirmBox("Quit RenderLink?", "Rendering stops after the current frame and continues the next time the app opens.", "Quit", true)) { await api("quit"); window.close(); }
      return;
  }
};
document.addEventListener("change", async (e) => {
  if (e.target.id === "auto") {
    const on = e.target.checked;
    const os_ = S && S.is_mac ? "you log in to this Mac" : "Windows starts";
    if (on && !(await confirmBox(S && S.is_mac ? "Start at login?" : "Start with Windows?", `RenderLink will open in the background when ${os_} and render whenever work arrives. You can turn this off here at any time.`, "Turn on"))) { e.target.checked = false; return; }
    act("autostart", { on });
  }
});
document.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.id === "code") { e.preventDefault(); if (e.isComposing) return; window.onAct("connect", {}, $('[data-act="connect"]')); } });

const dev = (s) => (s && s.is_mac ? "Mac" : "PC");

function setupView(s) {
  return `<section class="card enter" aria-labelledby="s-h" style="padding:40px">
    <div class="stack lg" style="max-width:560px">
      <div class="avatar lg accent">${icon("link", "lg")}</div>
      <div><h1 id="s-h">Link this ${dev(s)}</h1><p class="text-2" style="margin-top:8px">Paste the connect code you were sent. You only do this once; after that this ${dev(s)} renders on its own.</p></div>
      <div class="field"><label for="code">Connect code</label>
        <div class="row"><input id="code" class="input lg mono" placeholder="RL-XXXXXXX-XXXXXXX-…" autocomplete="off" spellcheck="false" aria-describedby="codeErr codeHelp">
        <button class="btn lg" data-act="paste" aria-label="Paste from clipboard">${icon("copy")}</button></div>
        <span id="codeErr" class="err-text" aria-live="polite"></span>
        <span id="codeHelp" class="help">After you link, the Mac owner has to press Allow. Different networks are fine.</span></div>
      <button class="btn primary lg" data-act="connect">${icon("link")} Link ${dev(s)}</button>
    </div></section>`;
}

function mainView(s) {
  const c = s.peer.connected;
  const cur = s.current;
  const rendering = cur && cur.frame != null && !cur.waiting;
  const g = s.gpu || {};
  let title, sub, orb, ic, glow;
  if (!c) { title = "Waiting for the Mac"; sub = "The Mac is off or hasn't allowed this " + dev(s) + " yet. RenderLink keeps trying on its own."; orb = "warn"; ic = "wifi"; glow = "var(--warning)"; }
  else if (s.paused) { title = "Paused"; sub = "Use your " + dev(s) + " as normal. Press Resume and rendering continues from the same frame."; orb = "warn"; ic = "pause"; glow = "var(--warning)"; }
  else if (rendering) { title = `Rendering frame ${cur.frame}`; sub = `${cur.name || "Render job"} · frames ${cur.frames[0]}–${cur.frames[1]}`; orb = "work"; ic = "zap"; glow = "var(--pc)"; }
  else if (cur && cur.waiting) { title = "Receiving scene"; sub = cur.waiting; orb = "info"; ic = "upload"; glow = "var(--info)"; }
  else { title = "Ready"; sub = "Waiting for the next render. Nothing to do here."; orb = "ok"; ic = "check"; glow = "var(--success)"; }
  let h = `<section class="card status-hero enter" aria-labelledby="m-h"><div class="glow" style="background:${glow}"></div>
    <div class="body"><div class="orb ${orb}">${icon(ic)}</div>
      <div style="flex:1;min-width:240px" role="status" aria-live="polite"><h1 id="m-h">${esc(title)}</h1><p class="text-2" style="margin-top:6px">${esc(sub)}</p></div>
      ${s.paused ? `<button class="btn primary lg" data-act="resume">${icon("play")} Resume</button>` : `<button class="btn lg" data-act="pause">${icon("pause")} Pause</button>`}
    </div></section>`;
  if (s.error) h += `<div class="note err">${icon("alertCircle")}<div class="wrap-any"><pre>${esc(s.error)}</pre></div></div>`;
  if (!s.blender.version) h += `<div class="note err">${icon("alertCircle")}<div><b>Blender not found.</b> Install the same Blender version as the Mac, then choose ${s.is_mac ? "Blender.app" : "blender.exe"} under This ${dev(s)}.</div></div>`;
  if (s.st.state !== "running") h += `<div class="note ${s.st.state === "missing" ? "err" : "info"}">${s.st.state === "missing" ? icon("alertCircle") : SPIN}<div>${esc(s.st.error || "Starting the connection engine…")}</div></div>`;

  if (s.job) {
    const j = s.job;
    const pct = Math.round((j.done / Math.max(j.total, 1)) * 100);
    h += `<section class="card enter" aria-labelledby="j-h"><div class="card-h"><h2 id="j-h">${esc(j.name)}</h2>${j.kind === "bench" ? `<span class="chip info">Speed test</span>` : ""}<span class="muted small num">${j.done} frames from this ${dev(s)}</span></div>
      <div class="bar thin" role="img" aria-label="This ${dev(s)} rendered ${j.done} of ${j.total} frames"><i class="b" style="width:${pct}%;background:var(--pc)"></i></div>
      ${j.recent.length ? `<div class="frames sm" style="margin-top:16px">${j.recent.slice().reverse().map((r) => `<button class="thumb" data-zoom="${img(r.jpg)}" data-cap="Frame ${r.frame} · ${r.secs}s" aria-label="View frame ${r.frame}"><img src="${img(r.jpg)}" alt="Frame ${r.frame}" loading="lazy"><span class="tag">${r.frame}</span><span class="tag r">${r.secs}s</span></button>`).join("")}</div>` : ""}
    </section>`;
  }

  h += `<div class="grid half">
    <section class="card enter" aria-labelledby="pc-h"><div class="card-h"><div class="avatar pc">${icon("monitor")}</div><h2 id="pc-h">This ${dev(s)}</h2></div>
      <dl class="kv"><dt>Blender</dt><dd>${esc(s.blender.version || "Not found")}</dd><dt>GPU</dt><dd>${esc(g.backend ? g.backend + (g.gpus && g.gpus.length ? " · " + g.gpus.join(", ") : "") : "Detected on first render")}</dd><dt>Frames rendered</dt><dd>${fmtInt(s.rendered)}</dd><dt>Linked to</dt><dd>${c ? "Mac" : "—"}</dd><dt>RenderLink</dt><dd>${esc(s.version)}</dd></dl>
      <p class="help" style="margin-top:8px" role="status">${updateLine(s.update)}</p>
      <div class="divider"></div>
      <label class="switch"><input type="checkbox" id="auto" ${s.autostart ? "checked" : ""}><span class="track"></span><span class="lbl">${s.is_mac ? "Start at login" : "Start with Windows"}<small>Runs quietly in the background.</small></span></label>
      <div class="row wrap" style="margin-top:12px"><button class="btn sm" data-act="blender">${icon("folder")} Choose Blender…</button>
        <details id="recode" style="flex-basis:100%"><summary class="small">Link to a different Mac</summary><div class="row" style="margin-top:8px"><input id="code" class="input mono" placeholder="New RL- code" aria-label="New connect code" aria-describedby="codeErr"><button class="btn" data-act="connect">Link</button></div><span id="codeErr" class="err-text"></span></details></div>
      <div class="divider"></div><div class="row"><span class="spacer"></span><button class="btn ghost sm" style="color:var(--danger)" data-act="quit">${icon("power")} Quit RenderLink</button></div></section>
    <section class="card enter" aria-labelledby="pr-h"><div class="card-h"><div class="avatar" style="color:var(--success);background:var(--success-soft);border-color:rgba(52,211,153,.3)">${icon("shield")}</div><h2 id="pr-h">Your ${dev(s)} stays private</h2></div>
      <ul class="checks">
        <li>${icon("check")}<span>Uses one folder only: <code class="wrap-any">${esc(s.home)}</code></span></li>
        <li>${icon("check")}<span>Never reads your other files.</span></li>
        <li>${icon("check")}<span>Scripts inside .blend files never run.</span></li>
        <li>${icon("check")}<span>Only the Mac you linked can send work. Files travel encrypted.</span></li>
        <li>${icon("check")}<span>Pause any time for games or work; rendering resumes later.</span></li>
      </ul></section></div>`;
  return h;
}

window.render = (s) => {
  $("#who").textContent = cleanName(s.name) || "Render node";
  $("#offline").innerHTML = `${icon("wifiOff")}<span>The RenderLink engine is not responding. Reopen the app.</span>`;
  const c = s.peer && s.peer.connected;
  patch($("#pill"), !s.peer.code ? `<span class="chip"><span class="dot"></span>Not linked</span>` : c ? `<span class="chip ok"><span class="dot"></span>Connected</span>` : `<span class="chip warn live"><span class="dot"></span>Connecting</span>`);
  patch($("#view"), !s.peer.code ? setupView(s) : mainView(s));
};
