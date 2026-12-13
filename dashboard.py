#!/usr/bin/env python3
"""Dashboard and cluster orchestration entry point (port 9000).

- Manages three node.py child processes (7001-7003) and one-click reset
- /api/scenario/<name> runs a real scenario and writes results/<name>.json
- Static pages / and /results.html display real runtime state and results

The cluster is never wiped between scenarios. Every scenario starts from the
live leaderboard that already exists, injects its fault on top of that state,
and reports the increment it caused.
"""
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from cluster import HOT_PLAYER, PLAYERS, Manager  # noqa: E402
import scenarios  # noqa: E402

M = Manager()


def compact_result(res):
    """Keep the readable part of a result for the polling status page.

    The full result stays in results/<name>.json and on the results page. The
    status poll only needs the verdict, the observations, guarantees and a few
    log lines, so big payloads such as migration samples are left out.
    """
    if not isinstance(res, dict):
        return None
    metrics = res.get("metrics") or {}
    metrics = {k: v for k, v in metrics.items() if k != "samples"}
    out = {"prediction": res.get("prediction") or [],
           "injections": res.get("injections") or [],
           "steps": res.get("steps") or [],
           "metrics": metrics,
           "guarantees": res.get("guarantees") or [],
           "conclusion": res.get("conclusion"),
           "verdict": res.get("verdict"),
           "chart": res.get("chart"),
           "logs": (res.get("logs") or [])[-8:]}
    return out


# The web page shows which experiment is currently running and what it last
# concluded, so a recording can follow the live leaderboard and the verdict.
LIVE = {"name": None, "title": None, "state": "idle", "verdict": None,
        "conclusion": None, "started": None, "result": None}
TITLES = {
    "replica_crash": "实验一：副本突然宕机",
    "partition_dup": "实验二：双向分区 + 消息重复",
    "delayed_reorder": "实验三：延迟乱序",
    "restart_memory_loss": "实验四：重启丢失内存态",
    "migration_crash": "实验五：迁移中断续传",
    "hot_key": "实验六：热点 key 分片",
    "cas_race": "实验七：并发 CAS",
    "clock_rollback": "实验八：时钟回拨",
    "lost_ack": "实验九：响应丢失",
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, obj, code=200, ctype="application/json; charset=utf-8"):
        body = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, rel, ctype):
        path = os.path.join(ROOT, "web", rel)
        if not os.path.exists(path):
            self._send({"error": "not found"}, 404)
            return
        self._send(open(path, "rb").read(), 200, ctype)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/", "/index.html"):
            self._file("index.html", "text/html; charset=utf-8")
        elif u.path == "/results.html":
            self._file("results.html", "text/html; charset=utf-8")
        elif u.path == "/app.js":
            self._file("app.js", "application/javascript; charset=utf-8")
        elif u.path == "/style.css":
            self._file("style.css", "text/css; charset=utf-8")
        elif u.path == "/api/status":
            st = M.cluster_status()
            st["ambient_running"] = M.ambient_running()
            st["live"] = dict(LIVE)
            self._send(st)
        elif u.path == "/api/logs":
            rows = []
            for nid in (1, 2, 3, 4):
                st = M.status(nid)
                for entry in st.get("logs", [])[-12:]:
                    entry = dict(entry, node=nid)
                    rows.append(entry)
            rows.sort(key=lambda x: x.get("ts", 0))
            self._send({"logs": rows[-60:]})
        elif u.path == "/api/results":
            items = []
            rdir = os.path.join(ROOT, "results")
            if os.path.isdir(rdir):
                for fn in sorted(os.listdir(rdir)):
                    if fn.endswith(".json"):
                        try:
                            d = json.load(open(os.path.join(rdir, fn), encoding="utf-8"))
                            items.append({"name": d.get("name"), "title": d.get("title"),
                                          "verdict": d.get("verdict"),
                                          "time": d.get("finished_at")})
                        except Exception:
                            pass
            self._send({"results": items})
        elif u.path.startswith("/api/results/"):
            name = u.path.rsplit("/", 1)[-1]
            path = os.path.join(ROOT, "results", name + ".json")
            if os.path.exists(path):
                self._send(open(path, "rb").read(), 200, "application/json; charset=utf-8")
            else:
                self._send({"error": "no such result"}, 404)
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        if u.path == "/api/reset":
            M.ambient_stop()
            res = M.reset()
            M.seed_demo_scores()
            M.ambient_start()
            self._send(res)
        elif u.path == "/api/ambient":
            action = body.get("action", "start")
            if action == "stop":
                self._send(M.ambient_stop())
            else:
                self._send(M.ambient_start(float(body.get("rate", 0.25))))
        elif u.path == "/api/seed":
            total = 0
            for i in range(24):
                player = PLAYERS[i % len(PLAYERS)]
                shard = i % 8
                node = (shard % 3) + 1
                req = urllib.request.Request(
                    M.url(node) + "/write", method="POST",
                    data=json.dumps({"key": "lb:%s:%d" % (player, shard), "type": "incr",
                                     "delta": 10 + i}).encode(),
                    headers={"Content-Type": "application/json"})
                try:
                    urllib.request.urlopen(req, timeout=3).read()
                    total += 1
                except Exception:
                    pass
            self._send({"ok": True, "writes": total})
        elif u.path == "/api/action":
            action = body.get("action")
            nid = int(body.get("node", 3))
            if action == "restart":
                M.kill(nid)
                time.sleep(0.2)
                M.spawn(nid)
            elif action == "kill":
                M.kill(nid)
            elif action == "clear_faults":
                for n in (1, 2, 3, 4):
                    try:
                        req = urllib.request.Request(M.url(n) + "/admin/fault", method="POST",
                                                     data=json.dumps({"clear_faults": True,
                                                                      "clock_offset": 0}).encode(),
                                                     headers={"Content-Type": "application/json"})
                        urllib.request.urlopen(req, timeout=1).read()
                    except Exception:
                        pass
            self._send({"ok": True, "action": action})
        elif u.path.startswith("/api/scenario/"):
            name = u.path.rsplit("/", 1)[-1]
            fn = scenarios.SCENARIOS.get(name)
            if not fn:
                self._send({"error": "unknown scenario"}, 404)
                return
            LIVE.update({"name": name, "title": TITLES.get(name, name),
                         "state": "running", "verdict": None,
                         "conclusion": None, "started": time.time(),
                         "result": None})
            try:
                res = fn(M)
            except Exception as e:
                import traceback
                LIVE.update({"state": "error", "verdict": "ERROR",
                             "conclusion": str(e)[:200], "result": None})
                self._send({"error": type(e).__name__, "detail": str(e)[:300],
                            "traceback": traceback.format_exc()[-4000:],
                            "last_spawn": M.last_spawn}, 500)
                return
            path = os.path.join(ROOT, "results", name + ".json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=2)
            LIVE.update({"state": "done", "verdict": res.get("verdict"),
                         "conclusion": res.get("conclusion"),
                         "result": compact_result(res)})
            self._send(res)
        else:
            self._send({"error": "not found"}, 404)


if __name__ == "__main__":
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    # Only one dashboard may own the cluster. A second instance would start a
    # second set of nodes on the same ports, and the two would fight over the
    # data and over the requests, which looks like a cluster that starts and
    # then dies for no reason.
    if M.port_owner_pid(0, 9000):
        print("[ERROR] port 9000 is already in use, another dashboard is running",
              flush=True)
        raise SystemExit(1)
    if not any(M.alive(i) for i in (1, 2, 3)):
        for i in (1, 2, 3):
            if not M.alive(i):
                M.spawn(i)
    M.seed_demo_scores()
    M.ambient_start()
    srv = ThreadingHTTPServer(("127.0.0.1", 9000), Handler)
    srv.daemon_threads = True
    print("[INFO] dashboard listening url=http://127.0.0.1:9000", flush=True)
    print("[INFO] cluster ready: 3 replicas on 7001-7003, hot player=%s" % HOT_PLAYER, flush=True)
    print("[INFO] background traffic ON: ordinary players keep scoring between scenarios", flush=True)
    # Open the dashboard once at startup. Scenario runs never call the browser
    # again: the page polls /api/status and updates its own regions in place.
    # LB_NO_BROWSER is only for automated checks and does not change the normal
    # command line.
    if os.environ.get("LB_NO_BROWSER") != "1":
        def open_once():
            time.sleep(0.6)
            try:
                import webbrowser
                webbrowser.open("http://127.0.0.1:9000/", new=0)
            except Exception:
                pass
        threading.Thread(target=open_once, daemon=True).start()
        print("[INFO] browser opened once; later scenarios update the same page", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[INFO] dashboard stopped, shutting down nodes", flush=True)
    finally:
        M.ambient_stop()
        for i in (1, 2, 3, 4):
            M.kill(i)
        print("[INFO] nodes stopped", flush=True)
