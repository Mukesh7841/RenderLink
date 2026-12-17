"""Worker: renders the chunks assigned to it, one PNG per frame, resumable.

Reads : jobs_dir/<job>/job.json, control.json, assign/<worker_id>.json
Writes: outbox prev/hello.json, prev/<job>/status.json, prev/<job>/<key>.jpg, frames/<job>/<key>.png
It never deletes a frame and never touches anything outside its own folders.
"""
import os
import threading
import time

from . import __version__
from . import blender, config, imaging, jobs, render

HEARTBEAT = 15      # keep-alive write when nothing changed
MIN_GAP = 3         # never rewrite hello.json faster than this (file sync trips over files that change mid-transfer)


class Worker(threading.Thread):
    def __init__(self, worker_id, name, jobs_dir, prev_root, frames_root, get_cfg, local=False, log=print):
        super().__init__(daemon=True, name="worker-" + worker_id)
        self.worker_id = worker_id
        self.name_ = name
        self.jobs_dir = jobs_dir
        self.prev_root = prev_root
        self.frames_root = frames_root
        self.get_cfg = get_cfg
        self.local = local
        self.log = log
        self.paused = False
        self.enabled = True
        self._stop = threading.Event()
        self.current = None          # {"job","frames","part","started","frame"}
        self.last_error = None
        self.gpu = {}
        self.retries = {}
        self.fail_streak = {}
        self.sha_ok = {}
        self.seq = 0
        self.statuses = {}
        self.last_frame = None
        self._last_hello = 0
        self._last_body = None
        self.total_rendered = 0

    # ----- public controls -----
    def stop(self):
        self._stop.set()

    def stop_for_update(self, wait=25):
        """Stop the loop and any running Blender (it is killed via should_abort); wait for it to exit."""
        self._stop.set()
        t0 = time.time()
        while self.current and self.current.get("frame") is not None and time.time() - t0 < wait:
            time.sleep(0.3)

    def set_paused(self, v):
        self.paused = bool(v)
        self.hello(force=True)

    # ----- heartbeat -----
    def hello(self, force=False):
        t = time.time()
        if not force and t - self._last_hello < MIN_GAP:
            return
        cfg = self.get_cfg()
        bv = blender.version(cfg.get("blender_path"))
        body = {
            "worker_id": self.worker_id, "name": self.name_, "os": config.os_label(), "blender": bv,
            "blender_ok": bool(bv), "gpu": dict(self.gpu or {}), "paused": self.paused, "enabled": self.enabled,
            "busy": bool(self.current), "current": dict(self.current) if self.current else None, "error": self.last_error,
            "rendered": self.total_rendered, "app": __version__,
        }
        if not force and body == self._last_body and t - self._last_hello < HEARTBEAT:
            return          # nothing new: skip the write, the file sync stays quiet
        self._last_hello = t
        self._last_body = body
        self.seq += 1
        jobs.write_json(os.path.join(self.prev_root, "hello.json"), dict(body, seq=self.seq, ts=t))

    def status_path(self, job_id):
        return os.path.join(self.prev_root, job_id, "status.json")

    def status(self, job_id):
        if job_id not in self.statuses:
            self.statuses[job_id] = jobs.read_json(self.status_path(job_id), None) or {
                "worker_id": self.worker_id, "job": job_id, "frames": {}, "errors": []}
        return self.statuses[job_id]

    def save_status(self, job_id):
        st = self.status(job_id)
        st["ts"] = time.time()
        st["current"] = self.current
        jobs.write_json(self.status_path(job_id), st)

    def job_error(self, job_id, msg):
        st = self.status(job_id)
        if not st["errors"] or st["errors"][-1].get("msg") != msg:
            st["errors"].append({"ts": time.time(), "msg": msg})
            del st["errors"][:-20]
            self.save_status(job_id)
        self.last_error = msg

    # ----- main loop -----
    def run(self):
        while not self._stop.is_set():
            try:
                self.hello()
                if self.paused or not self.enabled:
                    self._stop.wait(2)
                    continue
                work = self.find_work()
                if not work:
                    self._stop.wait(3)
                    continue
                self.do_batch(*work)
            except Exception as e:  # keep the worker alive whatever happens
                self.last_error = "Worker error: %s" % e
                self.log(self.last_error)
                time.sleep(5)

    def assigned_frames(self, job):
        a = jobs.read_json(os.path.join(self.jobs_dir, job["id"], "assign", self.worker_id + ".json"), {}) or {}
        byid = {c["id"]: c for c in job["chunks"]}
        out = []
        for cid in a.get("chunks", []):
            c = byid.get(cid)
            if c:
                out += [(c["part"], f) for f in range(c["start"], c["end"] + 1)]
        for ex in a.get("extra", []):
            out += [(ex["part"], f) for f in ex["frames"]]
        seen, uniq = set(), []
        for x in out:
            if x not in seen:
                seen.add(x)
                uniq.append(x)
        return uniq

    def blend_ready(self, job, part):
        p = next(pp for pp in job["parts"] if pp["idx"] == part)
        path = os.path.join(self.jobs_dir, job["id"], p["blend"])
        try:
            st = os.stat(path)
        except OSError:
            return None, "Receiving scene file"
        if st.st_size != p["size"]:
            return None, "Receiving scene file (%d%%)" % (100 * st.st_size / max(p["size"], 1))
        k = (path, st.st_size, st.st_mtime)
        if k not in self.sha_ok:
            self.sha_ok[k] = jobs.sha1(path) == p["sha1"]
        if not self.sha_ok[k]:
            return None, "Scene file did not verify; receiving it again"
        return path, None

    def find_work(self):
        cfg = self.get_cfg()
        myver = blender.version(cfg.get("blender_path"))
        for job in jobs.list_jobs_in(self.jobs_dir):
            ctl = jobs.read_json(os.path.join(self.jobs_dir, job["id"], "control.json"), {}) or {}
            if ctl.get("state") not in ("running",):
                continue
            wanted = self.assigned_frames(job)
            if not wanted:
                continue
            if not myver:
                self.job_error(job["id"], "Blender is not installed on this PC.")
                continue
            if blender.major_minor(myver) != blender.major_minor(job["blender_version"]):
                self.job_error(job["id"], "Blender version mismatch: the job needs %s, this PC has %s. Install the same version."
                               % (job["blender_version"], myver))
                continue
            done = jobs.list_keys(os.path.join(self.frames_root, job["id"]), ".png")
            pending = [(p, f) for p, f in wanted if jobs.key(p, f) not in done
                       and self.retries.get((job["id"], p, f), 0) < 3]
            if not pending:
                continue
            part = pending[0][0]
            blend, why = self.blend_ready(job, part)
            if not blend:
                self.current = {"job": job["id"], "waiting": why}
                self.hello()
                continue
            frames = [f for p, f in pending if p == part][:40]
            return job, part, blend, frames
        self.current = None
        return None

    def assignment_still_has(self, job, part, f):
        return (part, f) in set(self.assigned_frames(job))

    def do_batch(self, job, part, blend, frames):
        job_id = job["id"]
        p = next(pp for pp in job["parts"] if pp["idx"] == part)
        tmp = os.path.join(config.TMP, "%s-%s" % (self.worker_id, job_id))
        os.makedirs(tmp, exist_ok=True)
        self.current = {"job": job_id, "name": job["name"], "part": part, "frames": [frames[0], frames[-1]],
                        "frame": frames[0], "started": time.time()}
        self.last_error = None
        self.hello(force=True)
        self.save_status(job_id)
        last_check = [0]
        cfg = self.get_cfg()

        def should_abort():
            if self._stop.is_set() or self.paused or not self.enabled:
                return True
            if time.time() - last_check[0] > 2:
                last_check[0] = time.time()
                self.hello()
                ctl = jobs.read_json(os.path.join(self.jobs_dir, job_id, "control.json"), {}) or {}
                if ctl.get("state") != "running":
                    return True
                cur = self.current.get("frame") if self.current else None
                if cur is not None and not self.assignment_still_has(job, part, cur):
                    return True
            return False

        def on_frame(f, secs, path):
            k = jobs.key(part, f)
            ok, why = imaging.validate_png(path)
            if not ok:
                rk = (job_id, part, f)
                self.retries[rk] = self.retries.get(rk, 0) + 1
                self.job_error(job_id, "Frame %d came out damaged (%s); rendering it again." % (f, why))
                return
            jpg = os.path.join(self.prev_root, job_id, k + ".jpg")
            stats = imaging.make_preview(path, jpg)            # small JPG first...
            jobs.move(path, os.path.join(self.frames_root, job_id, k + ".png"))  # ...real PNG behind it
            st = self.status(job_id)
            st["frames"][k] = {"secs": round(secs, 2), "lum": stats["lum"], "ts": time.time()}
            self.total_rendered += 1
            self.last_frame = {"job": job_id, "key": k, "secs": secs}
            nxt = [x for x in frames if x > f]
            if self.current:
                self.current["frame"] = nxt[0] if nxt else f
            self.save_status(job_id)
            self.hello()

        self.log("[%s] render %s part %d frames %d-%d" % (self.worker_id, job["name"], part, frames[0], frames[-1]))
        res = render.run_frames(cfg["blender_path"], blend, frames, tmp, on_frame, should_abort, scene=p["scene"],
                                log_path=os.path.join(config.LOGS, "render-%s.log" % job_id),
                                on_gpu=self._on_gpu, opts={"ignore_sequencer": bool(p.get("ignore_sequencer"))})
        self.current = None
        if res["status"] == "failed":
            key_ = (job_id, part)
            self.fail_streak[key_] = self.fail_streak.get(key_, 0) + 1
            # a crash mid-frame: the first unfinished frame gets a retry count
            done = jobs.list_keys(os.path.join(self.frames_root, job_id), ".png")
            for f in frames:
                if jobs.key(part, f) not in done:
                    rk = (job_id, part, f)
                    self.retries[rk] = self.retries.get(rk, 0) + 1
                    break
            self.job_error(job_id, "Blender stopped (exit code %s). Resuming from the last finished frame.\n%s"
                           % (res["code"], res["tail"][-500:]))
            time.sleep(min(60, 5 * self.fail_streak[key_]))
        else:
            self.fail_streak.pop((job_id, part), None)
        self.save_status(job_id)
        self.hello(force=True)

    def _on_gpu(self, g):
        self.gpu = g
        self.hello(force=True)
