"""RenderLink MCP server: lets Claude Code drive the RenderLink app on this Mac.

Speaks MCP (JSON-RPC 2.0, one message per line) on stdin/stdout and calls the running engine's local
API, so everything Claude does shows live in the app window. Started with:  python launch.py mcp
Device pairing (allow / remove) is deliberately not exposed: only a person can let a machine in.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

from . import __version__, config, jobs
from .app import ping, spawn_background, ui_port

DEFAULT_PROTOCOL = "2025-06-18"
OUT = sys.stdout


def log(*a):
    print("[renderlink-mcp]", *a, file=sys.stderr, flush=True)


# ---------- engine access ----------

class ToolError(Exception):
    pass


def base():
    return "http://127.0.0.1:%d" % ui_port("mac")


def ensure_engine():
    if ping("mac"):
        return
    if config.load().get("role") == "worker":
        raise ToolError("This computer is a RenderLink render node. Use these tools on the main Mac.")
    if not spawn_background("mac"):
        raise ToolError("Could not start RenderLink. Open the RenderLink app once, then try again.")


def state():
    ensure_engine()
    with urllib.request.urlopen(base() + "/api/state", timeout=15) as r:
        return json.loads(r.read())


def action(name, **data):
    """Returns ("ok", result) | ("confirm", question). Raises ToolError on failure."""
    ensure_engine()
    req = urllib.request.Request(base() + "/api/" + name, data=json.dumps(data).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.loads(r.read())
    if res.get("ok"):
        return "ok", res.get("result")
    if res.get("confirm"):
        return "confirm", res["confirm"]
    raise ToolError(res.get("error") or "RenderLink refused the action.")


# ---------- text summaries ----------

def fmt_dur(s):
    if s is None:
        return "unknown"
    s = int(s)
    h, m = s // 3600, (s % 3600) // 60
    return "%dh %02dm" % (h, m) if h else "%dm %02ds" % (m, s % 60)


def preview_info(d):
    want = list(d.get("default_tests") or []) + list(d.get("extra_tests") or [])
    tests = d.get("tests") or {}
    lines, done = [], 0
    for k in dict.fromkeys(want):
        t = tests.get(k)
        part, f = jobs.parse_key(k)
        label = ("%d:%d" % (part + 1, f)) if len(d.get("parts") or []) > 1 else str(f)
        if not t:
            lines.append("  frame %s: not rendered yet" % label)
        elif t.get("error"):
            done += 1
            lines.append("  frame %s: FAILED - %s" % (label, t["error"]))
        else:
            done += 1
            lines.append("  frame %s: %.1f s  %s" % (label, t.get("secs", 0), t.get("jpg", "")))
    return done, len(want), lines


def summary(s):
    if s.get("role") != "mac":
        return "This computer is a RenderLink render node; it renders work from the main Mac."
    out = ["RenderLink %s on %s. Blender %s." % (s.get("version"), s.get("name"), (s.get("blender") or {}).get("version") or "not found")]
    st = s.get("settings") or {}
    out.append("Devices:")
    out.append("  This Mac: %s" % ("renders too" if st.get("mac_renders", True) else "does not render (Settings)"))
    for p in s.get("peers") or []:
        w = p.get("worker") or {}
        on = p.get("connected") and w.get("alive")
        bits = ["online" if on else ("offline" if not p.get("connected") else "connected but app not responding")]
        if on and w.get("stale"):
            bits.append("still rendering, last update %ss ago (file sync catching up)" % w.get("age"))
        if w.get("paused"):
            bits.append("paused")
        if w.get("blender"):
            bits.append("Blender " + w["blender"] + ("" if w.get("version_match") is not False else " (VERSION MISMATCH)"))
        cur = w.get("current") or {}
        if on and cur.get("frame") is not None:
            bits.append("rendering frame %s" % cur["frame"])
        out.append("  %s: %s" % (p.get("name"), ", ".join(bits)))
    if not s.get("peers"):
        out.append("  (no render devices linked)")
    if s.get("pending"):
        out.append("Device requests waiting: %d. Only the user can allow them, in the app's Devices page." % len(s["pending"]))
    t = s.get("task") or {}
    if t.get("running"):
        out.append("Working: %s - %s (%d%%)" % (t.get("kind"), t.get("msg"), int((t.get("frac") or 0) * 100)))
    elif t.get("error"):
        out.append("Last step failed: %s" % t["error"])
    d = s.get("draft")
    if d:
        total = sum(p["frame_end"] - p["frame_start"] + 1 for p in d.get("parts") or [])
        out.append("Imported file: %s (%s, %d frames, Blender %s)" % (d.get("name"), d.get("state"), total, d.get("blender_version")))
        for e in d.get("errors") or []:
            out.append("  error: %s" % e)
        for w in (d.get("warnings") or [])[:8]:
            out.append("  warning: %s" % w)
        if d.get("state") == "packed":
            done, n, lines = preview_info(d)
            out.append("Preview frames %d/%d (open the .jpg paths to look at them):" % (done, n))
            out += lines
            if d.get("published"):
                out.append("This file's render has been started.")
    j = s.get("job")
    if j:
        out.append("Render: %s - %s, %d/%d frames rendered, %d arrived, time left %s" % (
            j.get("name"), j.get("state"), j.get("rendered", 0), j.get("total", 0), j.get("arrived", 0), fmt_dur(j.get("eta"))))
        for wid, w in (j.get("workers") or {}).items():
            line = "  %s: %s frames rendered" % (w.get("name") or wid, w.get("frames", 0))
            if not w.get("local") and w.get("received") is not None and w.get("received") < w.get("frames", 0):
                line += ", %d of them already on this Mac" % w["received"]
            if j.get("state") == "running":
                if not w.get("alive"):
                    line += " - %s" % ("offline" if w.get("connected") is False else "not responding")
                elif w.get("stale"):
                    line += " - still rendering, last update %ss ago" % w.get("age")
                elif (w.get("current") or {}).get("frame") is not None:
                    line += " - on frame %s" % w["current"]["frame"]
            out.append(line)
        if j.get("video"):
            out.append("Video ready: %s" % j["video"]["mp4"])
        if j.get("error"):
            out.append("Render error: %s" % j["error"])
        for e in (j.get("errors") or [])[-3:]:
            out.append("  device error: %s" % (e.get("msg") if isinstance(e, dict) else e))
    b = s.get("bench")
    if b:
        res = ", ".join("%s %ss/frame" % ("Mac" if k == "mac" else r.get("name", k), r.get("avg") or "?")
                        for k, r in (b.get("results") or {}).items())
        out.append("Speed test (%s): %s%s" % (b.get("state"), res, (". " + b["verdict"]) if b.get("verdict") else ""))
    return "\n".join(out)


# ---------- tools ----------

def _num(desc):
    return {"type": "string", "description": desc}


TOOLS = [
    {"name": "status", "description": "Show RenderLink's state on this Mac: linked render devices (online, Blender version, what they render), "
     "the imported .blend and its preview frames, the running render with progress and time left, the finished MP4 path, and the last speed test.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "import_blend", "description": "Import a .blend file to render (replaces the previously imported one). RenderLink packs it, "
     "checks camera, frame range, textures and caches, then renders a first, middle and last preview frame on this Mac. "
     "Call wait(until='preview') next and look at the preview .jpg files before starting the render.",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string", "description": "Absolute path of the .blend file"},
         "more_paths": {"type": "array", "items": {"type": "string"}, "description": "Optional extra .blend files rendered after the first, into one video"}},
         "required": ["path"]}},
    {"name": "preview", "description": "Render one more preview frame of the imported file at full quality, or redo all preview frames.",
     "inputSchema": {"type": "object", "properties": {
         "frame": _num("Frame number, or 'scene:frame' like '2:150' when several files were imported"),
         "redo": {"type": "boolean", "description": "Render all preview frames again"}}}},
    {"name": "start_render", "description": "Start rendering the imported file on this Mac and every linked online device. "
     "Samples, resolution and look are never changed. If no device is online RenderLink asks first; pass force=true to render on this Mac alone.",
     "inputSchema": {"type": "object", "properties": {
         "audio": {"type": "string", "description": "Optional absolute path of an audio file to put under the video"},
         "force": {"type": "boolean", "description": "Start even if no render device is online"}}}},
    {"name": "stop_render", "description": "Pause the current render after the frames in progress. resume_render continues it.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "resume_render", "description": "Continue a paused render.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "speed_test", "description": "Render the same 10 frames of the imported file on this Mac and every linked device and compare speeds. "
     "Call wait(until='speed_test') for the result.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "wait", "description": "Wait until something finishes, then return the status. until: 'preview' (preview frames done), "
     "'video' (render finished and MP4 made), 'speed_test', or 'task' (current import/preview step done). Returns early on errors.",
     "inputSchema": {"type": "object", "properties": {
         "until": {"type": "string", "enum": ["preview", "video", "speed_test", "task"]},
         "seconds": {"type": "integer", "description": "Longest wait, 1-600 (default 120). Call again if not finished."}},
         "required": ["until"]}},
    {"name": "redo_frames", "description": "Render frames of the current render again on this Mac (e.g. ones that look wrong); the video is remade.",
     "inputSchema": {"type": "object", "properties": {
         "frames": {"type": "array", "items": {"type": "string"}, "description": "Frame numbers, or 'scene:frame' for multi-file renders"}},
         "required": ["frames"]}},
    {"name": "open_app", "description": "Open the RenderLink window on this Mac so the user can watch.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def _current_job(s, need=("running", "stopped")):
    j = s.get("job")
    if not j or j.get("state") not in need:
        raise ToolError("No render is %s." % ("running" if "running" in need and len(need) == 1 else "in progress"))
    return j


def _frame_keys(j, frames):
    parts = j.get("parts") or []
    keys = []
    for fr in frames:
        fr = str(fr).strip()
        pi = None
        if ":" in fr:
            a, fr = fr.split(":", 1)
            pi = int(a) - 1
        f = int(fr)
        cands = [pi] if pi is not None else range(len(parts))
        for i in cands:
            if 0 <= i < len(parts) and parts[i]["start"] <= f <= parts[i]["end"]:
                keys.append(jobs.key(i, f))
                break
        else:
            raise ToolError("Frame %s is outside the render's frame range." % fr)
    return keys


def _wait(until, seconds):
    seconds = max(1, min(int(seconds or 120), 600))
    t0 = time.time()
    while True:
        s = state()
        t, d, j, b = s.get("task") or {}, s.get("draft"), s.get("job"), s.get("bench")
        busy = t.get("running")
        done, msg = False, None
        if t.get("error") and not busy:
            done, msg = True, "Stopped: %s" % t["error"]
        elif until == "task":
            done = not busy
        elif until == "preview":
            if d and d.get("state") == "error":
                done, msg = True, "The file did not pass its checks."
            elif d and d.get("state") == "packed" and not busy:
                n_done, n, _ = preview_info(d)
                done = n_done >= n
                msg = "Preview ready." if done else None
        elif until == "video":
            if busy and t.get("kind") == "publish":
                pass                              # new render still being sent out; the old job is not the answer
            elif d and d.get("published") and j and j.get("id") != d["published"]:
                pass                              # the just-started render is not visible yet
            elif j and j.get("video") and j.get("state") == "done":
                done, msg = True, "Video ready: %s" % j["video"]["mp4"]
            elif j and j.get("error"):
                done, msg = True, "Render failed: %s" % j["error"]
            elif (not j or j.get("state") not in ("running", "stopped", "done")) and not busy and time.time() - t0 > 10:
                done, msg = True, "No render is running."
        elif until == "speed_test":
            if b and b.get("verdict"):
                done, msg = True, "Speed test finished."
            elif not b and not busy:
                done, msg = True, "No speed test is running."
        if done or time.time() - t0 >= seconds:
            head = msg if done else "Still working after %ds; call wait again." % seconds
            return (head + "\n\n" + summary(s)).strip()
        time.sleep(2)


def call_tool(name, args):
    args = args or {}
    if name == "status":
        return summary(state())
    if name == "import_blend":
        paths = [args.get("path")] + list(args.get("more_paths") or [])
        clean = []
        for p in paths:
            if not p:
                raise ToolError("Give the .blend file's path.")
            p = os.path.abspath(os.path.expanduser(str(p)))
            if not os.path.isfile(p):
                raise ToolError("File not found: %s" % p)
            if not p.lower().endswith(".blend"):
                raise ToolError("Not a .blend file: %s" % p)
            clean.append(p)
        action("pack", files=clean)
        return "Importing %s. Checks and preview frames run now; call wait(until='preview')." % ", ".join(map(os.path.basename, clean))
    if name == "preview":
        action("test", add=args.get("frame"), redo=bool(args.get("redo")))
        return "Preview rendering; call wait(until='preview')."
    if name == "start_render":
        kind, res = action("render", audio=args.get("audio"), force=bool(args.get("force")))
        if kind == "confirm":
            return "RenderLink asks: %s\nAsk the user, then call start_render again with force=true to start anyway." % res
        return "Render starting. Call wait(until='video') to follow it to the MP4."
    if name == "stop_render":
        j = _current_job(state(), ("running",))
        action("stop", job=j["id"])
        return "Render paused after the frames in progress. resume_render continues it."
    if name == "resume_render":
        j = _current_job(state(), ("stopped",))
        action("resume", job=j["id"])
        return "Render continues."
    if name == "speed_test":
        action("bench")
        return "Speed test started; call wait(until='speed_test')."
    if name == "wait":
        return _wait(args.get("until") or "task", args.get("seconds"))
    if name == "redo_frames":
        frames = args.get("frames") or []
        if not frames:
            raise ToolError("Give at least one frame.")
        j = _current_job(state(), ("running", "stopped", "done"))
        action("redo", job=j["id"], keys=_frame_keys(j, frames))
        return "Re-rendering %d frame(s) on this Mac; the video is remade afterwards. Call wait(until='video')." % len(frames)
    if name == "open_app":
        ensure_engine()
        launcher = os.path.join(os.path.dirname(config.APP_DIR), "launch.py")
        subprocess.Popen([sys.executable, launcher, "mac"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return "RenderLink window opened."
    raise ToolError("Unknown tool: %s" % name)


# ---------- JSON-RPC loop ----------

def send(msg):
    OUT.write(json.dumps(msg) + "\n")
    OUT.flush()


def handle(msg):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method is None or mid is None:          # notifications and stray responses need no answer
        return None
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or DEFAULT_PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "renderlink", "version": __version__},
                "instructions": "RenderLink renders Blender files on this Mac plus the user's linked render devices and makes an MP4. "
                                "Typical flow: import_blend -> wait(until='preview') -> look at the preview .jpg files -> "
                                "start_render -> wait(until='video'). Device pairing is done only by the user in the app."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        try:
            text, err = call_tool(params.get("name"), params.get("arguments")), False
        except ToolError as e:
            text, err = str(e), True
        except Exception as e:                   # the server must survive anything a tool does
            log("tool %s failed: %r" % (params.get("name"), e))
            text, err = "RenderLink error: %s" % e, True
        return {"content": [{"type": "text", "text": text}], "isError": err}
    raise LookupError(method)


def main():
    global OUT
    OUT = sys.stdout
    sys.stdout = sys.stderr                      # anything else printed must not corrupt the protocol
    log("started (RenderLink %s)" % __version__)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            log("ignored a line that is not JSON")
            continue
        if not isinstance(msg, dict):
            continue
        try:
            res = handle(msg)
            if res is not None:
                send({"jsonrpc": "2.0", "id": msg["id"], "result": res})
        except LookupError as e:
            send({"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": "Method not found: %s" % e}})
        except Exception as e:
            send({"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": str(e)}})


if __name__ == "__main__":
    main()
