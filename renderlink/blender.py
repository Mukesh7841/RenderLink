"""Talks to the Blender executable (always in background mode, scripts inside .blend disabled)."""
import json
import os
import re
import subprocess
import tempfile

from . import config

_version_cache = {}
NO_WINDOW = 0x08000000 if config.IS_WIN else 0  # CREATE_NO_WINDOW


class BlenderError(Exception):
    pass


def version(blender_path):
    """'5.3.0' or None."""
    if not blender_path or not os.path.isfile(blender_path):
        return None
    key = (blender_path, os.path.getmtime(blender_path))
    if key not in _version_cache:
        try:
            out = subprocess.run([blender_path, "--version"], capture_output=True, text=True, timeout=60,
                                 creationflags=NO_WINDOW).stdout
            m = re.search(r"Blender\s+(\d+\.\d+(?:\.\d+)?)", out)
            _version_cache[key] = m.group(1) if m else None
        except Exception:
            _version_cache[key] = None
    return _version_cache[key]


def major_minor(v):
    if not v:
        return None
    return ".".join(v.split(".")[:2])


def base_cmd(blender_path, blend):
    return [blender_path, "-b", blend, "--disable-autoexec", "--python-exit-code", "3",
            "--python", config.BL_SCRIPT, "--"]


def _args_file(args):
    os.makedirs(config.TMP, exist_ok=True)
    fd, p = tempfile.mkstemp(prefix="rl-args-", suffix=".json", dir=config.TMP)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(args, f)
    return p


def parse_json(text):
    m = re.findall(r"RL_JSON_BEGIN(.*?)RL_JSON_END", text, re.S)
    return [json.loads(x) for x in m]


def run_script(blender_path, blend, args, timeout=1800):
    if not blender_path or not os.path.isfile(blender_path):
        raise BlenderError("Blender not found. Set its path in Settings.")
    af = _args_file(args)
    try:
        p = subprocess.run(base_cmd(blender_path, blend) + [af], capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    finally:
        try:
            os.remove(af)
        except OSError:
            pass
    out = (p.stdout or "") + "\n" + (p.stderr or "")
    res = parse_json(out)
    if not res:
        tail = "\n".join(out.strip().splitlines()[-15:])
        raise BlenderError("Blender did not respond (exit code %s):\n%s" % (p.returncode, tail))
    return res[-1], out


def inspect(blender_path, blend, scene=None):
    res, _ = run_script(blender_path, blend, {"mode": "inspect", "scene": scene}, timeout=600)
    return res


def pack(blender_path, blend, dst, scene=None):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    res, log = run_script(blender_path, blend, {"mode": "pack", "dst": dst, "scene": scene}, timeout=3600)
    if not os.path.isfile(dst):
        raise BlenderError("Packing failed:\n" + "\n".join(log.splitlines()[-15:]))
    return res


def start_render(blender_path, blend, frames, tmpdir, scene=None, backend=None, log_path=None, opts=None):
    """Start a background render of `frames`. Returns (Popen, args_file)."""
    af = _args_file({"mode": "render", "frames": list(frames), "tmpdir": tmpdir, "scene": scene, "backend": backend, **(opts or {})})
    kw = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
              bufsize=1, creationflags=NO_WINDOW)
    if not config.IS_WIN:
        kw["start_new_session"] = True
    proc = subprocess.Popen(base_cmd(blender_path, blend) + [af], **kw)
    return proc, af


def kill(proc):
    if proc is None or proc.poll() is not None:
        return
    try:
        if config.IS_WIN:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)
        else:
            import signal
            os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=15)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
