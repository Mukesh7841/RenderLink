"""Auto update from GitHub Releases (both Mac and render PC).

How it works
  1. Every 30 min (and at start) ask GitHub for the latest release of the repo in update.json.
  2. If its version is newer than ours, download the renderlink-app-*.zip asset, check its SHA-256
     against the .sha256 asset, and unpack it into <app>/update/staged/.
  3. As soon as this machine is idle (no frame rendering, no preview/pack task) - or at the latest
     after FORCE_AFTER seconds - the background engine restarts itself through launch.py,
     which swaps the staged code in before anything is imported. Renders resume where they stopped.

Never runs from a developer checkout (a .git folder or a DEV file next to launch.py).
"""
import hashlib
import json
import os
import shutil
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

from . import __version__, config

PKG_DIR = config.APP_DIR                      # .../app/renderlink
ROOT = os.path.dirname(PKG_DIR)               # .../app   (holds launch.py)
UPD = os.path.join(ROOT, "update")
STAGED = os.path.join(UPD, "staged")
CHECK_EVERY = 30 * 60
FORCE_AFTER = 30 * 60


def vtuple(v):
    out = []
    for p in str(v or "0").lstrip("vV").split("."):
        n = "".join(ch for ch in p if ch.isdigit())
        out.append(int(n or 0))
    return tuple(out + [0] * (3 - len(out)))


def repo():
    if os.environ.get("RL_UPDATE_REPO"):
        return os.environ["RL_UPDATE_REPO"]
    try:
        with open(os.path.join(PKG_DIR, "update.json"), encoding="utf-8") as f:
            return json.load(f).get("repo")
    except (OSError, ValueError):
        return None


def disabled_reason():
    if os.environ.get("RL_NO_UPDATE"):
        return "turned off (RL_NO_UPDATE)"
    if os.path.isdir(os.path.join(ROOT, ".git")) or os.path.exists(os.path.join(ROOT, "DEV")):
        return "developer copy"
    if not os.path.exists(os.path.join(ROOT, "launch.py")):
        return "not installed with the installer"
    if not repo():
        return "no update source"
    return None


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "RenderLink-updater", "Accept": "application/vnd.github+json"})
    ctx = ssl.create_default_context()
    try:
        import certifi                      # present on most Python installs; falls back to system store
        ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    return urllib.request.urlopen(req, timeout=timeout, context=ctx)


class Updater:
    def __init__(self, backend):
        self.be = backend
        self.state = {"current": __version__, "latest": None, "status": "idle", "error": None,
                      "checked": None, "staged": None, "disabled": disabled_reason(), "repo": repo()}
        self._wake = threading.Event()
        self.staged_at = None
        # a version staged by an earlier run (e.g. app was closed before it could restart)
        sv = self.staged_version()
        if sv and vtuple(sv) > vtuple(__version__):
            self.state.update(staged=sv, status="ready")
            self.staged_at = time.time()

    def staged_version(self):
        try:
            with open(os.path.join(STAGED, "renderlink", "__init__.py"), encoding="utf-8") as f:
                for line in f:
                    if line.startswith("__version__"):
                        return line.split("=", 1)[1].strip().strip("\"'")
        except OSError:
            return None

    def start(self):
        if self.state["disabled"]:
            self.be.log("Auto update off: %s" % self.state["disabled"])
            return
        threading.Thread(target=self.loop, daemon=True).start()

    def check_now(self):
        self._wake.set()

    # ---------- loop ----------
    def loop(self):
        time.sleep(float(os.environ.get("RL_UPDATE_DELAY", 20)))   # let the app settle first
        last = 0
        while True:
            try:
                if not self.state["staged"] and (time.time() - last > CHECK_EVERY or self._wake.is_set()):
                    self._wake.clear()
                    last = time.time()
                    self.check_and_stage()
                if self.state["staged"]:
                    self.maybe_restart()
            except Exception as e:
                self.state.update(status="error", error=str(e)[:300])
                self.be.log("update: %s" % e)
            self._wake.wait(15)

    def check_and_stage(self):
        self.state.update(status="checking", error=None)
        url = os.environ.get("RL_UPDATE_URL") or "https://api.github.com/repos/%s/releases/latest" % repo()
        with _get(url) as r:
            rel = json.load(r)
        self.state["checked"] = time.time()
        tag = rel.get("tag_name") or ""
        self.state["latest"] = tag.lstrip("vV")
        if vtuple(tag) <= vtuple(__version__):
            self.state["status"] = "up-to-date"
            return
        assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        zname = next((n for n in assets if n.startswith("renderlink-app") and n.endswith(".zip")), None)
        if not zname:
            raise RuntimeError("release %s has no renderlink-app zip" % tag)
        self.state["status"] = "downloading"
        self.be.log("Update %s found, downloading" % tag)
        os.makedirs(UPD, exist_ok=True)
        zpath = os.path.join(UPD, zname)
        with _get(assets[zname], timeout=120) as r, open(zpath + ".part", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(zpath + ".part", zpath)
        want = None
        if zname + ".sha256" in assets:
            with _get(assets[zname + ".sha256"]) as r:
                want = r.read().decode().split()[0].strip().lower()
        got = hashlib.sha256(open(zpath, "rb").read()).hexdigest()
        if want and want != got:
            os.remove(zpath)
            raise RuntimeError("download check failed (SHA-256 mismatch)")
        tmp = os.path.join(UPD, "unpack")
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(zpath) as z:
            for n in z.namelist():
                if n.startswith("/") or ".." in n.replace("\\", "/").split("/"):
                    raise RuntimeError("unsafe path in update zip")
            z.extractall(tmp)
        if not os.path.isfile(os.path.join(tmp, "renderlink", "__init__.py")):
            raise RuntimeError("update zip has no renderlink package")
        shutil.rmtree(STAGED, ignore_errors=True)
        os.replace(tmp, STAGED)
        os.remove(zpath)
        sv = self.staged_version() or self.state["latest"]
        self.staged_at = time.time()
        self.state.update(staged=sv, status="ready")
        self.be.log("Update %s ready; installs when this machine is idle" % sv)
        self.be.toast("info", "Update downloaded", "RenderLink %s installs automatically when nothing is rendering." % sv)

    # ---------- restart into the new version ----------
    def idle(self):
        be = self.be
        if be.task.get("running"):
            return False
        cur = be.worker.current
        if cur and cur.get("frame") is not None and not be.worker.paused:
            return False
        return True

    def maybe_restart(self):
        forced = self.staged_at and time.time() - self.staged_at > FORCE_AFTER
        if not (self.idle() or forced):
            self.state["status"] = "waiting"
            return
        self.restart()

    def restart(self):
        be = self.be
        self.state["status"] = "installing"
        be.log("Installing update %s and restarting" % self.state["staged"])
        try:
            be.worker.stop_for_update()       # stop Blender cleanly; unfinished frame is redone later
        except Exception:
            pass
        try:
            be.st.stop()
        except Exception:
            pass
        py = sys.executable
        logf = open(os.path.join(config.LOGS, "background.log"), "a")
        kw = dict(cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        if config.IS_WIN:
            pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
            if os.path.exists(pyw):
                py = pyw
            kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
        else:
            kw["start_new_session"] = True
        # start the new engine first; it waits until this one has exited and freed the UI port
        subprocess.Popen([py, os.path.join(ROOT, "launch.py"), be.role, "--background", "--after-update"], **kw)
        time.sleep(0.3)
        os._exit(0)
