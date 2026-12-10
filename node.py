#!/usr/bin/env python3
"""Single node process for leaderboard-kv.

Three replicas form a cluster: writes are appended to a local fsynced WAL and then
replicated asynchronously. Leaderboard counters are split into shard keys to spread
the hot key. The safe path provides 2/3 quorum writes and CAS. Fault injection
(drop / duplicate / delay / reorder / clock offset / lost ack) is configured through
POST /admin/fault and applies to replication messages sent by this node.
"""
import argparse
import hashlib
import json
import os
import random
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

LOCK = threading.RLock()
HTTP_TIMEOUT = 2.0


def now():
    return time.time()


class Node:
    def __init__(self, nid, port, data_dir, peers, conflict_mode="logical"):
        self.id = nid
        self.port = port
        self.data_dir = data_dir
        self.peers = peers
        os.makedirs(data_dir, exist_ok=True)
        self.wal_path = os.path.join(data_dir, "wal.jsonl")
        self.mig_path = os.path.join(data_dir, "migration.json")
        self.data = {}
        self.applied = {}
        self.oplog = []
        self.lamport = 0
        self.wal_ops = 0
        self.dupes_ignored = 0
        self.replicated = 0
        self.dropped = 0
        self.cas_conflicts = 0
        self.writes_received = 0
        self.logs = []
        self.faults = {}
        self.clock_offset = 0.0
        self.conflict_mode = conflict_mode
        self.ablate_cas_check = False
        self.drop_response_next = False
        self.outbox = []
        self.cv = threading.Condition()
        self.queued = 0
        self.repl_arrivals = []
        self.recv_arrivals = []
        self.migration = {"active": False, "done": False, "offset": 0, "total": 0,
                          "resumed_from": 0, "verified": False}
        self._wal_lock = threading.Lock()
        self._replay_wal()
        threading.Thread(target=self._outbox_worker, daemon=True).start()

    def _wal_append(self, op, result):
        line = json.dumps({"op": op, "result": result}, ensure_ascii=False)
        with self._wal_lock:
            with open(self.wal_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()
                os.fsync(f.fileno())
        self.wal_ops += 1

    def _replay_wal(self):
        if not os.path.exists(self.wal_path):
            return
        with open(self.wal_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                self._apply_op(rec["op"], replicate=False)
                if rec["op"].get("op_id"):
                    self.applied[rec["op"]["op_id"]] = rec.get("result", {"ok": True})
        self.log("INFO", "WAL replay done: %d ops, %d keys" % (self.wal_ops, len(self.data)))

    def log(self, level, msg):
        entry = {"ts": round(now(), 3), "level": level, "msg": msg}
        with LOCK:
            self.logs.append(entry)
            self.logs = self.logs[-800:]
        try:
            with open(os.path.join(self.data_dir, "node.log"), "a", encoding="utf-8") as f:
                f.write("%.3f [%s] %s\n" % (entry["ts"], entry["level"], msg))
        except OSError:
            pass

    def _ts(self):
        return now() + self.clock_offset

    def _newer(self, a, b):
        if self.conflict_mode == "physical":
            return (a["ts"], a.get("writer", 0)) > (b["ts"], b.get("writer", 0))
        return (a["version"], a.get("writer", 0)) > (b["version"], b.get("writer", 0))

    def _apply_op(self, op, replicate=True):
        op_id = op.get("op_id")
        with LOCK:
            if op_id and op_id in self.applied:
                self.dupes_ignored += 1
                return False, dict(self.applied[op_id], duplicate=True)
            self.lamport = max(self.lamport, int(op.get("version", 0)))
            key = op["key"]
            cell = self.data.get(key)
            typ = op["type"]
            if typ in ("set", "incr"):
                if typ == "incr" and cell is not None:
                    value = float(cell["value"]) + float(op["delta"])
                elif typ == "incr":
                    value = float(op["delta"])
                else:
                    value = op["value"]
                if cell is not None and typ == "set" and not self._newer(op, cell):
                    return False, {"ok": True, "ignored_stale": True, "version": cell["version"]}
                self.data[key] = {"value": value, "version": int(op["version"]),
                                  "writer": op.get("writer", self.id), "ts": op.get("ts", self._ts())}
                res = {"ok": True, "version": int(op["version"]), "value": value}
                if typ == "incr":
                    res["counter"] = value
            elif typ == "cas":
                if cell is None:
                    if op.get("expected") is None:
                        self.data[key] = {"value": op["value"], "version": int(op["version"]),
                                          "writer": op.get("writer", self.id), "ts": op.get("ts", self._ts())}
                        res = {"ok": True, "version": int(op["version"])}
                    else:
                        res = {"ok": False, "conflict": True, "version": 0}
                elif cell["version"] != op.get("expected"):
                    res = {"ok": False, "conflict": True, "version": cell["version"]}
                else:
                    self.data[key] = {"value": op["value"], "version": int(op["version"]),
                                      "writer": op.get("writer", self.id), "ts": op.get("ts", self._ts())}
                    res = {"ok": True, "version": int(op["version"])}
            else:
                res = {"ok": False, "error": "unknown type"}
            if op_id:
                self.applied[op_id] = res
            result = dict(res)
            if op.get("type") in ("set", "incr") and op.get("via") != "snapshot":
                self.oplog.append(op)
            if replicate and op.get("type") in ("set", "incr") and op.get("via") != "snapshot":
                self._enqueue_replication(op)
            return True, result

    def local_op(self, key, typ, value=None, delta=None, op_id=None, writer=None):
        op = {"op_id": op_id or ("%d-%d-%s" % (self.id, int(time.time() * 1000), random.randint(0, 999999))),
              "key": key, "type": typ, "version": self.lamport + 1, "writer": self.id, "ts": self._ts()}
        if typ == "incr":
            op["delta"] = delta
        else:
            op["value"] = value
        applied, res = self._apply_op(op)
        if applied:
            self._wal_append(op, {k: v for k, v in res.items() if k != "duplicate"})
            self.writes_received += 1
        return op, res

    def _enqueue_replication(self, op):
        for pid, url in self.peers.items():
            with self.cv:
                self.outbox.append({"target": pid, "url": url, "op": op})
                self.queued += 1
                self.cv.notify()

    def _outbox_worker(self):
        while True:
            with self.cv:
                while not self.outbox:
                    self.cv.wait()
                item = self.outbox.pop(0)
            rule = self.faults.get(str(item["target"]), {})
            if rule.get("drop"):
                self.dropped += 1
                continue
            dup = max(1, int(rule.get("dup", 1)))
            for _ in range(dup):
                delay = float(rule.get("delay_ms", 0)) + random.uniform(0, float(rule.get("jitter_ms", 0)))
                threading.Thread(target=self._send_replication,
                                 args=(item["url"], item["op"], delay), daemon=True).start()

    def _send_replication(self, url, op, delay):
        if delay > 0:
            time.sleep(delay / 1000.0)
        body = json.dumps(op).encode()
        req = urllib.request.Request(url + "/replicate", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
                resp = json.loads(r.read())
            self.replicated += 1
            self.repl_arrivals.append({"op_version": op["version"], "key": op["key"],
                                       "at": round(now(), 3), "applied": resp.get("applied", False)})
            self.repl_arrivals = self.repl_arrivals[-200:]
        except Exception:
            self.dropped += 1

    def status(self):
        with LOCK:
            return {"id": self.id, "port": self.port, "up": True,
                    "keys": len(self.data), "wal_ops": self.wal_ops,
                    "lamport": self.lamport, "oplog": len(self.oplog),
                    "dupes_ignored": self.dupes_ignored, "replicated": self.replicated,
                    "dropped": self.dropped, "cas_conflicts": self.cas_conflicts,
                    "writes_received": self.writes_received, "faults": self.faults,
                    "clock_offset": self.clock_offset, "conflict_mode": self.conflict_mode,
                    "ablate_cas_check": self.ablate_cas_check,
                    "migration": dict(self.migration), "logs": self.logs[-40:],
                    "arrivals": self.repl_arrivals[-30:], "recv_arrivals": self.recv_arrivals[-60:]}

    def checksum(self):
        h = hashlib.md5()
        with LOCK:
            for k in sorted(self.data):
                c = self.data[k]
                h.update(("%s|%s|%s|%s\n" % (k, c["value"], c["version"], c["writer"])).encode())
        return h.hexdigest()

    def catch_up(self, attempts=6):
        for _ in range(attempts):
            missing = 0
            for pid, url in self.peers.items():
                try:
                    with urllib.request.urlopen(url + "/oplog", timeout=HTTP_TIMEOUT) as r:
                        ops = json.loads(r.read())["ops"]
                except Exception:
                    continue
                for op in ops:
                    if op.get("op_id") and op["op_id"] not in self.applied:
                        self._apply_op(op, replicate=False)
                        missing += 1
            if missing == 0:
                self.log("INFO", "catch-up complete")
                return
            time.sleep(1.0)
        self.log("WARN", "catch-up incomplete")

    def start_migration(self, source_url):
        self.migration["active"] = True
        state = {}
        if os.path.exists(self.mig_path):
            try:
                state = json.load(open(self.mig_path))
            except Exception:
                state = {}
        offset = int(state.get("offset", 0))
        self.migration["resumed_from"] = offset
        self.migration["offset"] = offset
        self.log("INFO", "migration start from offset %d (resume)" % offset)
        while True:
            try:
                with urllib.request.urlopen(source_url + "/snapshot?offset=%d&limit=10" % offset,
                                            timeout=HTTP_TIMEOUT) as r:
                    snap = json.loads(r.read())
            except Exception as e:
                self.log("ERROR", "snapshot fetch failed: %s" % e)
                time.sleep(1)
                continue
            total = snap["total"]
            self.migration["total"] = total
            for item in snap["keys"]:
                op = {"op_id": "mig-%s" % item["key"], "key": item["key"], "type": "set",
                      "value": item["value"], "version": item["version"],
                      "writer": item["writer"], "ts": now(), "via": "snapshot"}
                if op["op_id"] not in self.applied:
                    applied, res = self._apply_op(op, replicate=False)
                    if applied:
                        self._wal_append(op, res)
            offset += len(snap["keys"])
            self.migration["offset"] = offset
            with open(self.mig_path, "w", encoding="utf-8") as f:
                json.dump({"offset": offset}, f)
                f.flush()
                os.fsync(f.fileno())
            if offset >= total:
                break
            time.sleep(0.2)
        self.migration["done"] = True
        self.migration["active"] = False
        self.migration["verified"] = self.checksum() == snap.get("checksum")
        self.log("INFO", "migration done: %d/%d, checksum_equal=%s" %
                 (offset, total, self.migration["verified"]))


class Handler(BaseHTTPRequestHandler):
    node = None

    def log_message(self, *args):
        pass

    def _send(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        n = self.node
        if u.path == "/health":
            self._send({"ok": True, "id": n.id})
        elif u.path == "/read":
            key = q.get("key", [""])[0]
            with LOCK:
                cell = n.data.get(key)
            self._send({"key": key, "cell": cell})
        elif u.path == "/sum":
            player = q.get("player", ["p7"])[0]
            shards = int(q.get("shards", ["8"])[0])
            vals, versions = [], {}
            with LOCK:
                for i in range(shards):
                    cell = n.data.get("lb:%s:%d" % (player, i))
                    vals.append(cell["value"] if cell else 0.0)
                    versions[i] = cell["version"] if cell else 0
            self._send({"player": player, "shards": vals, "sum": sum(vals), "versions": versions})
        elif u.path == "/admin/status":
            self._send(n.status())
        elif u.path == "/admin/logs":
            with LOCK:
                self._send({"logs": n.logs[-100:]})
        elif u.path == "/oplog":
            with LOCK:
                self._send({"ops": n.oplog[-5000:]})
        elif u.path == "/admin/checksum":
            self._send({"checksum": n.checksum(), "keys": len(n.data)})
        elif u.path == "/snapshot":
            with LOCK:
                keys = sorted(n.data)
                offset = int(q.get("offset", ["0"])[0])
                limit = int(q.get("limit", ["10"])[0])
                chunk = [{"key": k, "value": n.data[k]["value"], "version": n.data[k]["version"],
                          "writer": n.data[k]["writer"]} for k in keys[offset:offset + limit]]
                self._send({"total": len(keys), "offset": offset, "keys": chunk,
                            "checksum": n.checksum()})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        n = self.node
        try:
            body = self._body()
        except Exception:
            self._send({"ok": False, "error": "bad json"}, 400)
            return
        if u.path == "/write":
            key = body["key"]
            op_id = body.get("op_id")
            if op_id and op_id in n.applied:
                self._send(dict(n.applied[op_id], duplicate=True))
                return
            typ = body.get("type", "incr")
            op, res = n.local_op(key, typ, value=body.get("value"),
                                 delta=body.get("delta", 1), op_id=op_id)
            res = dict(res, op_id=op["op_id"], acked_nodes=[n.id])
            if n.drop_response_next:
                n.drop_response_next = False
                n.log("FAULT", "disk fsync ok, response dropped (lost ack simulation)")
                self.close_connection = True
                return
            self._send(res)
        elif u.path == "/replicate":
            applied, res = n._apply_op(body, replicate=False)
            if applied:
                n._wal_append(body, {k: v for k, v in res.items() if k != "duplicate"})
            with LOCK:
                n.recv_arrivals.append({"op_version": body.get("version"),
                                        "op_id": body.get("op_id"), "key": body.get("key"),
                                        "applied": applied, "at": round(now(), 3)})
                n.recv_arrivals = n.recv_arrivals[-500:]
            reason = "applied"
            if not applied:
                reason = "duplicate" if res.get("duplicate") else (
                    "ignored_stale" if res.get("ignored_stale") else "not applied")
            n.log("REPL", "recv op ver=%s key=%s %s" % (
                body.get("version"), body.get("key"), reason))
            self._send({"applied": applied, "result": res})
        elif u.path == "/replicate_sync":
            applied, res = n._apply_op(body, replicate=False)
            self._send({"ok": True, "applied": applied})
        elif u.path == "/safe_write":
            key, op_id = body["key"], body.get("op_id")
            op, res = n.local_op(key, "set", value=body.get("value"), op_id=op_id)
            acked = [n.id]
            for pid, url in n.peers.items():
                try:
                    req = urllib.request.Request(url + "/replicate_sync", data=json.dumps(op).encode(),
                                                 method="POST", headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT):
                        acked.append(int(pid))
                except Exception:
                    pass
            ok = len(acked) >= 2
            self._send({"ok": ok, "acked_nodes": acked, "quorum": "2/3", "version": res.get("version")})
        elif u.path == "/cas":
            key = body["key"]
            expected = body.get("expected")
            new_value = body.get("value")
            op_id = body.get("op_id")
            with LOCK:
                cell = n.data.get(key)
                observed = cell["version"] if cell else 0
            time.sleep(random.uniform(0.05, 0.15))
            with LOCK:
                if op_id and op_id in n.applied:
                    self._send(dict(n.applied[op_id], duplicate=True))
                    return
                cur = n.data.get(key)
                cur_ver = cur["version"] if cur else 0
                if not n.ablate_cas_check and cur_ver != expected:
                    n.cas_conflicts += 1
                    self._send({"ok": False, "conflict": True, "observed_version": cur_ver,
                                "seen_before_sleep": observed})
                    return
                n.lamport += 1
                op = {"op_id": op_id or ("cas-%d-%d" % (n.id, int(time.time() * 1000))),
                      "key": key, "type": "cas", "expected": expected, "value": new_value,
                      "version": n.lamport, "writer": n.id, "ts": n._ts()}
                n.data[key] = {"value": new_value, "version": n.lamport, "writer": n.id, "ts": n._ts()}
                if op["op_id"]:
                    n.applied[op["op_id"]] = {"ok": True, "version": n.lamport}
                n._wal_append(op, {"ok": True, "version": n.lamport})
                n.oplog.append({"op_id": "casrep-" + op["op_id"], "key": key, "type": "set",
                                "value": new_value, "version": n.lamport, "writer": n.id,
                                "ts": n._ts(), "via": "cas"})
                self._send({"ok": True, "version": n.lamport, "observed_version": observed,
                            "ablate": n.ablate_cas_check})
                n._enqueue_replication(n.oplog[-1])
        elif u.path == "/admin/fault":
            if "faults" in body:
                n.faults.update({str(k): v for k, v in body["faults"].items()})
            if "clear_faults" in body and body["clear_faults"]:
                n.faults = {}
            if "clock_offset" in body:
                n.clock_offset = float(body["clock_offset"])
            if "conflict_mode" in body:
                n.conflict_mode = body["conflict_mode"]
            if "ablate_cas_check" in body:
                n.ablate_cas_check = bool(body["ablate_cas_check"])
            if "drop_response_next" in body:
                n.drop_response_next = bool(body["drop_response_next"])
            self._send({"ok": True, "faults": n.faults, "clock_offset": n.clock_offset,
                        "conflict_mode": n.conflict_mode, "ablate": n.ablate_cas_check})
        elif u.path == "/admin/clear":
            with LOCK:
                n.data = {}
                n.applied = {}
                n.oplog = []
                n.lamport = 0
                n.wal_ops = 0
                n.dupes_ignored = 0
                n.replicated = 0
                n.dropped = 0
                n.writes_received = 0
            with n._wal_lock:
                open(n.wal_path, "w").close()
            self._send({"ok": True})
        elif u.path == "/admin/sync_now":
            n.catch_up()
            self._send({"ok": True, "checksum": n.checksum()})
        elif u.path == "/admin/resend":
            pushed = 0
            for pid, url in n.peers.items():
                try:
                    with urllib.request.urlopen(url + "/oplog", timeout=HTTP_TIMEOUT) as r:
                        peer_ops = {o.get("op_id") for o in json.loads(r.read())["ops"]}
                except Exception:
                    continue
                for op in n.oplog:
                    if op.get("op_id") and op["op_id"] not in peer_ops:
                        with n.cv:
                            n.outbox.append({"target": pid, "url": url, "op": op})
                            n.cv.notify()
                        pushed += 1
            n.log("INFO", "resend %d ops (respecting current fault rules)" % pushed)
            self._send({"ok": True, "pushed": pushed})
        elif u.path == "/admin/migrate":
            source = body["source"]
            threading.Thread(target=n.start_migration, args=(source,), daemon=True).start()
            self._send({"ok": True, "started": True})
        else:
            self._send({"error": "not found"}, 404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", type=int, required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--peers", default="")
    ap.add_argument("--conflict-mode", default="logical")
    ap.add_argument("--join-from", default="")
    args = ap.parse_args()
    peers = {}
    for item in args.peers.split(","):
        if not item:
            continue
        pid, port = item.split(":")
        if int(pid) != args.id:
            peers[pid] = "http://127.0.0.1:%s" % port
    node = Node(args.id, args.port, args.data, peers, args.conflict_mode)
    node.join_from = args.join_from or None
    Handler.node = node
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    srv.daemon_threads = True
    node.log("INFO", "node %d listening on %d, peers=%s" % (args.id, args.port, list(peers)))
    if node.join_from:
        threading.Thread(target=node.start_migration, args=(node.join_from,), daemon=True).start()
    else:
        threading.Thread(target=node.catch_up, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
