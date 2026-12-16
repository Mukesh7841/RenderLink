"""Paths and settings. Everything the app touches lives under one folder: ~/RenderLink."""
import glob
import json
import os
import platform
import secrets
import shutil
import socket
import sys
import threading

IS_MAC = sys.platform == "darwin"
IS_WIN = os.name == "nt"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
BL_SCRIPT = os.path.join(APP_DIR, "bl_scripts", "rl_blender.py")
UI_DIR = os.path.join(APP_DIR, "ui")

def _home():
    """Data folder: RENDERLINK_HOME, else the folder the installer chose (data_home.txt next to launch.py),
    else ~/RenderLink."""
    if os.environ.get("RENDERLINK_HOME"):
        return os.environ["RENDERLINK_HOME"]
    try:
        with open(os.path.join(os.path.dirname(APP_DIR), "data_home.txt"), encoding="utf-8-sig") as f:
            p = f.read().strip()
            if p:
                return p
    except OSError:
        pass
    return os.path.join(os.path.expanduser("~"), "RenderLink")


HOME = os.path.abspath(_home())


def path(*parts):
    return os.path.join(HOME, *parts)


# Layout
SYNC_JOBS = path("sync", "jobs")      # Mac -> PC   (Syncthing folder rl-jobs)
SYNC_PREV = path("sync", "prev")      # PC  -> Mac  (worker outbox: status + small JPG)
SYNC_FRAMES = path("sync", "frames")  # PC  -> Mac  (worker outbox: final PNG)
LOCAL_OUT = path("local")             # Mac's own worker outbox (prev/, frames/)
PEERS = path("peers")                 # Mac: peers/<short>/prev|frames (received)
DRAFTS = path("drafts")
TMP = path("tmp")
STATE = path("state")
LOGS = path("logs")
BIN = path("bin")
ST_HOME = path("syncthing")

_lock = threading.Lock()
CONFIG_FILE = path("config.json")
DEFAULTS = {
    "role": None,               # "mac" (controller) or "worker"
    "name": None,
    "worker_id": None,
    "blender_path": None,
    "syncthing_path": None,
    "chunk_size": 10,
    "mac_renders": True,
    "output_dir": path("output"),
    "st_port": None,
    "st_apikey": None,
    "peer_code": None,          # worker: the Mac's device id
    "autostart": False,
    "crf": 16,
}


def ensure_dirs():
    for d in (SYNC_JOBS, SYNC_PREV, SYNC_FRAMES, os.path.join(LOCAL_OUT, "prev"), os.path.join(LOCAL_OUT, "frames"),
              PEERS, DRAFTS, TMP, STATE, LOGS, BIN, ST_HOME):
        os.makedirs(d, exist_ok=True)


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg):
    with _lock:
        os.makedirs(HOME, exist_ok=True)
        tmp = CONFIG_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, CONFIG_FILE)


def update(**kw):
    cfg = load()
    cfg.update(kw)
    save(cfg)
    return cfg


def init(role):
    ensure_dirs()
    cfg = load()
    changed = False
    if cfg.get("role") != role:
        cfg["role"] = role
        changed = True
    if not cfg.get("worker_id"):
        cfg["worker_id"] = "mac" if role == "mac" else "pc-" + secrets.token_hex(3)
        changed = True
    if not cfg.get("name"):
        host = socket.gethostname().split(".")[0]
        cfg["name"] = host
        changed = True
    if not cfg.get("st_apikey"):
        cfg["st_apikey"] = secrets.token_urlsafe(24)
        changed = True
    if not cfg.get("st_port"):
        cfg["st_port"] = 48384 if role == "mac" else 48385
        changed = True
    if not cfg.get("blender_path") or not os.path.exists(cfg["blender_path"]):
        found = find_blender()
        if found:
            cfg["blender_path"] = found
            changed = True
    if changed:
        save(cfg)
    return cfg


def find_blender():
    cands = []
    env = os.environ.get("BLENDER")
    if env:
        cands.append(env)
    if IS_MAC:
        cands += ["/Applications/Blender.app/Contents/MacOS/Blender",
                  os.path.expanduser("~/Applications/Blender.app/Contents/MacOS/Blender")]
        cands += sorted(glob.glob("/Applications/Blender*.app/Contents/MacOS/Blender"), reverse=True)
    elif IS_WIN:
        for root in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            cands += sorted(glob.glob(os.path.join(root, "Blender Foundation", "Blender*", "blender.exe")), reverse=True)
        cands += sorted(glob.glob(r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"))
        cands += sorted(glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Blender*", "blender.exe")))
    w = shutil.which("blender")
    if w:
        cands.append(w)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def find_syncthing(cfg=None):
    cfg = cfg or load()
    exe = "syncthing.exe" if IS_WIN else "syncthing"
    cands = [cfg.get("syncthing_path"), os.path.join(BIN, exe), shutil.which("syncthing"),
             "/opt/homebrew/bin/syncthing", "/usr/local/bin/syncthing"]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def os_label():
    return "%s %s" % (platform.system(), platform.release())
