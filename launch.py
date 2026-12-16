"""RenderLink starter.

Shortcuts, the Mac app and "start with Windows" all run this file. Before importing anything from the
app it installs an update that the background engine downloaded into update/staged/, keeping the
previous version in update/previous/ so a broken update can be rolled back by hand.

    python launch.py mac|worker [--background]
    python launch.py mcp          (RenderLink tools for Claude Code, stdio)
"""
import hashlib
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
UPD = os.path.join(ROOT, "update")
STAGED = os.path.join(UPD, "staged")
PREV = os.path.join(UPD, "previous")
PKG = os.path.join(ROOT, "renderlink")


def log(msg):
    try:
        os.makedirs(UPD, exist_ok=True)
        with open(os.path.join(UPD, "update.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def _move(src, dst, tries=20):
    for i in range(tries):                  # Windows can hold a folder for a moment
        try:
            os.replace(src, dst)
            return True
        except OSError:
            time.sleep(0.25)
    return False


def apply_staged():
    new_pkg = os.path.join(STAGED, "renderlink")
    if not os.path.isfile(os.path.join(new_pkg, "__init__.py")):
        return
    shutil.rmtree(PREV, ignore_errors=True)
    os.makedirs(PREV, exist_ok=True)
    if os.path.isdir(PKG) and not _move(PKG, os.path.join(PREV, "renderlink")):
        log("could not move the current version aside; will retry next start")
        return
    if not _move(new_pkg, PKG):
        _move(os.path.join(PREV, "renderlink"), PKG)          # put the old one back
        log("could not install the update; kept the current version")
        return
    for name in ("launch.py", "requirements.txt"):            # small files that travel with the app
        src = os.path.join(STAGED, name)
        if os.path.isfile(src):
            try:
                if os.path.isfile(os.path.join(ROOT, name)):
                    shutil.copy2(os.path.join(ROOT, name), os.path.join(PREV, name))
                shutil.copy2(src, os.path.join(ROOT, name))
            except OSError:
                pass
    shutil.rmtree(STAGED, ignore_errors=True)
    log("update installed")


def ensure_requirements():
    req = os.path.join(ROOT, "requirements.txt")
    if not os.path.isfile(req):
        return
    want = hashlib.sha1(open(req, "rb").read()).hexdigest()
    mark = os.path.join(UPD, "requirements.sha1")
    try:
        if open(mark).read().strip() == want:
            return
    except OSError:
        pass
    py = sys.executable
    if py.lower().endswith("pythonw.exe"):
        py = py[:-5] + ".exe"
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    r = subprocess.run([py, "-m", "pip", "install", "-q", "-r", req], capture_output=True, text=True, **kw)
    if r.returncode == 0:
        os.makedirs(UPD, exist_ok=True)
        with open(mark, "w") as f:
            f.write(want)
    else:
        log("pip install failed: " + (r.stderr or r.stdout)[-500:])


if __name__ == "__main__":
    if sys.argv[1:2] == ["mcp"]:            # Claude Code's RenderLink tools; the engine installs updates
        sys.path.insert(0, ROOT)
        from renderlink.mcp_server import main as mcp_main
        mcp_main()
        sys.exit(0)
    try:
        apply_staged()
        ensure_requirements()
    except Exception as e:                  # never block the app from starting
        log("starter error: %s" % e)
    sys.path.insert(0, ROOT)
    os.chdir(ROOT)
    from renderlink.app import main
    main(sys.argv[1:])
