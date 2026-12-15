"""Runs one Blender process over a list of frames and reports each finished frame."""
import os
import queue
import threading
import time

from . import blender


def run_frames(blender_path, blend, frames, tmpdir, on_frame, should_abort=lambda: False,
               scene=None, log_path=None, on_gpu=None, backend=None, opts=None):
    """Returns dict(status='done'|'aborted'|'failed', code, tail, gpu)."""
    os.makedirs(tmpdir, exist_ok=True)
    proc, af = blender.start_render(blender_path, blend, frames, tmpdir, scene=scene, backend=backend, opts=opts)
    q = queue.Queue()
    tail = []
    gpu = {}

    def reader():
        logf = open(log_path, "a", encoding="utf-8") if log_path else None
        try:
            for line in proc.stdout:
                if logf:
                    logf.write(line)
                q.put(line.rstrip("\n"))
        finally:
            if logf:
                logf.close()
            q.put(None)

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    status = None
    batch_done = False
    try:
        while True:
            if should_abort():
                blender.kill(proc)
                status = "aborted"
                break
            try:
                line = q.get(timeout=0.5)
            except queue.Empty:
                continue
            if line is None:
                break
            tail.append(line)
            del tail[:-40]
            if line.startswith("RL_BATCH_DONE"):
                batch_done = True
            elif line.startswith("RL_FRAME "):
                _, f, secs, path = line.split(" ", 3)
                on_frame(int(f), float(secs), path)
            elif "RL_JSON_BEGIN" in line:
                res = blender.parse_json(line)
                if res and "gpu" in res[0]:
                    gpu.update(res[0]["gpu"])
                    if on_gpu:
                        on_gpu(gpu)
        code = proc.wait()
        if status is None:
            status = "done" if code == 0 and batch_done else "failed"
    finally:
        blender.kill(proc)
        try:
            os.remove(af)
        except OSError:
            pass
    return {"status": status, "code": proc.returncode, "tail": "\n".join(tail[-15:]), "gpu": gpu}
