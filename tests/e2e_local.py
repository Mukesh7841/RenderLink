"""End-to-end without Syncthing: Mac worker + simulated PC worker share folders directly.
usage: RENDERLINK_HOME=... python tests/e2e_local.py file.blend [file2.blend ...]"""
import os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from renderlink import config, jobs
from renderlink.worker import Worker
from renderlink.coordinator import Coordinator

cfg = config.init("mac")
config.update(chunk_size=int(os.environ.get("CHUNK", 6)))
files = sys.argv[1:]
log = lambda m: print("   LOG", m)
dr = jobs.create_draft(files, config.load(), lambda m, f=None: print("  >", m))
d = dr.load(); assert d["state"] == "packed", d["errors"]
assert jobs.test_render(dr, d["default_tests"], config.load())
print("tests:", {k: v.get("secs") for k, v in dr.load()["tests"].items()}, "gpu", dr.load().get("gpu"))
sim = os.path.join(config.PEERS, "pcsim")
pc = Worker("pc-sim", "Sim PC", config.SYNC_JOBS, os.path.join(sim, "prev"), os.path.join(sim, "frames"), config.load, log=log)
mac = Worker("mac", "Mac", config.SYNC_JOBS, os.path.join(config.LOCAL_OUT, "prev"), os.path.join(config.LOCAL_OUT, "frames"), config.load, local=True, log=log)
co = Coordinator(config.load, lambda: [{"short": "pcsim", "name": "Sim PC", "connected": True}], log=log,
                 on_event=lambda e: print("  EVENT", e["title"], "|", e["msg"]))
pc.start(); mac.start(); time.sleep(1); co.start()
job = jobs.publish(dr, "render")
t0 = time.time(); last = None
while time.time() - t0 < 900:
    s = co.get(job["id"])
    if s:
        line = (s["state"], s["rendered"], s["arrived"], s["total"], {k: v["frames"] for k, v in s["workers"].items()})
        if line != last:
            print(" ", line); last = line
        if s.get("video") and s["state"] == "done":
            print("VIDEO", s["video"]); break
        if s.get("error"):
            print("ERROR", s["error"]); break
    time.sleep(1)
s = co.get(job["id"])
print("first:", json.dumps(s.get("first"))[:300])
print("warnings:", s.get("warnings"), "errors:", s.get("errors"))
print("took %.1fs" % (time.time() - t0))
