"""Mac side brain: hands out chunks, watches frames arrive, first-frame check, warnings, final MP4."""
import os
import threading
import time

from . import blender, config, imaging, jobs, notify, video

LEAD = 2            # chunks queued per worker
ALIVE_S = 60        # heartbeat freshness (workers write one at least every 15 s)
BUSY_GRACE_S = 300  # a connected device that was rendering stays "rendering" this long without news
DEAD_S = 420        # silent but still connected: after this its unfinished chunks go to others
DEAD_OFFLINE_S = 120  # disconnected: its chunks go to others sooner
PAUSED_GIVEUP_S = 120
IDLE_TICK_S = 30    # finished / stopped jobs are re-checked this rarely


class Liveness:
    """When did we last hear from each device, measured on THIS Mac's clock.

    A device's hello.json carries a counter that changes on every write. We note the local time it
    changed, so a PC whose clock is off never looks dead, and file sync hiccups are judged by how
    long we really waited.
    """

    def __init__(self):
        self.seen = {}      # short -> (seq, ts, local_time)

    def age(self, short, hello, path):
        mark = (hello.get("seq"), hello.get("ts"))
        t = now()
        cur = self.seen.get(short)
        if cur is None or cur[0] != mark:
            if cur is None:
                try:
                    t = min(t, os.path.getmtime(path))   # first look: trust the file time, never the future
                except OSError:
                    t = 0 if not hello else t
            self.seen[short] = cur = (mark, t)
        return now() - cur[1]

    @staticmethod
    def judge(age, connected, hello, local=False):
        """-> (alive, stale). stale = alive only because the device is connected and was rendering."""
        if age < ALIVE_S:
            return True, False
        if not local and connected and hello.get("busy") and age < BUSY_GRACE_S:
            return True, True
        return False, False


def now():
    return time.time()


class Coordinator(threading.Thread):
    def __init__(self, get_cfg, get_peers, log=print, on_event=None):
        """get_peers() -> list of {"short","name","connected"} for paired PCs."""
        super().__init__(daemon=True, name="coordinator")
        self.get_cfg = get_cfg
        self.get_peers = get_peers
        self.log = log
        self.on_event = on_event or (lambda e: None)
        self._stop = threading.Event()
        self.lock = threading.RLock()
        self.snapshot = {}          # job_id -> UI dict
        self.assembling = set()
        self.paused_since = {}
        self.live = Liveness()
        self.last_tick = {}

    def stop(self):
        self._stop.set()

    # ---------- state ----------
    def state_path(self, job_id):
        return os.path.join(config.STATE, job_id + ".json")

    def state(self, job_id):
        return jobs.read_json(self.state_path(job_id), None) or {
            "first": None, "rejected": [], "ignored": [], "stolen": [], "samples": [], "video": None,
            "started_at": now(), "done_at": None, "error": None, "events": []}

    def save_state(self, job_id, st):
        jobs.write_json(self.state_path(job_id), st)

    def event(self, job_id, st, kind, title, msg, notify_too=True):
        e = {"id": "%s-%d" % (kind, int(now() * 1000)), "kind": kind, "title": title, "msg": msg, "ts": now(), "job": job_id}
        st["events"].append(e)
        del st["events"][:-50]
        if notify_too:
            notify.send(title, msg)
        self.on_event(e)

    # ---------- workers ----------
    def outboxes(self):
        cfg = self.get_cfg()
        out = [{"id": "mac", "short": "mac", "name": cfg.get("name") or "Mac", "local": True,
                "prev": os.path.join(config.LOCAL_OUT, "prev"), "frames": os.path.join(config.LOCAL_OUT, "frames")}]
        try:
            shorts = sorted(os.listdir(config.PEERS))
        except OSError:
            shorts = []
        names = {p["short"]: p for p in self.get_peers()}
        for s in shorts:
            prev = os.path.join(config.PEERS, s, "prev")
            out.append({"id": None, "short": s, "name": names.get(s, {}).get("name", s), "local": False,
                        "prev": prev, "frames": os.path.join(config.PEERS, s, "frames"),
                        "connected": names.get(s, {}).get("connected", False)})
        return out

    def workers(self, job=None):
        cfg = self.get_cfg()
        res = []
        for ob in self.outboxes():
            hp = os.path.join(ob["prev"], "hello.json")
            hello = jobs.read_json(hp, {}) or {}
            try:
                age = now() - os.path.getmtime(hp)
            except OSError:
                age = 1e9
            if ob["local"]:
                age = age if hello else 1e9
            else:
                age = self.live.age(ob["short"], hello, hp)
            w = dict(ob)
            w["id"] = hello.get("worker_id") or ("mac" if ob["local"] else None)
            w["hello"] = hello
            if hello.get("name") and not ob["local"]:
                w["name"] = hello["name"]          # the PC's own (current) name
            w["age"] = age
            w["alive"], w["stale"] = Liveness.judge(age, ob.get("connected"), hello, ob["local"])
            w["paused"] = bool(hello.get("paused"))
            vok = True
            if job and hello.get("blender"):
                vok = blender.major_minor(hello["blender"]) == blender.major_minor(job["blender_version"])
            w["version_ok"] = vok
            w["usable"] = bool(w["id"]) and w["alive"] and not w["paused"] and vok and bool(hello.get("blender_ok"))
            if ob["local"] and not cfg.get("mac_renders", True):
                w["usable"] = False
                w["disabled"] = True
            if w["paused"]:
                self.paused_since.setdefault(w["short"], now())
            else:
                self.paused_since.pop(w["short"], None)
            res.append(w)
        return res

    # ---------- main loop ----------
    def run(self):
        while not self._stop.is_set():
            busy = False
            try:
                for job in jobs.list_jobs():
                    jid = job["id"]
                    cstate = jobs.control(jid).get("state", "running")
                    active = cstate == "running" or jid in self.assembling
                    busy = busy or active
                    snap = self.snapshot.get(jid)
                    settled = snap and snap.get("state") == cstate and not snap.get("assembling")
                    if not active and settled and now() - self.last_tick.get(jid, 0) < IDLE_TICK_S:
                        continue        # finished jobs: nothing changes, don't re-read their frames every second
                    self.last_tick[jid] = now()
                    self.tick(job)
            except Exception as e:
                import traceback
                self.log("coordinator error: %s\n%s" % (e, traceback.format_exc()))
            self._stop.wait(1.5 if busy else 4)

    def tick(self, job):
        jid = job["id"]
        ctl = jobs.control(jid)
        st = self.state(jid)
        workers = self.workers(job)
        rejected = {tuple(x) for x in st["rejected"]}
        keys = jobs.all_frame_keys(job)
        keyset = set(keys)

        # what exists where
        rendered, pngs, statuses, jpgs = set(), {}, {}, {}
        for w in workers:
            wid = w["id"] or w["short"]
            fdir = os.path.join(w["frames"], jid)
            pdir = os.path.join(w["prev"], jid)
            for k in jobs.list_keys(pdir, ".jpg"):
                if (wid, k) in rejected or k not in keyset:
                    continue
                rendered.add(k)
                jpgs.setdefault(k, []).append((wid, os.path.join(pdir, k + ".jpg")))
            for k in jobs.list_keys(fdir, ".png"):
                if (wid, k) in rejected or k not in keyset:
                    continue
                rendered.add(k)
                pngs.setdefault(k, []).append((wid, os.path.join(fdir, k + ".png")))
            s = jobs.read_json(os.path.join(pdir, "status.json"))
            if s:
                statuses[wid] = s

        chunk_done = {c["id"]: all(k in rendered for k in jobs.chunk_keys(c)) for c in job["chunks"]}

        if job["kind"] == "bench":
            self.bench_tick(job, ctl, st, workers, statuses)
            return

        if ctl.get("state") == "running":
            self.assign(job, st, workers, chunk_done, rendered)

        # first frame
        if not st["first"] and rendered:
            self.first_frame(job, st, workers, jpgs)

        # validate arrived PNGs -> usable set
        arrived = {}
        bad = []
        for k, lst in pngs.items():
            good = []
            for wid, pth in lst:
                ok, why = imaging.validate_png(pth)
                if ok:
                    good.append((os.path.getmtime(pth), wid, pth))
                elif wid == "mac":
                    bad.append((wid, k, why))
            if good:
                arrived[k] = max(good)[2]
        for wid, k, why in bad:
            if [wid, k] not in st["rejected"]:
                st["rejected"].append([wid, k])
                self.log("frame %s is damaged (%s), re-rendering" % (k, why))

        # progress samples for ETA
        n_r = len(rendered)
        st["samples"].append([now(), n_r])
        st["samples"] = [s for s in st["samples"] if now() - s[0] < 900][-400:]
        eta = None
        if len(st["samples"]) > 3:
            t0, n0 = st["samples"][0]
            if n_r > n0 and now() - t0 > 20:
                rate = (n_r - n0) / (now() - t0)
                eta = (len(keys) - n_r) / rate

        # outliers (black frames etc.)
        lums = {}
        for s in statuses.values():
            for k, v in s.get("frames", {}).items():
                lums[k] = v.get("lum")
        series = [(k, lums.get(k)) for k in keys if k in lums]
        warns = [{"key": k, "lum": l, "med": m, "reason": r, "jpg": (jpgs.get(k) or [[None, None]])[-1][1]}
                 for k, l, m, r in imaging.outliers(series) if k not in st["ignored"]]

        # errors reported by workers
        werrs = []
        for wid, s in statuses.items():
            last_ok = max([v.get("ts", 0) for v in s.get("frames", {}).values()] or [0])
            for e in s.get("errors", [])[-3:]:
                if now() - e["ts"] < 600 and e["ts"] > last_ok:   # hide once frames flow again
                    werrs.append({"worker": wid, "msg": e["msg"], "ts": e["ts"]})

        newest = {}
        for k, lst in jpgs.items():
            for wid, p in lst:
                try:
                    m = os.path.getmtime(p)
                except OSError:
                    continue
                if k not in newest or m < newest[k][0]:   # first copy that arrived
                    newest[k] = (m, k, wid, p)
        recent = sorted(newest.values(), reverse=True)[:14]

        # completion
        state = ctl.get("state", "running")
        complete = all(k in arrived for k in keys)
        if complete and state == "running" and jid not in self.assembling and not st.get("video_ok_for") == len(arrived):
            self.assembling.add(jid)
            threading.Thread(target=self.assemble, args=(job, [arrived[k] for k in keys]), daemon=True).start()

        per_worker = {}
        for w in workers:
            wid = w["id"] or w["short"]
            s = statuses.get(wid, {})
            fr = s.get("frames", {})
            secs = [v["secs"] for v in fr.values()][-20:]
            got = sum(1 for lst in pngs.values() if any(x[0] == wid for x in lst))
            per_worker[wid] = {"name": w["name"], "frames": max(len(fr), got), "received": got,
                               "avg": round(sum(secs) / len(secs), 1) if secs else None,
                               "alive": w["alive"], "stale": w.get("stale"), "age": round(min(w["age"], 1e6)),
                               "connected": True if w["local"] else bool(w.get("connected")),
                               "usable": w["usable"], "paused": w["paused"],
                               "current": (w["hello"] or {}).get("current"), "local": w["local"],
                               "version_ok": w["version_ok"], "gpu": (w["hello"] or {}).get("gpu")}

        # frame map: one cell per chunk, coloured by who renders it
        owner = {}
        try:
            for n in os.listdir(os.path.join(jobs.job_dir(jid), "assign")):
                if n.endswith(".json"):
                    for cid in self.read_assign(jid, n[:-5]).get("chunks", []):
                        owner[cid] = n[:-5]
        except OSError:
            pass
        who_rendered = {}
        for k, lst in jpgs.items():
            who_rendered[k] = lst[0][0]
        cmap = []
        for c in job["chunks"]:
            ck = jobs.chunk_keys(c)
            done_n = sum(1 for k in ck if k in rendered)
            by = owner.get(c["id"])
            if by is None and done_n:
                by = who_rendered.get(next((k for k in ck if k in who_rendered), None))
            cmap.append([c["part"], c["start"], c["end"], done_n, len(ck), by])

        with self.lock:
            self.snapshot[jid] = {
                "id": jid, "name": job["name"], "kind": job["kind"], "state": state, "total": len(keys),
                "rendered": n_r, "arrived": len(arrived), "eta": eta, "first": st["first"], "warnings": warns[:30],
                "errors": werrs[-6:], "recent": [{"key": k, "worker": wid, "jpg": p, "frame": jobs.parse_key(k)[1]}
                                                 for _, k, wid, p in recent],
                "workers": per_worker, "video": st.get("video"), "assembling": jid in self.assembling,
                "error": st.get("error"), "started_at": st.get("started_at"), "done_at": st.get("done_at"),
                "created": job["created"], "events": st["events"][-10:], "fps": job["fps"],
                "parts": [{"label": p["label"], "start": p["frame_start"], "end": p["frame_end"]} for p in job["parts"]],
                "chunks_total": len(job["chunks"]), "chunks_done": sum(chunk_done.values()),
                "chunk_map": cmap, "resolution": job["parts"][0].get("resolution"),
                "samples_hint": {p["label"]: [p.get("engine"), p.get("samples")] for p in job["parts"]},
            }
        self.save_state(jid, st)

    # ---------- assignment ----------
    def read_assign(self, jid, wid):
        return jobs.read_json(os.path.join(jobs.job_dir(jid), "assign", wid + ".json"), None) or {"chunks": [], "extra": []}

    def write_assign(self, jid, wid, a):
        a["ts"] = now()
        jobs.write_json(os.path.join(jobs.job_dir(jid), "assign", wid + ".json"), a)

    def assign(self, job, st, workers, chunk_done, rendered):
        jid = job["id"]
        assigns = {}
        try:
            for n in os.listdir(os.path.join(jobs.job_dir(jid), "assign")):
                if n.endswith(".json"):
                    assigns[n[:-5]] = self.read_assign(jid, n[:-5])
        except OSError:
            pass
        byw = {w["id"]: w for w in workers if w["id"]}
        # release chunks held by dead / long-paused workers
        for wid, a in assigns.items():
            w = byw.get(wid)
            dead = (w is None or w["age"] > DEAD_S or (not w["local"] and not w.get("connected") and w["age"] > DEAD_OFFLINE_S)
                    or not w["version_ok"] or
                    (w["paused"] and now() - self.paused_since.get(w["short"], now()) > PAUSED_GIVEUP_S) or
                    w.get("disabled"))
            if dead:
                keep = [c for c in a["chunks"] if chunk_done.get(c)]
                if keep != a["chunks"]:
                    a["chunks"] = keep
                    self.write_assign(jid, wid, a)
                    self.log("%s stopped responding; its chunks were reassigned" % wid)
        held = set()
        for a in assigns.values():
            held.update(a["chunks"])
        free = [c["id"] for c in job["chunks"] if not chunk_done[c["id"]] and c["id"] not in held]
        usable = [w for w in workers if w["usable"]]
        usable.sort(key=lambda w: (w["local"],))           # friend's PC first -> it gets frame 1
        for w in usable:
            wid = w["id"]
            a = assigns.get(wid) or {"chunks": [], "extra": []}
            pending = [c for c in a["chunks"] if not chunk_done.get(c)]
            changed = False
            while len(pending) < LEAD and free:
                cid = free.pop(0)
                a["chunks"].append(cid)
                pending.append(cid)
                changed = True
            # tail: any idle device and nothing free -> take the back half of someone else's unfinished chunk
            if not pending and not free and not [e for e in a.get("extra", []) if
                                                                 any(jobs.key(e["part"], f) not in rendered for f in e["frames"])]:
                for ow, oa in assigns.items():
                    if ow == wid:
                        continue
                    for cid in oa["chunks"]:
                        if chunk_done.get(cid) or cid in st["stolen"]:
                            continue
                        c = job["chunks"][cid]
                        left = [f for f in range(c["start"], c["end"] + 1) if jobs.key(c["part"], f) not in rendered]
                        if len(left) >= 4:
                            take = left[len(left) // 2:]
                            a.setdefault("extra", []).append({"part": c["part"], "frames": take})
                            st["stolen"].append(cid)
                            changed = True
                            break
                    if changed:
                        break
            if changed:
                assigns[wid] = a
                self.write_assign(jid, wid, a)

    # ---------- first frame ----------
    def first_frame(self, job, st, workers, jpgs):
        jid = job["id"]
        remote = [(k, wid, p) for k, lst in jpgs.items() for wid, p in lst if wid != "mac"]
        anyone = [(k, wid, p) for k, lst in jpgs.items() for wid, p in lst]
        has_remote = any(not w["local"] and w["usable"] for w in workers)
        pick = remote or (anyone if not has_remote else [])
        if not pick:
            return
        pick.sort(key=lambda x: os.path.getmtime(x[2]))
        k, wid, p = pick[0]
        dr = jobs.Draft(job.get("draft", ""))
        tests = dr.load().get("tests", {}) if job.get("draft") else {}
        test_k = k if k in tests else None
        if not test_k:
            part = jobs.parse_key(k)[0]
            same = [t for t in tests if jobs.parse_key(t)[0] == part and "jpg" in tests[t]]
            if same:
                test_k = min(same, key=lambda t: abs(jobs.parse_key(t)[1] - jobs.parse_key(k)[1]))
        diff, verdict = (None, None)
        test_jpg = tests.get(test_k, {}).get("jpg") if test_k else None
        if test_jpg and test_k == k:
            diff, verdict = imaging.compare(test_jpg, p)
        elif test_jpg:
            verdict = "Compared with frame %d" % jobs.parse_key(test_k)[1]
        who = (next((w["name"] for w in workers if w["id"] == wid), "Render PC")) if wid != "mac" else "Mac"
        st["first"] = {"key": k, "frame": jobs.parse_key(k)[1], "worker": wid, "jpg": p, "test_key": test_k,
                       "test_jpg": test_jpg, "diff": diff, "verdict": verdict, "ts": now()}
        msg = "%s delivered frame %d." % (who, jobs.parse_key(k)[1])
        if verdict:
            msg += " Match with preview: %s" % verdict
        self.event(jid, st, "started", "First frame is in", msg)

    # ---------- final video ----------
    def assemble(self, job, sources):
        jid = job["id"]
        st = self.state(jid)
        try:
            cfg = self.get_cfg()
            base = os.path.join(cfg.get("output_dir") or os.path.join(config.HOME, "output"), jobs.slug(job["name"]) + "-" + jid[:15])
            fdir = os.path.join(base, "frames")
            digits = video.build_frames_folder(sources, fdir)
            mp4 = os.path.join(base, jobs.slug(job["name"]) + ".mp4")
            ctl = jobs.control(jid)
            audio = ctl.get("audio") or job.get("audio")
            video.make_mp4(fdir, digits, job["fps"], mp4, audio=audio, crf=cfg.get("crf", 16),
                           log_path=os.path.join(config.LOGS, "ffmpeg-%s.log" % jid))
            st = self.state(jid)
            st["video"] = {"mp4": mp4, "frames": fdir, "dir": base, "size": os.path.getsize(mp4), "ts": now(),
                           "audio": audio}
            st["video_ok_for"] = len(sources)
            st["done_at"] = now()
            st["error"] = None
            jobs.set_control(jid, state="done")
            self.event(jid, st, "ready", "Video ready", "%s is done: %d frames encoded to MP4." % (job["name"], len(sources)))
        except Exception as e:
            st = self.state(jid)
            st["error"] = "Encoding failed: %s" % e
            self.event(jid, st, "error", "Encoding failed", str(e)[:200])
        finally:
            self.save_state(jid, st)
            self.assembling.discard(jid)

    # ---------- speed test ----------
    def bench_tick(self, job, ctl, st, workers, statuses):
        jid = job["id"]
        c = job["chunks"][0]
        if ctl.get("state") == "running":
            for w in workers:
                if w["usable"] or (w["local"] and w["alive"]):
                    a = self.read_assign(jid, w["id"])
                    if 0 not in a["chunks"]:
                        a["chunks"] = [0]
                        self.write_assign(jid, w["id"], a)
        res = {}
        n = c["end"] - c["start"] + 1
        for wid, s in statuses.items():
            fr = s.get("frames", {})
            secs = [v["secs"] for v in fr.values()]
            res[wid] = {"frames": len(fr), "of": n, "avg": round(sum(secs) / len(secs), 2) if secs else None,
                        "name": next((w["name"] for w in workers if (w["id"] or w["short"]) == wid), wid),
                        "errors": [e["msg"] for e in s.get("errors", [])[-2:]]}
        mac = res.get("mac", {})
        remote = {k: r for k, r in res.items() if k != "mac"}
        done = {k: r for k, r in remote.items() if r.get("avg") and r["frames"] == n}
        waiting = [k for k, r in remote.items() if k not in done and not r.get("errors")]
        verdict = None
        if mac.get("avg") and mac["frames"] == n and done and not waiting:
            speeds = {k: round(mac["avg"] / r["avg"], 2) for k, r in done.items()}
            ratio = sum(speeds.values())          # all render devices together, in "Macs"
            combined = ratio + 1
            who = "The render PC is" if len(done) == 1 else "Your %d render devices together are" % len(done)
            if ratio >= 3.5:
                verdict = "%s %.1fx faster than the Mac. That hits the 1-hour target on its own." % (who, ratio)
            elif combined >= 3.5 or ratio >= 2.5:
                verdict = "%s %.1fx faster than the Mac. With the Mac helping, you get close to the 1-hour target." % (who, ratio)
            else:
                verdict = "%s only %.1fx faster than the Mac. The 1-hour target is unlikely; link another device." % (who, ratio)
            if ctl.get("state") == "running":
                jobs.set_control(jid, state="done")
                self.event(jid, st, "bench", "Speed test finished", verdict)
            st["bench"] = {"ratio": round(ratio, 2), "speeds": speeds, "verdict": verdict}
            self.save_state(jid, st)
        with self.lock:
            self.snapshot[jid] = {"id": jid, "name": job["name"], "kind": "bench", "state": ctl.get("state"),
                                  "results": res, "frames": c["end"] - c["start"] + 1, "ratio": (st.get("bench") or {}).get("ratio"), "speeds": (st.get("bench") or {}).get("speeds") or {}, "verdict": verdict or (st.get("bench") or {}).get("verdict"),
                                  "created": job["created"]}

    # ---------- user actions ----------
    def redo(self, job_id, keys):
        """Re-render frames on the Mac. Old Mac copies are moved to rejected/, never deleted."""
        job = jobs.read_json(os.path.join(jobs.job_dir(job_id), "job.json"))
        st = self.state(job_id)
        bypart = {}
        for k in keys:
            part, f = jobs.parse_key(k)
            bypart.setdefault(part, []).append(f)
            for w in self.workers(job):
                wid = w["id"] or w["short"]
                p = os.path.join(w["frames"], job_id, k + ".png")
                if os.path.exists(p):
                    if w["local"]:
                        jobs.move(p, os.path.join(config.LOCAL_OUT, "rejected", job_id, "%s-%d.png" % (k, now())))
                        jp = os.path.join(w["prev"], job_id, k + ".jpg")
                        if os.path.exists(jp):
                            jobs.move(jp, os.path.join(config.LOCAL_OUT, "rejected", job_id, "%s-%d.jpg" % (k, now())))
                    elif [wid, k] not in st["rejected"]:
                        st["rejected"].append([wid, k])
            if k in st["ignored"]:
                st["ignored"].remove(k)
        a = self.read_assign(job_id, "mac")
        for part, frames in bypart.items():
            a.setdefault("extra", []).append({"part": part, "frames": sorted(frames)})
        self.write_assign(job_id, "mac", a)
        st.pop("video_ok_for", None)
        self.save_state(job_id, st)
        jobs.set_control(job_id, state="running")

    def ignore(self, job_id, keys):
        st = self.state(job_id)
        for k in keys:
            if k not in st["ignored"]:
                st["ignored"].append(k)
        self.save_state(job_id, st)

    def get(self, job_id):
        with self.lock:
            return dict(self.snapshot.get(job_id) or {})

    def all(self):
        with self.lock:
            return {k: dict(v) for k, v in self.snapshot.items()}
