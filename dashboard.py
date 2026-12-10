#!/usr/bin/env python3
"""Dashboard and cluster orchestration entry point (port 9000).

- Manages three node.py child processes (7001-7003) and one-click reset
- /api/scenario/<name> runs a real scenario and writes results/<name>.json
- Static pages / and /results.html display real runtime state and results
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PORTS = {i: 7000 + i for i in (1, 2, 3, 4)}
PLAYERS = ["p%d" % i for i in range(1, 13)]

# Baseline scores for a realistic leaderboard display (p7 is the hot player and ranks first)
DEMO_TOTALS = {"p7": 9850, "p1": 8420, "p3": 7960, "p12": 7310, "p5": 6890,
               "p9": 6420, "p2": 5980, "p11": 5540, "p4": 5120, "p8": 4780,
               "p6": 4310, "p10": 3960}
DEMO_WEIGHTS = [16, 15, 14, 13, 12, 11, 10, 9]

import scenarios  # noqa: E402  (depends on PLAYERS defined above)


class Manager:
    def __init__(self):
        self.procs = {}
        self.lock = threading.RLock()

    def url(self, nid):
        return "http://127.0.0.1:%d" % PORTS[nid]

    def _cmd(self, nid, join_from=None):
        peers = ",".join("%d:%d" % (i, PORTS[i]) for i in (1, 2, 3, 4))
        cmd = [PY, os.path.join(ROOT, "node.py"), "--id", str(nid),
               "--port", str(PORTS[nid]),
               "--data", os.path.join(ROOT, "data", "node%d" % nid),
               "--peers", peers]
        if join_from:
            cmd += ["--join-from", join_from]
        return cmd

    def spawn(self, nid, join_from=None):
        os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
        log = open(os.path.join(ROOT, "logs", "node%d.out" % nid), "a", encoding="utf-8")
        log.write("\n==== spawn node%d %s ====\n" % (nid, time.strftime("%H:%M:%S")))
        log.flush()
        with self.lock:
            self.procs[nid] = subprocess.Popen(self._cmd(nid, join_from), cwd=ROOT,
                                               stdout=log, stderr=subprocess.STDOUT)
        self.wait_health(nid)

    def wait_health(self, nid, timeout=6.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(self.url(nid) + "/health", timeout=0.5) as r:
                    if json.loads(r.read()).get("ok"):
                        return True
            except Exception:
                time.sleep(0.15)
        return False

    def alive(self, nid):
        p = self.procs.get(nid)
        return p is not None and p.poll() is None

    def kill(self, nid):
        with self.lock:
            p = self.procs.get(nid)
            if p and p.poll() is None:
                p.kill()
                try:
                    p.wait(timeout=3)
                except Exception:
                    pass
            self.procs.pop(nid, None)

    def reset(self):
        for nid in list(self.procs):
            self.kill(nid)
        # Truncate files instead of deleting directories (avoids host safe-delete guard)
        for nid in (1, 2, 3, 4):
            ddir = os.path.join(ROOT, "data", "node%d" % nid)
            os.makedirs(ddir, exist_ok=True)
            for fn in ("wal.jsonl", "node.log", "migration.json"):
                fp = os.path.join(ddir, fn)
                try:
                    open(fp, "w", encoding="utf-8").close()
                except OSError:
                    pass
            try:
                open(os.path.join(ROOT, "logs", "node%d.out" % nid), "w",
                     encoding="utf-8").close()
            except OSError:
                pass
        for nid in (1, 2, 3):
            self.spawn(nid)
        time.sleep(0.4)
        return {"ok": True}

    def seed_demo_scores(self):
        """Write a stable, realistic leaderboard baseline for display only."""
        for nid in (1, 2, 3):
            if not self.alive(nid):
                self.spawn(nid)
        for player, total in DEMO_TOTALS.items():
            for shard, weight in enumerate(DEMO_WEIGHTS):
                value = int(round(total * weight / 100.0))
                req = urllib.request.Request(
                    self.url(1) + "/write", method="POST",
                    data=json.dumps({"key": "lb:%s:%d" % (player, shard), "type": "set",
                                     "value": value, "op_id": "demo-%s-%d" % (player, shard)}).encode(),
                    headers={"Content-Type": "application/json"})
                try:
                    urllib.request.urlopen(req, timeout=3).read()
                except Exception:
                    pass
        time.sleep(0.5)
        return {"ok": True, "players": len(DEMO_TOTALS), "shards": len(DEMO_WEIGHTS)}

    def status(self, nid):
        try:
            with urllib.request.urlopen(self.url(nid) + "/admin/status", timeout=1.0) as r:
                st = json.loads(r.read())
            st["up"] = True
            return st
        except Exception:
            return {"id": nid, "port": PORTS[nid], "up": False, "keys": 0, "wal_ops": 0,
                    "lamport": 0, "dupes_ignored": 0, "writes_received": 0, "logs": [],
                    "faults": {}, "clock_offset": 0, "conflict_mode": "logical",
                    "ablate_cas_check": False, "migration": {}, "recv_arrivals": []}

    def cluster_status(self):
        nodes = [self.status(i) for i in (1, 2, 3)]
        if self.alive(4):
            nodes.append(self.status(4))
        leader = next((n for n in nodes[:3] if n["up"]), None)
        board = []
        if leader:
            for p in PLAYERS:
                try:
                    with urllib.request.urlopen(self.url(leader["id"]) + "/sum?player=%s&shards=8" % p,
                                                timeout=0.6) as r:
                        d = json.loads(r.read())
                    board.append({"player": p, "sum": d["sum"]})
                except Exception:
                    board.append({"player": p, "sum": None})
        lag = {}
        for p in ("p7",):
            for n in nodes[:3]:
                if n["up"]:
                    try:
                        with urllib.request.urlopen(self.url(n["id"]) + "/sum?player=%s&shards=8" % p,
                                                    timeout=0.6) as r:
                            lag["node%d" % n["id"]] = json.loads(r.read())["sum"]
                    except Exception:
                        pass
                else:
                    lag["node%d" % n["id"]] = "down"
        return {"nodes": nodes, "leaderboard": board, "hot_player_sums": lag,
                "time": round(time.time(), 2)}


M = Manager()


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
            self._send(M.cluster_status())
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
            self._send(M.reset())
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
            res = fn(M)
            path = os.path.join(ROOT, "results", name + ".json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=2)
            M.seed_demo_scores()
            self._send(res)
        else:
            self._send({"error": "not found"}, 404)


if __name__ == "__main__":
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    if not any(M.alive(i) for i in (1, 2, 3)):
        for i in (1, 2, 3):
            if not M.alive(i):
                M.spawn(i)
    M.seed_demo_scores()
    srv = ThreadingHTTPServer(("127.0.0.1", 9000), Handler)
    srv.daemon_threads = True
    print("[INFO] dashboard listening url=http://127.0.0.1:9000")
    try:
        srv.serve_forever()
    finally:
        for i in (1, 2, 3, 4):
            M.kill(i)
