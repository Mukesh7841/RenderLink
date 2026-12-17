"""End-to-end without Syncthing: Mac worker + simulated render devices share folders directly.
usage: RENDERLINK_HOME=... [SIMS=3] [BENCH=1] python tests/e2e_local.py file.blend [file2.blend ...]"""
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
assert os.environ.get("RENDERLINK_HOME"), "set RENDERLINK_HOME to a temp folder"
SIMS = int(os.environ.get("SIMS", 1))
peers = [{"short": "pcsim%d" % i, "name": "Sim PC %d" % i, "connected": True} for i in range(SIMS)]
pcs = [Worker("pc-sim%d" % i, p["name"], config.SYNC_JOBS, os.path.join(config.PEERS, p["short"], "prev"),
              os.path.join(config.PEERS, p["short"], "frames"), config.load, log=log) for i, p in enumerate(peers)]
mac = Worker("mac", "Mac", config.SYNC_JOBS, os.path.join(config.LOCAL_OUT, "prev"), os.path.join(config.LOCAL_OUT, "frames"), config.load, local=True, log=log)
co = Coordinator(config.load, lambda: peers, log=log,
                 on_event=lambda e: print("  EVENT", e["title"], "|", e["msg"]))
for w in pcs + [mac]:
    w.start()
time.sleep(1); co.start()
if os.environ.get("BENCH"):
    p0 = d["parts"][0]
    n = min(10, p0["frame_end"] - p0["frame_start"] + 1)
    job = jobs.publish(dr, "bench", bench_frames=[jobs.key(0, f) for f in range(p0["frame_start"], p0["frame_start"] + n)])
    t0 = time.time()
    while time.time() - t0 < 600:
        s = co.get(job["id"])
        if s and s.get("verdict"):
            print("BENCH", s["ratio"], s["speeds"], "|", s["verdict"]); break
        time.sleep(1)
    else:
        print("BENCH TIMEOUT", co.get(job["id"]))
    sys.exit(0)
job = jobs.publish(dr, "render")
STALL = os.environ.get("STALL")
stalled, saw_stale = False, False
if STALL:   # sim0's heartbeat freezes mid-render (like a stuck file sync); it must keep its work
    import renderlink.coordinator as C
    C.ALIVE_S = 1.5
t0 = time.time(); last = None
while time.time() - t0 < 900:
    s = co.get(job["id"])
    if STALL and not stalled and s and s["workers"].get("pc-sim0", {}).get("frames"):
        pcs[0].hello = lambda force=False: None
        stalled = True
        print("  -- sim0 heartbeat frozen")
    if s:
        w0 = s["workers"].get("pc-sim0", {})
        saw_stale = saw_stale or bool(w0.get("stale"))
        line = (s["state"], s["rendered"], s["arrived"], s["total"],
                {k: "%s%s" % (v["frames"], "*" if v.get("stale") else "") for k, v in s["workers"].items()})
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
print("received:", {k: v.get("received") for k, v in s["workers"].items()})
if STALL:
    print("STALL saw_stale=%s sim0_frames=%s" % (saw_stale, s["workers"]["pc-sim0"]["frames"]))
    assert saw_stale, "frozen device never shown as still rendering"
