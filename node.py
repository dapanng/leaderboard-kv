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
import traceback
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

LOCK = threading.RLock()
HTTP_TIMEOUT = 2.0


def say(level, msg):
    """Print one line to stdout so the process log file stays readable."""
    try:
        print("[%s] node%s %s" % (level, NODE_ID[0], msg), flush=True)
    except Exception:
        pass


NODE_ID = [0]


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
        self.drop_response_op_id = None
        self.outbox = []
        self.cv = threading.Condition()
        self.queued = 0
        self.repl_arrivals = []
        self.recv_arrivals = []
        self.migration = {"active": False, "done": False, "offset": 0, "total": 0,
                          "resumed_from": 0, "verified": False}
        self.started_at = time.time()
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
        if level != "REPL":
            say(level, msg)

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
                if typ == "incr" and cell is not None and not self._newer(op, cell):
                    # A counter converges on the highest logical version it has seen,
                    # so replicas that received the same ops in different orders still
                    # agree on the stored version and writer.
                    version = cell["version"]
                    writer = cell["writer"]
                    ts = cell.get("ts", op.get("ts", self._ts()))
                else:
                    version = int(op["version"])
                    writer = op.get("writer", self.id)
                    ts = op.get("ts", self._ts())
                self.data[key] = {"value": value, "version": version,
                                  "writer": writer, "ts": ts}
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
        with LOCK:
            op = {"op_id": op_id or ("%d-%d-%s" % (self.id, int(time.time() * 1000), random.randint(0, 999999))),
                  "key": key, "type": typ, "version": self.lamport + 1, "writer": self.id, "ts": self._ts()}
            if typ == "incr":
                op["delta"] = delta
            else:
                op["value"] = value
            # Write-ahead logging: the op is on disk before it is visible in
            # memory and before it is replicated. A crash can therefore never
            # lose an op that a peer has already seen.
            self._wal_append(op, {"ok": True})
            applied, res = self._apply_op(op, replicate=False)
            if applied:
                self.writes_received += 1
                self._enqueue_replication(op)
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
                    "arrivals": self.repl_arrivals[-30:], "recv_arrivals": self.recv_arrivals[-60:],
                    "started_at": round(self.started_at, 3),
                    "uptime_s": round(time.time() - self.started_at, 3)}

    def checksum(self, prefix=""):
        h = hashlib.md5()
        with LOCK:
            for k in sorted(self.data):
                if prefix and not k.startswith(prefix):
                    continue
                c = self.data[k]
                h.update(("%s|%s|%s|%s\n" % (k, c["value"], c["version"], c["writer"])).encode())
        return h.hexdigest()

    def checksum_keys(self, prefix=""):
        with LOCK:
            return sum(1 for k in self.data if not prefix or k.startswith(prefix))

    def checksum_report(self, prefix=""):
        """Digest, key count and total key count in one pass under one lock."""
        h = hashlib.md5()
        keys = 0
        with LOCK:
            for k in sorted(self.data):
                if prefix and not k.startswith(prefix):
                    continue
                c = self.data[k]
                h.update(("%s|%s|%s|%s\n" % (k, c["value"], c["version"], c["writer"])).encode())
                keys += 1
            total = len(self.data)
        return {"checksum": h.hexdigest(), "keys": keys, "total_keys": total, "prefix": prefix}

    def _pull_oplog(self, url):
        """Fetch the ops of a peer that this node does not have yet.

        The oplog grows for as long as the cluster runs, so a single response
        can no longer hold all of it. The op ids this node already knows are
        handed to the peer, which answers with the ops that are really
        missing. Only those travel over the wire.
        """
        ops = []
        try:
            payload = json.dumps({"skip": sorted(self.applied.keys()),
                                   "prefix": "", "limit": 5000}).encode()
            req = urllib.request.Request(url + "/oplog_missing", data=payload,
                                         method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
                page = json.loads(r.read())
            ops = page.get("ops") or []
        except Exception:
            # Fall back to the paged oplog when the peer does not know the
            # newer endpoint.
            offset = 0
            for _ in range(64):
                try:
                    with urllib.request.urlopen("%s/oplog?offset=%d&limit=2000" % (url, offset),
                                                timeout=HTTP_TIMEOUT) as r:
                        page = json.loads(r.read())
                except Exception:
                    break
                chunk = page.get("ops") or []
                for op in chunk:
                    oid = op.get("op_id")
                    if oid and oid in self.applied:
                        continue
                    ops.append(op)
                if not page.get("has_more") or not chunk:
                    break
                offset += len(chunk)
        return ops

    def catch_up(self, attempts=6):
        for _ in range(attempts):
            missing = 0
            for pid, url in self.peers.items():
                for op in self._pull_oplog(url):
                    if op.get("op_id") and op["op_id"] not in self.applied:
                        # A recovered op is written to the log as well, so it
                        # survives the next restart of this node.
                        self._wal_append(op, {"ok": True})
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
        failures = 0
        while True:
            try:
                with urllib.request.urlopen(source_url + "/snapshot?offset=%d&limit=10" % offset,
                                            timeout=HTTP_TIMEOUT) as r:
                    snap = json.loads(r.read())
                failures = 0
            except Exception as e:
                # The source can go away or refuse the connection. Retrying
                # forever would keep a thread busy for the rest of the run, so
                # the migration gives up after a few attempts.
                failures += 1
                self.log("ERROR", "snapshot fetch failed (%d): %s" % (failures, e))
                if failures >= 5:
                    self.migration["active"] = False
                    self.log("ERROR", "migration aborted after %d failed attempts" % failures)
                    return
                time.sleep(1)
                continue
            total = snap["total"]
            self.migration["total"] = total
            for item in snap["keys"]:
                op = {"op_id": "mig-%s" % item["key"], "key": item["key"], "type": "set",
                      "value": item["value"], "version": item["version"],
                      "writer": item["writer"], "ts": now(), "via": "snapshot"}
                if op["op_id"] not in self.applied:
                    self._wal_append(op, {"ok": True})
                    self._apply_op(op, replicate=False)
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

    def handle_one_request(self):
        """Answer every request, even when the handler raises.

        Without this guard a bug in one endpoint closes the connection without
        a response, and the client only sees "remote end closed connection".
        The traceback is written to the node log so the cause is visible.
        """
        try:
            BaseHTTPRequestHandler.handle_one_request(self)
        except Exception:
            tb = traceback.format_exc()
            try:
                self.node.log("ERROR", "handler failed on %s\n%s" % (self.path, tb))
            except Exception:
                pass
            try:
                self._send({"error": "handler failed", "detail": tb[-800:]}, 500)
            except Exception:
                pass

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        n = self.node
        if u.path == "/health":
            # The pid travels with the answer, so the caller can tell whether
            # the node that replies is really the process it just started.
            self._send({"ok": True, "id": n.id, "pid": os.getpid()})
        elif u.path == "/read":
            key = q.get("key", [""])[0]
            with LOCK:
                cell = n.data.get(key)
            self._send({"key": key, "cell": cell})
        elif u.path == "/sum":
            player = q.get("player", ["p7"])[0]
            shards = int(q.get("shards", ["8"])[0])
            prefix = q.get("prefix", ["lb:"])[0]
            vals, versions = [], {}
            with LOCK:
                for i in range(shards):
                    cell = n.data.get("%s%s:%d" % (prefix, player, i))
                    vals.append(cell["value"] if cell else 0.0)
                    versions[i] = cell["version"] if cell else 0
            self._send({"player": player, "prefix": prefix, "shards": vals,
                        "sum": sum(vals), "versions": versions})
        elif u.path == "/admin/status":
            self._send(n.status())
        elif u.path == "/admin/logs":
            # The response is written outside the lock: a socket write can
            # block when the peer stops reading, and holding the global lock
            # across that write would stall every other request.
            with LOCK:
                logs = list(n.logs[-100:])
            self._send({"logs": logs})
        elif u.path == "/oplog":
            # The oplog can be longer than one response, so it is served in
            # pages. A replica that fell behind pulls every page it needs,
            # otherwise the ops that scrolled out of the window would be lost
            # for good.
            with LOCK:
                limit = int(q.get("limit", ["5000"])[0])
                offset = int(q.get("offset", ["0"])[0])
                total = len(n.oplog)
                ops = n.oplog[offset:offset + limit]
            self._send({"ops": ops, "total": total, "offset": offset,
                        "limit": limit, "has_more": offset + len(ops) < total})
        elif u.path == "/oplog_ids":
            # Only the op ids of one key range. A peer that has to be caught
            # up asks for this instead of the whole oplog, which would take
            # far too long once the cluster has been running for a while.
            pref = q.get("prefix", [""])[0]
            with LOCK:
                ids = [op.get("op_id") for op in n.oplog
                       if op.get("op_id") and
                       (not pref or str(op.get("key", "")).startswith(pref))]
            self._send({"op_ids": ids, "count": len(ids), "prefix": pref})
        elif u.path == "/admin/checksum":
            prefix = q.get("prefix", [""])[0]
            # The digest and the key count are taken in one pass under one
            # lock, so a busy node does not have to be locked twice.
            self._send(n.checksum_report(prefix))
        elif u.path == "/snapshot":
            # The snapshot is built under the lock but written outside of it,
            # otherwise the response could block while the whole node waits.
            with LOCK:
                keys = sorted(n.data)
                offset = int(q.get("offset", ["0"])[0])
                limit = int(q.get("limit", ["10"])[0])
                chunk = [{"key": k, "value": n.data[k]["value"], "version": n.data[k]["version"],
                          "writer": n.data[k]["writer"]} for k in keys[offset:offset + limit]]
                payload = {"total": len(keys), "offset": offset, "keys": chunk}
            payload["checksum"] = n.checksum()
            self._send(payload)
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        n = self.node
        try:
            body = self._body()
        except Exception:
            self._send({"ok": False, "error": "bad json"}, 400)
            return
        if u.path == "/oplog_missing":
            # The caller sends the op ids it already knows. The peer answers
            # with the ops that are missing, so the transfer stays small even
            # when the cluster has been running for a long time.
            skip = set(body.get("skip") or [])
            pref = body.get("prefix") or ""
            limit = int(body.get("limit") or 5000)
            with LOCK:
                missing = [op for op in n.oplog
                           if op.get("op_id") and op["op_id"] not in skip
                           and (not pref or str(op.get("key", "")).startswith(pref))]
            self._send({"ops": missing[:limit], "count": len(missing),
                        "prefix": pref, "truncated": len(missing) > limit})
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
            # The dropped response can be bound to one op_id, so the
            # background traffic of the running leaderboard cannot consume
            # the one-shot fault before the scenario's own write arrives.
            drop_target = n.drop_response_op_id
            hit = (n.drop_response_next and
                   (not drop_target or drop_target == op_id))
            if hit:
                n.drop_response_next = False
                n.drop_response_op_id = None
                n.log("FAULT", "disk fsync ok, response dropped (lost ack simulation) op_id=%s" % op_id)
                self.close_connection = True
                return
            self._send(res)
        elif u.path == "/replicate":
            # The incoming op is persisted before it is applied, so a replica
            # that dies right after receiving it still replays it on restart.
            if body.get("op_id") not in n.applied:
                n._wal_append(body, {"ok": True})
            applied, res = n._apply_op(body, replicate=False)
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
            if body.get("op_id") not in n.applied:
                n._wal_append(body, {"ok": True})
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
            # The read-modify-write window: the version is read here and only
            # checked after the sleep, which is exactly the race the scenario
            # wants to demonstrate.
            time.sleep(random.uniform(0.05, 0.15))
            with LOCK:
                cur = n.data.get(key)
                cur_ver = cur["version"] if cur else 0
                dup_result = dict(n.applied[op_id], duplicate=True) if (op_id and op_id in n.applied) else None
                conflict = (not n.ablate_cas_check and cur_ver != expected)
                if conflict:
                    n.cas_conflicts += 1
                cas_op = None
                cas_version = None
                if dup_result is None and not conflict:
                    n.lamport += 1
                    cas_version = n.lamport
                    cas_op = {"op_id": op_id or ("cas-%d-%d" % (n.id, int(time.time() * 1000))),
                              "key": key, "type": "cas", "expected": expected, "value": new_value,
                              "version": cas_version, "writer": n.id, "ts": n._ts()}
            # The answer is written outside the lock so that a slow reader can
            # never block the whole node.
            if dup_result is not None:
                self._send(dup_result)
                return
            if conflict:
                self._send({"ok": False, "conflict": True, "observed_version": cur_ver,
                            "seen_before_sleep": observed})
                return
            if cas_op is not None:
                # The write-ahead record goes to disk before the new value
                # becomes visible, so a crash cannot leave a value that no
                # log entry explains.
                n._wal_append(cas_op, {"ok": True, "version": cas_version})
                with LOCK:
                    n.data[key] = {"value": new_value, "version": cas_version,
                                    "writer": n.id, "ts": n._ts()}
                    if cas_op["op_id"]:
                        n.applied[cas_op["op_id"]] = {"ok": True, "version": cas_version}
                    rep = {"op_id": "casrep-" + cas_op["op_id"], "key": key, "type": "set",
                           "value": new_value, "version": cas_version, "writer": n.id,
                           "ts": n._ts(), "via": "cas"}
                    n.oplog.append(rep)
                self._send({"ok": True, "version": cas_version, "observed_version": observed,
                            "ablate": n.ablate_cas_check})
                n._enqueue_replication(rep)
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
                n.drop_response_op_id = body.get("drop_response_op_id")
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
            pref = q.get("prefix", [""])[0]
            pushed = 0
            for pid, url in n.peers.items():
                # Ask the peer only for the op ids of the range we are about
                # to resend. Pulling its whole oplog would be far too slow on
                # a cluster that has been running for a while.
                peer_ops = set()
                try:
                    with urllib.request.urlopen(url + "/oplog_ids?prefix=%s" % pref,
                                                timeout=HTTP_TIMEOUT) as r:
                        peer_ops = set(json.loads(r.read()).get("op_ids") or [])
                except Exception:
                    continue
                for op in n.oplog:
                    if pref and not str(op.get("key", "")).startswith(pref):
                        continue
                    if op.get("op_id") and op["op_id"] not in peer_ops:
                        with n.cv:
                            n.outbox.append({"target": pid, "url": url, "op": op})
                            n.cv.notify()
                        pushed += 1
            n.log("INFO", "resend %d ops prefix=%s (respecting current fault rules)" % (pushed, pref or "all"))
            self._send({"ok": True, "pushed": pushed, "prefix": pref})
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
    NODE_ID[0] = args.id
    # A hard crash (segfault or abort inside a native library) leaves no
    # traceback, so the fault handler writes the report into the data
    # directory where it can still be inspected afterwards.
    try:
        import faulthandler
        os.makedirs(args.data, exist_ok=True)
        fh = open(os.path.join(args.data, "crash.log"), "a", encoding="utf-8")
        faulthandler.enable(fh, all_threads=True)
    except Exception:
        pass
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
    except Exception:
        traceback.print_exc()
        raise


if __name__ == "__main__":
    main()
