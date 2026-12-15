"""Job model, folder layout, drafts (pack + test preview)."""
import hashlib
import json
import os
import re
import shutil
import threading
import time

from . import blender, config, imaging, render


# ---------- small helpers ----------

def read_json(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = os.path.join(config.TMP, "w-%d-%d-%s" % (os.getpid(), threading.get_ident(), os.path.basename(p)))
    os.makedirs(config.TMP, exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
    _replace(tmp, p)


def _replace(src, dst, tries=25):
    """os.replace with retries: on Windows a file that Syncthing is reading can't be replaced for a moment."""
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            time.sleep(0.2)
        except OSError:
            shutil.move(src, dst)   # different drive
            return
    os.replace(src, dst)


def move(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    _replace(src, dst)


def key(part, frame):
    return "p%d_%05d" % (part, frame)


def parse_key(k):
    m = re.match(r"p(\d+)_(-?\d+)$", k)
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def sha1(p, cb=None):
    h = hashlib.sha1()
    size = os.path.getsize(p)
    done = 0
    with open(p, "rb") as f:
        while True:
            b = f.read(4 << 20)
            if not b:
                break
            h.update(b)
            done += len(b)
            if cb:
                cb(done / max(size, 1))
    return h.hexdigest()


def slug(s):
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s[:30] or "job"


# ---------- outboxes ----------
# An outbox is a folder with prev/ (hello.json, <job>/status.json, <job>/<key>.jpg) and frames/ (<job>/<key>.png).

def frames_dir(outbox_frames_root, job_id):
    return os.path.join(outbox_frames_root, job_id)


def prev_dir(outbox_prev_root, job_id):
    return os.path.join(outbox_prev_root, job_id)


def list_keys(d, ext):
    try:
        return {n[:-len(ext)] for n in os.listdir(d) if n.endswith(ext) and n.startswith("p")}
    except OSError:
        return set()


def all_frame_keys(job):
    out = []
    for c in job["chunks"]:
        for f in range(c["start"], c["end"] + 1):
            out.append(key(c["part"], f))
    return out


def chunk_keys(c):
    return [key(c["part"], f) for f in range(c["start"], c["end"] + 1)]


def job_dir(job_id):
    return os.path.join(config.SYNC_JOBS, job_id)


def list_jobs():
    return list_jobs_in(config.SYNC_JOBS)


def list_jobs_in(root):
    out = []
    try:
        names = os.listdir(root)
    except OSError:
        return out
    for n in names:
        j = read_json(os.path.join(root, n, "job.json"))
        if j:
            out.append(j)
    out.sort(key=lambda j: j.get("created", 0))
    return out


def control(job_id):
    return read_json(os.path.join(job_dir(job_id), "control.json"), {}) or {}


def set_control(job_id, **kw):
    c = control(job_id)
    c.update(kw)
    c["ts"] = time.time()
    write_json(os.path.join(job_dir(job_id), "control.json"), c)


# ---------- drafts (Mac side, before anything goes to the PC) ----------

class Draft:
    """drafts/<id>/draft.json + part<N>.blend + test/"""

    def __init__(self, draft_id):
        self.id = draft_id
        self.dir = os.path.join(config.DRAFTS, draft_id)
        self.file = os.path.join(self.dir, "draft.json")

    def load(self):
        return read_json(self.file, {}) or {}

    def save(self, d):
        write_json(self.file, d)

    @staticmethod
    def latest():
        try:
            names = sorted(os.listdir(config.DRAFTS))
        except OSError:
            return None
        for n in reversed(names):
            if os.path.isfile(os.path.join(config.DRAFTS, n, "draft.json")):
                return Draft(n)
        return None


def create_draft(files, cfg, progress=lambda msg, frac=None: None):
    files = [os.path.abspath(f) for f in files]
    files.sort(key=natural_key)
    name = os.path.splitext(os.path.basename(files[0]))[0]
    if len(files) > 1:
        name = "%s +%d" % (name, len(files) - 1)
    draft_id = time.strftime("%Y%m%d-%H%M%S-") + slug(name)
    dr = Draft(draft_id)
    os.makedirs(dr.dir, exist_ok=True)
    bl = cfg.get("blender_path")
    d = {"id": draft_id, "name": name, "files": files, "state": "checking", "parts": [], "errors": [],
         "warnings": [], "created": time.time(), "tests": {}, "chunk_size": int(cfg.get("chunk_size") or 10)}
    dr.save(d)
    myver = blender.version(bl)
    if not myver:
        d["errors"].append("Blender not found (%s). Set its path in Settings." % bl)
        d["state"] = "error"
        dr.save(d)
        return dr
    d["blender_version"] = myver
    for i, f in enumerate(files):
        progress("Checking %s" % os.path.basename(f), i / max(len(files), 1) * 0.4)
        if not os.path.isfile(f) or not f.lower().endswith(".blend"):
            d["errors"].append("%s is not a .blend file." % os.path.basename(f))
            continue
        try:
            info = blender.inspect(bl, f)
        except blender.BlenderError as e:
            d["errors"].append("%s: %s" % (os.path.basename(f), e))
            continue
        fv = info.get("blender_version")
        info["idx"] = i
        info["src"] = f
        info["label"] = os.path.splitext(os.path.basename(f))[0]
        d["parts"].append(info)
        d["errors"] += ["%s: %s" % (info["label"], e) for e in info.get("errors", [])]
        d["warnings"] += ["%s: %s" % (info["label"], w) for w in info.get("warnings", [])]
        if fv and fv != myver:
            d["warnings"].append("%s: saved with Blender %s, will render with %s." % (info["label"], fv, myver))
    fps = {p["fps"] for p in d["parts"]}
    res = {tuple(p["resolution"]) for p in d["parts"]}
    if len(fps) > 1:
        d["errors"].append("Scenes use different frame rates (%s). One video needs a single frame rate." % ", ".join(map(str, sorted(fps))))
    if len(res) > 1:
        d["warnings"].append("Scenes use different resolutions: %s." % ", ".join("%dx%d" % r for r in sorted(res)))
    if d["errors"]:
        d["state"] = "error"
        dr.save(d)
        return dr
    d["state"] = "packing"
    dr.save(d)
    for i, part in enumerate(d["parts"]):
        progress("Packing %s" % part["label"], 0.4 + i / max(len(d["parts"]), 1) * 0.5)
        dst = os.path.join(dr.dir, "part%d.blend" % i)
        try:
            blender.pack(bl, part["src"], dst, part["scene"])
        except blender.BlenderError as e:
            d["errors"].append("%s: %s" % (part["label"], e))
            d["state"] = "error"
            dr.save(d)
            return dr
        part["blend"] = os.path.basename(dst)
        part["size"] = os.path.getsize(dst)
        part["sha1"] = sha1(dst)
    d["fps"] = d["parts"][0]["fps"]
    d["total_frames"] = sum(p["frame_end"] - p["frame_start"] + 1 for p in d["parts"])
    d["state"] = "packed"
    first, last = d["parts"][0], d["parts"][-1]
    d["default_tests"] = [key(0, first["frame_start"]), middle_key(d), key(len(d["parts"]) - 1, last["frame_end"])]
    d["default_tests"] = list(dict.fromkeys(d["default_tests"]))
    dr.save(d)
    progress("Checks passed", 1.0)
    return dr


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", os.path.basename(s))]


def middle_key(d):
    total = sum(p["frame_end"] - p["frame_start"] + 1 for p in d["parts"])
    target = total // 2
    for i, p in enumerate(d["parts"]):
        n = p["frame_end"] - p["frame_start"] + 1
        if target < n:
            return key(i, p["frame_start"] + target)
        target -= n
    return key(0, d["parts"][0]["frame_start"])


def global_index(job, k):
    part, f = parse_key(k)
    idx = 0
    for p in job["parts"]:
        if p["idx"] == part:
            return idx + (f - p["frame_start"])
        idx += p["frame_end"] - p["frame_start"] + 1
    return None


def test_render(dr, keys, cfg, progress=lambda msg, frac=None: None, should_abort=lambda: False):
    """Render keys at final quality on THIS machine into drafts/<id>/test/."""
    d = dr.load()
    test_dir = os.path.join(dr.dir, "test")
    os.makedirs(test_dir, exist_ok=True)
    bypart = {}
    for k in keys:
        part, f = parse_key(k)
        bypart.setdefault(part, []).append(f)
    total = len(keys)
    done = [0]
    for part, frames in sorted(bypart.items()):
        p = d["parts"][part]
        blend = os.path.join(dr.dir, p["blend"])
        tmp = os.path.join(config.TMP, "test-" + dr.id)

        def on_frame(f, secs, path, part=part):
            k = key(part, f)
            ok, why = imaging.validate_png(path)
            dd = dr.load()
            if ok:
                dst = os.path.join(test_dir, k + ".png")
                move(path, dst)
                stats = imaging.make_preview(dst, os.path.join(test_dir, k + ".jpg"))
                dd["tests"][k] = {"png": dst, "jpg": os.path.join(test_dir, k + ".jpg"), "secs": round(secs, 2),
                                  "lum": stats["lum"], "w": stats["w"], "h": stats["h"], "ts": time.time()}
            else:
                dd["tests"][k] = {"error": why, "secs": round(secs, 2)}
            dr.save(dd)
            done[0] += 1
            progress("Preview frame %s done (%.0fs)" % (f, secs), done[0] / total)

        progress("Rendering preview: %s, frames %s" % (p["label"], ", ".join(map(str, frames))), done[0] / total)
        res = render.run_frames(cfg["blender_path"], blend, frames, tmp, on_frame, should_abort,
                                scene=p["scene"], log_path=os.path.join(config.LOGS, "test-%s.log" % dr.id),
                                on_gpu=lambda g: _save_gpu(dr, g),
                                opts={"ignore_sequencer": bool(p.get("ignore_sequencer"))})
        if res["status"] == "aborted":
            return False
        if res["status"] == "failed":
            dd = dr.load()
            dd.setdefault("errors", []).append("Preview render failed: " + res["tail"][-600:])
            dr.save(dd)
            return False
    return True


def _save_gpu(dr, g):
    d = dr.load()
    d["gpu"] = g
    dr.save(d)


def make_chunks(parts, size):
    chunks = []
    for p in parts:
        f = p["frame_start"]
        while f <= p["frame_end"]:
            e = min(f + size - 1, p["frame_end"])
            chunks.append({"id": len(chunks), "part": p["idx"], "start": f, "end": e})
            f = e + 1
    return chunks


def publish(dr, kind="render", audio=None, bench_frames=None, progress=lambda m, f=None: None):
    """Copy a packed draft into sync/jobs (job.json written LAST so the PC never sees half a job)."""
    d = dr.load()
    job_id = d["id"] if kind == "render" else d["id"] + "-speedtest-" + time.strftime("%H%M%S")
    jd = job_dir(job_id)
    os.makedirs(jd, exist_ok=True)
    parts = []
    for p in d["parts"]:
        src = os.path.join(dr.dir, p["blend"])
        dst = os.path.join(jd, p["blend"])
        if not (os.path.exists(dst) and os.path.getsize(dst) == p["size"]):
            progress("Preparing %s" % p["label"])
            shutil.copy2(src, dst)
        cache_src = os.path.join(dr.dir, "caches")
        if os.path.isdir(cache_src):
            shutil.copytree(cache_src, os.path.join(jd, "caches"), dirs_exist_ok=True)
        parts.append({k: p[k] for k in ("idx", "label", "blend", "sha1", "size", "scene", "frame_start", "frame_end",
                                         "fps", "resolution", "engine", "samples", "camera")}
                     | {"ignore_sequencer": bool(p.get("ignore_sequencer"))})
    if kind == "bench":
        part, f0 = parse_key(bench_frames[0])
        chunks = [{"id": 0, "part": part, "start": f0, "end": f0 + len(bench_frames) - 1}]
    else:
        chunks = make_chunks(parts, d.get("chunk_size", 10))
    job = {"id": job_id, "name": d["name"], "kind": kind, "created": time.time(), "draft": d["id"],
           "blender_version": d["blender_version"], "parts": parts, "chunks": chunks, "fps": d["fps"],
           "audio": audio, "app": 1}
    write_json(os.path.join(jd, "control.json"), {"state": "running", "ts": time.time()})
    write_json(os.path.join(jd, "job.json"), job)
    return job
