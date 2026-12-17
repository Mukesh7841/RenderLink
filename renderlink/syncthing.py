"""Runs a private Syncthing for RenderLink and does the connect-code pairing.

Syncthing moves files directly PC <-> Mac (encrypted, through relays when on different networks),
so no server or cloud storage is needed. It reconnects by itself after restarts or net drops.

Folders
  rl-jobs            Mac sendonly  -> PC receiveonly     (job.json, .blend, assign/, control.json)
  rl-prev-<short>    PC sendonly   -> Mac receiveonly    (hello, status, small JPG previews)
  rl-frames-<short>  PC sendonly   -> Mac receiveonly    (final PNG frames)
"""
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import config

# Applied to every RenderLink folder, new or old.
#  pullerPauseS: after a failed pull (a heartbeat file changed while it was being copied) Syncthing
#  waits 60 s and longer by default; during that time the Mac hears nothing from the device.
#  rescanIntervalS: the file watcher sees changes at once; the full rescan is only a safety net.
FOLDER_TUNING = {"fsWatcherEnabled": True, "fsWatcherDelayS": 1, "rescanIntervalS": 300, "pullerPauseS": 2}

ID_RE = re.compile(r"^[A-Z2-7]{7}(-[A-Z2-7]{7}){7}$")
NO_WINDOW = 0x08000000 if config.IS_WIN else 0


def short(dev_id):
    return dev_id.split("-")[0].lower()


def parse_code(code):
    c = (code or "").strip().upper().replace(" ", "")
    if c.startswith("RL-"):
        c = c[3:]
    elif c.startswith("RL"):
        c = c[2:]
    c = c.replace("_", "-")
    if "-" not in c and len(c) == 56:
        c = "-".join(c[i:i + 7] for i in range(0, 56, 7))
    if not ID_RE.match(c):
        return None
    return c


class Syncthing:
    def __init__(self, role, log=print):
        self.role = role
        self.log = log
        self.proc = None
        self.my_id = None
        self.state = "starting"     # starting | running | missing | error
        self.error = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.cache = {"connections": {}, "pending": {}, "ts": 0, "folders": {}}
        self._comp_ts = 0

    # ---------- process ----------
    def base_url(self):
        return "http://127.0.0.1:%d" % config.load()["st_port"]

    def start(self):
        threading.Thread(target=self._supervise, daemon=True, name="syncthing").start()

    def stop(self):
        self._stop.set()
        if self.proc and self.proc.poll() is None:
            try:
                self.api("POST", "/rest/system/shutdown")
                self.proc.wait(timeout=10)
            except Exception:
                self.proc.terminate()

    def _spawn(self):
        cfg = config.load()
        exe = config.find_syncthing(cfg)
        if not exe:
            self.state = "missing"
            self.error = "Syncthing is missing. Run the installer again."
            return False
        env = dict(os.environ, STNODEFAULTFOLDER="1", STNOUPGRADE="1")
        logf = open(os.path.join(config.LOGS, "syncthing.log"), "a", encoding="utf-8")
        args = [exe, "serve", "--home", config.ST_HOME, "--no-browser", "--no-upgrade", "--no-restart",
                "--gui-address", "http://127.0.0.1:%d" % cfg["st_port"], "--gui-apikey", cfg["st_apikey"]]
        kw = dict(stdout=logf, stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW)
        if not config.IS_WIN:
            kw["start_new_session"] = True
        self.proc = subprocess.Popen(args, **kw)
        return True

    def _supervise(self):
        backoff = 2
        while not self._stop.is_set():
            # an instance we started earlier (app restarted) may already answer
            if not self.alive():
                if not self._spawn():
                    self._stop.wait(10)
                    continue
                for _ in range(60):
                    if self.alive() or (self.proc and self.proc.poll() is not None):
                        break
                    time.sleep(0.5)
            if self.alive():
                try:
                    self.setup()
                    self.state = "running"
                    self.error = None
                    backoff = 2
                except Exception as e:
                    self.error = "Syncthing setup: %s" % e
                    self.log(self.error)
                fails = 0
                while not self._stop.is_set() and fails < 3:
                    try:
                        self.refresh()
                        fails = 0
                    except Exception:
                        fails = 0 if self.alive() else fails + 1
                    self._stop.wait(3)
            if self._stop.is_set():
                break
            self.state = "error"
            self.error = "Connection engine stopped; restarting..."
            self._stop.wait(backoff)
            backoff = min(backoff * 2, 30)

    def alive(self):
        try:
            self.api("GET", "/rest/noauth/health", timeout=2)
            self.api("GET", "/rest/system/ping", timeout=2)
            return True
        except Exception:
            return False

    # ---------- REST ----------
    def api(self, method, path, body=None, timeout=10):
        cfg = config.load()
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url() + path, data=data, method=method,
                                     headers={"X-API-Key": cfg["st_apikey"], "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
        return json.loads(raw) if raw and raw[:1] in (b"{", b"[") else None

    def setup(self):
        self.my_id = self.api("GET", "/rest/system/status")["myID"]
        cfg = config.load()
        self.api("PATCH", "/rest/config/options", {"urAccepted": -1, "autoUpgradeIntervalH": 0,
                                                    "crashReportingEnabled": False, "startBrowser": False})
        self.api("PATCH", "/rest/config/devices/" + self.my_id, {"name": cfg["name"]})
        if self.role == "mac":
            self.ensure_folder("rl-jobs", config.SYNC_JOBS, "sendonly", [p["id"] for p in cfg.get("peers", [])],
                               "RenderLink jobs")
            for p in cfg.get("peers", []):
                self._mac_peer_folders(p)
        else:
            mac = cfg.get("peer_code")
            devs = [mac] if mac else []
            me = short(self.my_id)
            self.ensure_folder("rl-jobs", config.SYNC_JOBS, "receiveonly", devs, "RenderLink jobs")
            self.ensure_folder("rl-prev-" + me, config.SYNC_PREV, "sendonly", devs, "RenderLink previews")
            self.ensure_folder("rl-frames-" + me, config.SYNC_FRAMES, "sendonly", devs, "RenderLink frames")

    def ensure_folder(self, fid, path, ftype, devices, label):
        os.makedirs(path, exist_ok=True)
        devs = [{"deviceID": d} for d in dict.fromkeys(devices)]
        try:
            cur = self.api("GET", "/rest/config/folders/" + fid)
        except urllib.error.HTTPError:
            cur = None
        if cur:
            have = {d["deviceID"] for d in cur.get("devices", [])}
            want = have | {d["deviceID"] for d in devs}
            patch = {k: v for k, v in FOLDER_TUNING.items() if cur.get(k) != v}
            if want != have or cur.get("type") != ftype:
                patch.update(type=ftype, devices=[{"deviceID": d} for d in sorted(want)])
            if patch:
                self.api("PATCH", "/rest/config/folders/" + fid, patch)
            return
        self.api("PUT", "/rest/config/folders/" + fid, dict(FOLDER_TUNING, **{
            "id": fid, "label": label, "path": path, "type": ftype, "devices": devs, "ignorePerms": True,
            "order": "oldestFirst" if "frames" in fid else "newestFirst",
        }))

    def add_device(self, dev_id, name):
        body = {"deviceID": dev_id, "name": name, "addresses": ["dynamic"], "autoAcceptFolders": False}
        extra = os.environ.get("RL_TEST_ADDR")
        if extra:
            body["addresses"] = [extra, "dynamic"]
        self.api("PUT", "/rest/config/devices/" + dev_id, body)

    def refresh(self):
        conns = self.api("GET", "/rest/system/connections").get("connections", {})
        pend = (self.api("GET", "/rest/cluster/pending/devices") or {}) if self.role == "mac" else {}
        comp = self.cache.get("completion") or {}
        if time.time() - self._comp_ts > 15:      # completion is costly for Syncthing; it changes slowly
            self._comp_ts = time.time()
            comp = {}
            cfg = config.load()
            peers = cfg.get("peers", []) if self.role == "mac" else ([{"id": cfg["peer_code"]}] if cfg.get("peer_code") else [])
            for p in peers:
                if not (conns.get(p["id"]) or {}).get("connected"):
                    continue
                try:
                    comp[p["id"]] = self.api("GET", "/rest/db/completion?device=" + p["id"], timeout=5)
                except Exception:
                    pass
        with self._lock:
            self.cache = {"connections": conns, "pending": pend, "completion": comp, "ts": time.time()}

    def connected(self, dev_id):
        c = self.cache.get("connections", {}).get(dev_id) or {}
        return bool(c.get("connected"))

    def conn_info(self, dev_id):
        c = self.cache.get("connections", {}).get(dev_id) or {}
        comp = (self.cache.get("completion") or {}).get(dev_id) or {}
        return {"connected": bool(c.get("connected")), "address": c.get("address"), "type": c.get("type"),
                "in_bps": None, "completion": comp.get("completion"), "need_bytes": comp.get("needBytes")}

    # ---------- pairing: Mac side ----------
    def connect_code(self):
        return ("RL-" + self.my_id) if self.my_id else None

    def pending(self):
        known = {p["id"] for p in config.load().get("peers", [])}
        out = []
        for dev, info in (self.cache.get("pending") or {}).items():
            if dev in known:
                continue
            out.append({"id": dev, "short": short(dev), "name": info.get("name") or short(dev),
                        "address": info.get("address"), "time": info.get("time")})
        return out

    def _mac_peer_folders(self, p):
        s = p["short"]
        self.ensure_folder("rl-prev-" + s, os.path.join(config.PEERS, s, "prev"), "receiveonly", [p["id"]],
                           "%s previews" % p["name"])
        self.ensure_folder("rl-frames-" + s, os.path.join(config.PEERS, s, "frames"), "receiveonly", [p["id"]],
                           "%s frames" % p["name"])

    def allow(self, dev_id, name=None):
        cfg = config.load()
        name = name or short(dev_id)
        self.add_device(dev_id, name)
        peers = [p for p in cfg.get("peers", []) if p["id"] != dev_id]
        p = {"id": dev_id, "short": short(dev_id), "name": name, "added": time.time()}
        peers.append(p)
        config.update(peers=peers)
        self.ensure_folder("rl-jobs", config.SYNC_JOBS, "sendonly", [x["id"] for x in peers], "RenderLink jobs")
        self._mac_peer_folders(p)
        try:
            self.api("DELETE", "/rest/cluster/pending/devices?device=" + dev_id)
        except Exception:
            pass
        return p

    def deny(self, dev_id):
        try:
            self.api("DELETE", "/rest/cluster/pending/devices?device=" + dev_id)
        except Exception:
            pass

    def remove_peer(self, dev_id):
        cfg = config.load()
        config.update(peers=[p for p in cfg.get("peers", []) if p["id"] != dev_id])
        try:
            self.api("DELETE", "/rest/config/devices/" + dev_id)
        except Exception:
            pass

    # ---------- pairing: PC side ----------
    def join(self, code):
        dev = parse_code(code)
        if not dev:
            raise ValueError("That code does not look right. Copy the full code from the Mac app; it starts with RL-.")
        if dev == self.my_id:
            raise ValueError("That is this PC's own code. Paste the code shown on the Mac.")
        config.update(peer_code=dev)
        self.add_device(dev, "Mac")
        self.setup()
        return dev
