"""RenderLink backend: local HTTP API + engine threads. The window is just a view on top of it.

python -m renderlink mac        -> the Mac (controller, also renders)
python -m renderlink worker     -> the friend's PC (renders, sends frames back)
  --background   run only the engine (no window); started automatically
  --browser      open the UI in the browser instead of an app window
"""
import argparse
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import updater
from . import __version__, blender, config, jobs, notify, video
from .coordinator import Coordinator, Liveness
from .syncthing import Syncthing, short
from .worker import Worker

UI_PORT = {"mac": 47821, "worker": 47822}


def ui_port(role):
    return int(os.environ.get("RL_UI_PORT") or UI_PORT[role])


class Backend:
    def __init__(self, role):
        self.role = role
        self.cfg = config.init(role)
        self.logs = []
        self.events = []
        self.task = {"running": False}
        self._task_abort = threading.Event()
        self.st = Syncthing(role, log=self.log)
        if role == "mac":
            self.worker = Worker("mac", self.cfg["name"], config.SYNC_JOBS, os.path.join(config.LOCAL_OUT, "prev"),
                                 os.path.join(config.LOCAL_OUT, "frames"), config.load, local=True, log=self.log)
            self.coord = Coordinator(config.load, self.peers_basic, log=self.log, on_event=self.push_event)
        else:
            self.worker = Worker(self.cfg["worker_id"], self.cfg["name"], config.SYNC_JOBS, config.SYNC_PREV,
                                 config.SYNC_FRAMES, config.load, local=False, log=self.log)
            self.worker.paused = bool(self.cfg.get("paused"))
            self.coord = None
        self.known_pending = set()

    # ---------- infra ----------
    def log(self, msg):
        line = "%s %s" % (time.strftime("%H:%M:%S"), msg)
        self.logs.append(line)
        del self.logs[:-300]
        try:
            with open(os.path.join(config.LOGS, "app.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def push_event(self, e):
        self.events.append(e)
        del self.events[:-40]

    def toast(self, kind, title, msg, system=False):
        e = {"id": "%s-%d" % (kind, int(time.time() * 1000)), "kind": kind, "title": title, "msg": msg, "ts": time.time()}
        self.push_event(e)
        if system:
            notify.send(title, msg)

    def start(self):
        self.st.start()
        self.worker.start()
        if self.coord:
            self.coord.start()
        threading.Thread(target=self._watch_pending, daemon=True).start()
        self.updater = updater.Updater(self)
        self.updater.start()
        self.log("RenderLink %s (%s) started. Folder: %s" % (__version__, self.role, config.HOME))

    def _watch_pending(self):
        while True:
            time.sleep(2)
            try:
                if self.role == "mac":
                    for p in self.st.pending():
                        if p["id"] not in self.known_pending:
                            self.known_pending.add(p["id"])
                            self.toast("pair", "New device wants to connect", "%s is asking to join. Open Devices to allow it." % p["name"], True)
                else:
                    pc = config.load().get("peer_code")
                    if pc and self.st.connected(pc) and "connected" not in self.known_pending:
                        self.known_pending.add("connected")
                        self.toast("pair", "Connected", "Linked to the Mac. Renders will start automatically.", True)
            except Exception:
                pass

    def peers_basic(self):
        return [{"short": p["short"], "name": p["name"], "connected": self.st.connected(p["id"])}
                for p in config.load().get("peers", [])]

    # ---------- long tasks ----------
    def run_task(self, kind, fn, *a):
        if self.task.get("running"):
            raise RuntimeError("Another task is already running: %s" % self.task.get("kind"))
        self._task_abort.clear()
        self.task = {"running": True, "kind": kind, "msg": "Starting...", "frac": 0, "error": None, "started": time.time()}

        def progress(msg, frac=None):
            self.task["msg"] = msg
            if frac is not None:
                self.task["frac"] = frac

        def body():
            try:
                fn(progress, *a)
                self.task.update(running=False, frac=1)
            except Exception as e:
                self.log("%s fail: %s\n%s" % (kind, e, traceback.format_exc()))
                self.task.update(running=False, error=str(e))

        threading.Thread(target=body, daemon=True).start()

    # ---------- Mac actions ----------
    def a_pack(self, files):
        files = [f for f in files if f]
        if not files:
            raise ValueError("No .blend file selected.")

        def t(progress):
            dr = jobs.create_draft(files, config.load(), progress)
            d = dr.load()
            if d["state"] == "packed":
                self._test(progress, dr, d["default_tests"])
            else:
                self.toast("error", "File needs attention", "Fix the issues listed in Checks, then import again.")
        self.run_task("pack", t)

    def _test(self, progress, dr, keys):
        d = dr.load()
        keys = [k for k in keys if k not in d.get("tests", {}) or "error" in d["tests"][k]]
        if not keys:
            return
        ok = jobs.test_render(dr, keys, config.load(), progress, self._task_abort.is_set)
        if ok:
            self.toast("test", "Preview ready", "Review the frames. If they look right, start the render.")

    def a_test(self, add=None, redo=False):
        dr = jobs.Draft.latest()
        if not dr:
            raise ValueError("Import a .blend file first.")
        d = dr.load()
        if d.get("state") != "packed":
            raise ValueError("Wait for the check to finish first.")
        keys = []
        if add not in (None, ""):
            keys.append(self.parse_frame(d, str(add)))
        if redo:
            for k in list(d.get("tests", {})):
                d["tests"].pop(k)
            dr.save(d)
            keys += d["default_tests"] + d.get("extra_tests", [])
        if add not in (None, ""):
            d.setdefault("extra_tests", [])
            if keys[0] not in d["extra_tests"]:
                d["extra_tests"].append(keys[0])
            dr.save(d)
        self.run_task("test", lambda p: self._test(p, dr, list(dict.fromkeys(keys))))

    def parse_frame(self, d, s):
        s = s.strip()
        if s.startswith("p") and "_" in s:
            return s
        part = None
        if ":" in s:
            a, s = s.split(":", 1)
            part = int(a) - 1
        f = int(s)
        cands = [part] if part is not None else range(len(d["parts"]))
        for i in cands:
            p = d["parts"][i]
            if p["frame_start"] <= f <= p["frame_end"]:
                return jobs.key(i, f)
        raise ValueError("Frame %d is outside the frame range." % f)

    def a_cancel_task(self):
        self._task_abort.set()

    def a_render(self, audio=None, force=False):
        dr = jobs.Draft.latest()
        if not dr:
            raise ValueError("Import a .blend file first.")
        d = dr.load()
        if d.get("state") != "packed":
            raise ValueError("The file has not passed its checks yet.")
        if os.path.isdir(jobs.job_dir(d["id"])) and os.path.exists(os.path.join(jobs.job_dir(d["id"]), "job.json")):
            raise ValueError("This render has already been started.")
        peers = self.peer_status()
        bad = [p for p in peers if p["worker"].get("blender") and not p["worker"].get("version_match")]
        if bad:
            raise ValueError("Blender versions differ: Mac %s, %s has %s. Install the same version on both before rendering."
                             % (d["blender_version"], bad[0]["name"], bad[0]["worker"]["blender"]))
        online = [p for p in peers if p["connected"] and p["worker"].get("alive")]
        if not online and not force:
            raise LookupError("The render PC is offline. Start anyway? The Mac renders alone and the PC joins when it comes online.")

        def t(progress):
            job = jobs.publish(dr, "render", audio=audio, progress=progress)
            d2 = dr.load()
            d2["published"] = job["id"]
            dr.save(d2)
            self.toast("info", "Render started", "%s: %d frames in %d chunks." % (job["name"], len(jobs.all_frame_keys(job)), len(job["chunks"])))
        self.run_task("publish", t)

    def a_bench(self, n=10):
        dr = jobs.Draft.latest()
        if not dr or dr.load().get("state") != "packed":
            raise ValueError("Import a .blend file first; the speed test uses its frames.")
        d = dr.load()
        p0 = d["parts"][0]
        n = min(int(n), p0["frame_end"] - p0["frame_start"] + 1)
        mid = max(p0["frame_start"], (p0["frame_start"] + p0["frame_end"]) // 2 - n // 2)
        keys = [jobs.key(0, f) for f in range(mid, mid + n)]
        self.run_task("bench", lambda p: jobs.publish(dr, "bench", bench_frames=keys, progress=p))

    def a_stop(self, job):
        jobs.set_control(job, state="stopped")
        self.toast("info", "Render paused", "Resume any time; it continues from where it stopped.")

    def a_resume(self, job):
        jobs.set_control(job, state="running")

    def a_remake_video(self, job, audio=None):
        if audio is not None:
            jobs.set_control(job, audio=audio or None)
        st = self.coord.state(job)
        st.pop("video_ok_for", None)
        self.coord.save_state(job, st)
        jobs.set_control(job, state="running")

    def a_discard_draft(self):
        dr = jobs.Draft.latest()
        if dr:
            d = dr.load()
            d["state"] = "discarded" if not d.get("published") else d["state"]
            d["hidden"] = True
            dr.save(d)

    # ---------- state ----------
    def peer_status(self):
        out = []
        cfg = config.load()
        myver = blender.version(cfg.get("blender_path"))
        for p in cfg.get("peers", []):
            hp = os.path.join(config.PEERS, p["short"], "prev", "hello.json")
            h = jobs.read_json(hp, {}) or {}
            info = self.st.conn_info(p["id"])
            age = self.coord.live.age(p["short"], h, hp)
            alive, stale = Liveness.judge(age, info["connected"], h)
            out.append({"id": p["id"], "short": p["short"], "name": h.get("name") or p["name"], **info,
                        "worker": {"alive": alive, "stale": stale, "age": round(age) if age < 1e6 else None,
                                   "paused": h.get("paused"),
                                   "blender": h.get("blender"), "gpu": h.get("gpu"), "busy": h.get("busy"),
                                   "current": h.get("current"), "os": h.get("os"), "error": h.get("error"), "app": h.get("app"),
                                   "version_match": (blender.major_minor(h.get("blender")) == blender.major_minor(myver))
                                   if h.get("blender") else None}})
        return out

    def state(self):
        cfg = config.load()
        bp = cfg.get("blender_path")
        base = {"role": self.role, "version": __version__, "name": cfg.get("name"), "home": config.HOME,
                "blender": {"path": bp, "version": blender.version(bp)}, "task": self.task,
                "st": {"state": self.st.state, "error": self.st.error, "my_id": self.st.my_id},
                "events": self.events[-20:], "logs": self.logs[-60:], "now": time.time(),
                "settings": {k: cfg.get(k) for k in ("chunk_size", "mac_renders", "output_dir", "crf", "autostart", "name")},
                "update": getattr(self, "updater", None) and self.updater.state}
        if self.role == "mac":
            base["ffmpeg"] = bool(video.find_ffmpeg())
            base["code"] = self.st.connect_code()
            base["peers"] = self.peer_status()
            base["pending"] = self.st.pending()
            dr = jobs.Draft.latest()
            d = dr.load() if dr else None
            base["draft"] = None if (not d or d.get("hidden")) else d
            snaps = self.coord.all()
            js = sorted(snaps.values(), key=lambda j: j.get("created", 0))
            renders = [j for j in js if j.get("kind") == "render"]
            active = [j for j in renders if j.get("state") in ("running", "stopped")]
            base["job"] = (active or renders or [None])[-1]
            base["history"] = [{"id": j["id"], "name": j["name"], "state": j["state"], "total": j.get("total"),
                                "video": j.get("video"), "created": j.get("created")} for j in reversed(renders)][:12]
            benches = [j for j in js if j.get("kind") == "bench"]
            base["bench"] = benches[-1] if benches else None
            base["mac_worker"] = {"current": self.worker.current, "gpu": self.worker.gpu, "error": self.worker.last_error}
            launcher = os.path.join(os.path.dirname(config.APP_DIR), "launch.py")
            base["mcp_cmd"] = 'claude mcp add --scope user renderlink -- "%s" "%s" mcp' % (sys.executable, launcher)
        else:
            pc = cfg.get("peer_code")
            w = self.worker
            cur = jobs.list_jobs_in(config.SYNC_JOBS)
            running = [j for j in cur if (jobs.read_json(os.path.join(config.SYNC_JOBS, j["id"], "control.json"), {}) or {}).get("state") == "running"]
            done_here = 0
            jobinfo = None
            if running:
                j = running[-1]
                st = jobs.read_json(os.path.join(config.SYNC_PREV, j["id"], "status.json"), {}) or {}
                done_here = len(st.get("frames", {}))
                recent = sorted(st.get("frames", {}).items(), key=lambda kv: kv[1]["ts"])[-8:]
                jobinfo = {"id": j["id"], "name": j["name"], "kind": j["kind"], "done": done_here,
                           "total": len(jobs.all_frame_keys(j)),
                           "recent": [{"key": k, "frame": jobs.parse_key(k)[1], "secs": v["secs"],
                                       "jpg": os.path.join(config.SYNC_PREV, j["id"], k + ".jpg")} for k, v in recent]}
            base.update({
                "peer": {"code": pc, **(self.st.conn_info(pc) if pc else {"connected": False})},
                "my_code": self.st.my_id, "paused": w.paused, "current": w.current, "gpu": w.gpu,
                "error": w.last_error, "job": jobinfo, "rendered": w.total_rendered,
                "autostart": autostart_enabled(), "is_mac": config.IS_MAC,
            })
        return base


# ---------- Windows autostart (only with the friend's explicit OK, toggled in the app) ----------

def startup_shortcut():
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs", "Startup",
                        "RenderLink.vbs")


def autostart_enabled():
    if config.IS_WIN:
        return os.path.exists(startup_shortcut())
    if config.IS_MAC:
        return os.path.exists(os.path.expanduser("~/Library/LaunchAgents/com.renderlink.worker.plist"))
    return False


def _entry():
    """How to start the app: through launch.py (applies downloaded updates) when installed."""
    launcher = os.path.join(os.path.dirname(config.APP_DIR), "launch.py")
    return '"%s"' % launcher if os.path.exists(launcher) else "-m renderlink"


def _entry_args():
    launcher = os.path.join(os.path.dirname(config.APP_DIR), "launch.py")
    return [launcher] if os.path.exists(launcher) else ["-m", "renderlink"]


def set_autostart(on, role):
    py = sys.executable
    if config.IS_WIN:
        pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
        if os.path.exists(pyw):
            py = pyw
        p = startup_shortcut()
        if on:
            root = os.path.dirname(config.APP_DIR)
            with open(p, "w", encoding="utf-8") as f:
                f.write('Set s = CreateObject("WScript.Shell")\r\ns.CurrentDirectory = "%s"\r\n'
                        's.Run """%s"" %s %s --background", 0, False\r\n' % (root, py, _entry(), role))
        elif os.path.exists(p):
            os.remove(p)
    elif config.IS_MAC:
        p = os.path.expanduser("~/Library/LaunchAgents/com.renderlink.worker.plist")
        if on:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write("""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Label</key><string>com.renderlink.worker</string>
<key>ProgramArguments</key><array><string>%s</string>%s<string>%s</string><string>--background</string></array>
<key>WorkingDirectory</key><string>%s</string><key>RunAtLoad</key><true/></dict></plist>""" % (
                    py, "".join("<string>%s</string>" % x for x in _entry_args()), role,
                    os.path.dirname(config.APP_DIR)))
        elif os.path.exists(p):
            os.remove(p)
    config.update(autostart=bool(on))


# ---------- HTTP ----------

def make_handler(be):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json", extra=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, default=str).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == "/api/ping":
                return self._send(200, {"app": "renderlink", "role": be.role, "pid": os.getpid()})
            if u.path == "/api/state":
                try:
                    return self._send(200, be.state())
                except Exception as e:
                    return self._send(500, {"error": str(e), "trace": traceback.format_exc()})
            if u.path == "/img":
                q = urllib.parse.parse_qs(u.query)
                p = os.path.abspath(q.get("p", [""])[0])
                roots = [config.HOME] + ([os.path.abspath(config.load().get("output_dir"))]
                                         if config.load().get("output_dir") else [])
                if not any(p.startswith(r + os.sep) for r in roots) or not os.path.isfile(p):
                    return self._send(404, "not found", "text/plain")
                ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
                size = os.path.getsize(p)
                rng = self.headers.get("Range")
                if rng and rng.startswith("bytes="):     # video seeking
                    a_, _, b_ = rng[6:].partition("-")
                    start = int(a_) if a_ else max(0, size - int(b_ or 0))
                    end = min(int(b_), size - 1) if (a_ and b_) else size - 1
                    end = min(end, start + 4 * 1024 * 1024 - 1)
                    with open(p, "rb") as f:
                        f.seek(start)
                        data = f.read(end - start + 1)
                    self.send_response(206)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (start, start + len(data) - 1, size))
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                with open(p, "rb") as f:
                    data = f.read()
                return self._send(200, data, ctype, {"Cache-Control": "max-age=3600", "Accept-Ranges": "bytes"})
            name = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
            if name == "index.html":
                name = "mac.html" if be.role == "mac" else "worker.html"
            p = os.path.abspath(os.path.join(config.UI_DIR, name))
            if not p.startswith(config.UI_DIR) or not os.path.isfile(p):
                return self._send(404, "not found", "text/plain")
            with open(p, "rb") as f:
                return self._send(200, f.read(), mimetypes.guess_type(p)[0] or "text/plain")

        def do_POST(self):
            # only our own window (same origin) may call the API
            origin = self.headers.get("Origin")
            if origin and not origin.startswith(("http://127.0.0.1", "http://localhost")):
                return self._send(403, {"error": "forbidden"})
            n = int(self.headers.get("Content-Length") or 0)
            try:
                data = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                data = {}
            action = urllib.parse.urlparse(self.path).path.replace("/api/", "")
            try:
                res = dispatch(be, action, data)
                return self._send(200, {"ok": True, "result": res})
            except LookupError as e:
                return self._send(200, {"ok": False, "confirm": str(e).strip("'\"")})
            except Exception as e:
                be.log("action %s: %s" % (action, e))
                return self._send(200, {"ok": False, "error": str(e)})
    return H


def dispatch(be, action, d):
    cfg = config.load()
    if action == "open":
        p = d.get("path")
        if p and os.path.exists(p):
            if config.IS_MAC:
                subprocess.Popen(["open", "-R", p] if d.get("reveal") else ["open", p])
            elif config.IS_WIN:
                if d.get("reveal"):
                    subprocess.Popen(["explorer", "/select,", p])
                else:
                    os.startfile(p)
        return True
    if action == "settings":
        allowed = {"chunk_size": int, "mac_renders": bool, "output_dir": str, "crf": int, "name": str, "blender_path": str}
        upd = {k: allowed[k](v) for k, v in d.items() if k in allowed}
        if "blender_path" in upd and not os.path.isfile(upd["blender_path"]):
            raise ValueError("No Blender executable at that path.")
        if "chunk_size" in upd:
            upd["chunk_size"] = max(1, min(200, upd["chunk_size"]))
        config.update(**upd)
        if "name" in upd:
            be.worker.name_ = upd["name"]
        return config.load()
    if action == "quit":
        threading.Thread(target=lambda: (time.sleep(0.3), be.st.stop(), os._exit(0)), daemon=True).start()
        return True
    if action == "autostart":
        set_autostart(bool(d.get("on")), be.role)
        return autostart_enabled()
    if action == "check_update":
        be.updater.check_now()
        return be.updater.state
    if action == "install_update":
        if not be.updater.state.get("staged"):
            raise ValueError("No update is downloaded yet.")
        threading.Thread(target=be.updater.restart, daemon=True).start()
        return True
    if action == "dismiss":
        be.events = [e for e in be.events if e["id"] != d.get("id")]
        return True
    if be.role == "mac":
        if action == "pack":
            return be.a_pack(d.get("files") or [])
        if action == "test":
            return be.a_test(d.get("add"), bool(d.get("redo")))
        if action == "cancel_task":
            return be.a_cancel_task()
        if action == "render":
            return be.a_render(d.get("audio"), bool(d.get("force")))
        if action == "bench":
            return be.a_bench(d.get("n", 10))
        if action == "stop":
            return be.a_stop(d["job"])
        if action == "resume":
            return be.a_resume(d["job"])
        if action == "redo":
            be.coord.redo(d["job"], d["keys"])
            return True
        if action == "ignore":
            be.coord.ignore(d["job"], d["keys"])
            return True
        if action == "remake_video":
            return be.a_remake_video(d["job"], d.get("audio"))
        if action == "allow":
            p = be.st.allow(d["id"], d.get("name"))
            be.toast("pair", "Device connected", "%s is now linked." % p["name"])
            return p
        if action == "deny":
            return be.st.deny(d["id"])
        if action == "remove_peer":
            return be.st.remove_peer(d["id"])
        if action == "discard_draft":
            return be.a_discard_draft()
    else:
        if action == "connect":
            dev = be.st.join(d.get("code", ""))
            be.known_pending.discard("connected")
            be.toast("info", "Code accepted", "Waiting for the Mac to approve this PC.")
            return dev
        if action == "pause":
            be.worker.set_paused(True)
            config.update(paused=True)
            return True
        if action == "resume":
            be.worker.set_paused(False)
            config.update(paused=False)
            return True
    raise ValueError("Unknown action: %s" % action)


def serve(role):
    be = Backend(role)
    srv = None
    for _ in range(60):                       # after an update the old engine may still hold the port
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", ui_port(role)), make_handler(be))
            break
        except OSError:
            time.sleep(0.5)
    if srv is None:
        raise SystemExit("UI port %d is busy" % ui_port(role))
    srv.daemon_threads = True
    be.httpd = srv
    be.start()
    srv.serve_forever()


# ---------- launcher ----------

def ping(role):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % ui_port(role), timeout=1.5) as r:
            return json.loads(r.read()).get("app") == "renderlink"
    except Exception:
        return False


def spawn_background(role):
    config.ensure_dirs()
    log = open(os.path.join(config.LOGS, "background.log"), "a")
    py = sys.executable
    kw = dict(stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, cwd=os.path.dirname(config.APP_DIR))
    if config.IS_WIN:
        pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
        if os.path.exists(pyw):
            py = pyw
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
    else:
        kw["start_new_session"] = True
    launcher = os.path.join(os.path.dirname(config.APP_DIR), "launch.py")
    cmd = [py, launcher, role, "--background"] if os.path.exists(launcher) else [py, "-m", "renderlink", role, "--background"]
    subprocess.Popen(cmd, **kw)
    for _ in range(80):
        if ping(role):
            return True
        time.sleep(0.25)
    return False


def open_window(role, use_browser=False):
    url = "http://127.0.0.1:%d/" % ui_port(role)
    title = "RenderLink" + (" - Mac" if role == "mac" else " - Render Node")
    if not use_browser:
        try:
            import webview
            from webview.dom import DOMEventHandler

            class Api:
                def pick_files(self):
                    w = webview.windows[0]
                    r = w.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True,
                                             file_types=("Blender files (*.blend)",))
                    return list(r or [])

                def pick_audio(self):
                    w = webview.windows[0]
                    r = w.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
                                             file_types=("Audio (*.wav;*.mp3;*.m4a;*.aac;*.flac)", "All files (*.*)"))
                    return (list(r) or [None])[0] if r else None

                def pick_blender(self):
                    w = webview.windows[0]
                    r = w.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False)
                    return (list(r) or [None])[0] if r else None

                def pick_folder(self):
                    w = webview.windows[0]
                    r = w.create_file_dialog(webview.FileDialog.FOLDER)
                    return (list(r) or [None])[0] if r else None

            win = webview.create_window(title, url, js_api=Api(),
                                        width=1360 if role == "mac" else 960, height=900 if role == "mac" else 820,
                                        min_size=(900, 640) if role == "mac" else (720, 600),
                                        background_color="#0a0b0e")

            def on_drop(e):
                files = [f.get("pywebviewFullPath") for f in e.get("dataTransfer", {}).get("files", [])]
                files = [f for f in files if f]
                if files:
                    win.evaluate_js("window.rlDropped && window.rlDropped(%s)" % json.dumps(files))

            def loaded():
                try:
                    win.dom.document.events.dragenter += DOMEventHandler(lambda e: None, True, True)
                    win.dom.document.events.dragover += DOMEventHandler(lambda e: None, True, True, debounce=500)
                    win.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
                except Exception as ex:
                    print("drag-drop setup:", ex)

            win.events.loaded += loaded
            webview.start()
            return
        except ImportError:
            pass
    import webbrowser
    webbrowser.open(url)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="renderlink")
    ap.add_argument("role", choices=["mac", "worker"])
    ap.add_argument("--background", action="store_true")
    ap.add_argument("--browser", action="store_true")
    ap.add_argument("--after-update", action="store_true")
    a = ap.parse_args(argv)
    if a.background:
        if a.after_update:
            for _ in range(40):                  # wait for the old engine to exit
                if not ping(a.role):
                    break
                time.sleep(0.5)
        if ping(a.role):
            print("RenderLink is already running.")
            return
        serve(a.role)
        return
    if not ping(a.role):
        if not spawn_background(a.role):
            print("The background engine did not start. Log: %s" % os.path.join(config.LOGS, "background.log"))
            sys.exit(1)
    open_window(a.role, a.browser)
