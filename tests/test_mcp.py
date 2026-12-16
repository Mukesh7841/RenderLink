"""MCP server smoke test against a scratch engine (never the real ~/RenderLink).
usage: python tests/test_mcp.py            (protocol checks)
       FULL=1 python tests/test_mcp.py     (+ real import / preview / render through MCP, needs Blender)"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
home = tempfile.mkdtemp(prefix="rl-mcp-")
PORT = "47961"
with open(os.path.join(home, "config.json"), "w") as f:
    json.dump({"st_port": 48961, "chunk_size": 6}, f)
env = dict(os.environ, RENDERLINK_HOME=home, RL_UI_PORT=PORT, RL_NO_UPDATE="1")

srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "launch.py"), "mcp"], cwd=ROOT, env=env,
                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
nid = 0


def rpc(method, params=None, notify=False):
    global nid
    msg = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        msg["params"] = params
    if not notify:
        nid += 1
        msg["id"] = nid
    srv.stdin.write(json.dumps(msg) + "\n")
    srv.stdin.flush()
    if notify:
        return None
    line = srv.stdout.readline()
    assert line, "server closed stdout; stderr:\n" + srv.stderr.read()
    r = json.loads(line)
    assert r.get("id") == nid, r
    return r


def tool(name, **args):
    r = rpc("tools/call", {"name": name, "arguments": args})
    res = r["result"]
    return res.get("isError", False), res["content"][0]["text"]


try:
    r = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    assert r["result"]["protocolVersion"] == "2025-06-18"
    assert r["result"]["serverInfo"]["name"] == "renderlink"
    rpc("notifications/initialized", notify=True)
    srv.stdin.write("this is not json\n"); srv.stdin.flush()          # must be ignored
    names = {t["name"] for t in rpc("tools/list")["result"]["tools"]}
    want = {"status", "import_blend", "preview", "start_render", "stop_render", "resume_render", "speed_test",
            "wait", "redo_frames", "open_app"}
    assert want <= names, names
    assert not names & {"allow", "deny", "remove_peer"}
    err, txt = tool("status")                                           # starts the engine if needed
    assert not err and "Devices" in txt, txt
    err, txt = tool("no_such_tool")
    assert err and "Unknown tool" in txt, txt
    err, txt = tool("import_blend", path="/nope/missing.blend")
    assert err and "not found" in txt.lower(), txt
    err, txt = tool("import_blend", path=os.path.join(ROOT, "README.md"))
    assert err and ".blend" in txt, txt
    print("protocol checks OK")

    if os.environ.get("FULL"):
        err, txt = tool("import_blend", path=os.path.join(ROOT, "tests", "monkey.blend"))
        assert not err, txt
        err, txt = tool("wait", seconds=300, until="preview")
        assert not err and "Preview ready" in txt, txt
        err, txt = tool("start_render")                                 # no device linked -> asks to confirm
        assert "force=true" in txt, txt
        err, txt = tool("start_render", force=True)
        assert not err, txt
        err, txt = tool("wait", seconds=600, until="video")
        assert not err and ".mp4" in txt, txt
        mp4 = [w for w in txt.split() if w.endswith(".mp4")][0]
        assert os.path.isfile(mp4), mp4
        print("full render through MCP OK:", mp4)
    print("ALL OK")
finally:
    srv.stdin.close()
    srv.wait(5)
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%s/api/quit" % PORT, data=b"{}"), timeout=3)
    except Exception:
        pass
