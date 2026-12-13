#!/usr/bin/env python3
"""Shared helpers for scenarios: HTTP calls, cluster views, and result structure.

A scenario never wipes the cluster. It runs against the leaderboard that is
already live, so every number it reports is an increment over the baseline that
was captured when the scenario started.
"""
import json
import os
import queue
import re
import threading
import time
import urllib.request

from cluster import PLAYERS

SHARDS = 8
DEFAULT_NODES = (1, 2, 3)
HOT_PLAYER = "p7"

# Points added by one leaderboard write. Scenarios use a step large enough that
# a single experiment moves a score by hundreds or thousands, while the base
# totals stay in the ten-thousands range. Every run builds on the previous one.
SCORE_STEP = 50

_tokens = {"n": 0}
_token_lock = threading.Lock()

# A scenario writes to its own key prefix so its delta stays measurable. The
# web page only reads the lb: prefix, so scenario writes are projected onto the
# live leaderboard through a bounded async queue. The projection never changes
# the scenario key or its result; it only makes the ranking move on screen.
_mirror_q = queue.Queue(maxsize=4000)
_MIRROR_KEY = re.compile(r"^(?:.*:)?(p\d+):(\d+)$")


def _mirror_worker():
    """Apply queued leaderboard projections without slowing the scenario."""
    while True:
        item = _mirror_q.get()
        if item is None:
            return
        m, nid, key, delta = item
        try:
            http(m.url(nid) + "/write",
                 {"key": key, "type": "incr", "delta": delta,
                  "op_id": new_token("mirror")}, timeout=2.0)
        except Exception:
            pass
        finally:
            _mirror_q.task_done()


for _i in range(4):
    threading.Thread(target=_mirror_worker, daemon=True).start()


def mirror_write(m, nid, body):
    """Project a scenario increment onto the live lb: leaderboard.

    Only incr writes to keys ending in <player>:<shard> are projected, and a
    key that is already under lb: is left alone. Failures are ignored because
    this is a visual projection, never part of the measured result.
    """
    if not isinstance(body, dict) or body.get("type") != "incr":
        return
    key = body.get("key", "")
    if not isinstance(key, str) or key.startswith("lb:"):
        return
    match = _MIRROR_KEY.match(key)
    if not match:
        return
    player, shard = match.group(1), match.group(2)
    if player not in PLAYERS or not str(shard).isdigit():
        return
    delta = body.get("delta")
    if not isinstance(delta, (int, float)):
        return
    try:
        _mirror_q.put_nowait((m, nid, "lb:%s:%s" % (player, shard), delta))
    except queue.Full:
        pass


def new_token(prefix="t"):
    """Unique suffix so repeated runs never collide on op_id or key names."""
    with _token_lock:
        _tokens["n"] += 1
        n = _tokens["n"]
    return "%s-%d-%d" % (prefix, int(time.time() * 1000), n)


def http(url, body=None, timeout=3.0):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception as e:
        # The URL is part of the message on purpose: when a node stops
        # answering it is immediately clear which endpoint was stuck.
        raise type(e)("%s (%s)" % (e, url)) from e


def get(m, nid, path, timeout=2.0):
    return http(m.url(nid) + path, timeout=timeout)


def post(m, nid, path, body, timeout=3.0):
    result = http(m.url(nid) + path, body, timeout=timeout)
    if path in ("/write", "/safe_write"):
        mirror_write(m, nid, body)
    return result


def try_post(m, nid, path, body, timeout=3.0):
    try:
        return True, post(m, nid, path, body, timeout)
    except Exception as e:
        return False, {"error": type(e).__name__, "detail": str(e)[:160]}


def wait_for(fn, timeout=8.0, interval=0.15):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = fn()
            if last:
                return last
        except Exception:
            pass
        time.sleep(interval)
    return last


def sum_of(m, nid, player=HOT_PLAYER, prefix="lb:"):
    """Total score of one player. The key layout is <prefix><player>:<shard>."""
    d = get(m, nid, "/sum?player=%s&shards=%d&prefix=%s" % (player, SHARDS, prefix))
    return d["sum"]


def node_sums(m, player=HOT_PLAYER, nodes=DEFAULT_NODES, prefix="lb:"):
    out = {}
    for nid in nodes:
        st = m.status(nid)
        if st.get("up"):
            try:
                out["node%d" % nid] = sum_of(m, nid, player, prefix)
            except Exception:
                out["node%d" % nid] = "err"
        else:
            out["node%d" % nid] = "down"
    return out


def checksums(m, nodes=DEFAULT_NODES, prefix=""):
    """md5 over the key space of every live replica, optionally scoped by prefix."""
    out = {}
    for nid in nodes:
        st = m.status(nid)
        if st.get("up"):
            try:
                out["node%d" % nid] = get(m, nid, "/admin/checksum?prefix=%s" % prefix)["checksum"]
            except Exception:
                out["node%d" % nid] = "err"
    return out


def leaderboard_total(m, nid=1):
    """Sum of every player's score: how big the live leaderboard is right now."""
    total = 0.0
    for p in PLAYERS:
        try:
            total += float(sum_of(m, nid, p))
        except Exception:
            pass
    return total


def fmt_logs(m, nodes=(1, 2, 3, 4), limit=8):
    rows = []
    for nid in nodes:
        st = m.status(nid)
        for e in st.get("logs", [])[-limit:]:
            rows.append("[node%d %s] %s" % (
                nid, time.strftime("%H:%M:%S", time.localtime(e.get("ts", 0))), e.get("msg", "")))
    return rows


def base_result(name, title, prediction, injections, steps, metrics, guarantees,
                conclusion, verdict="PASS", chart=None, log_rows=None):
    return {"name": name, "title": title, "prediction": prediction,
            "injections": injections, "steps": steps, "metrics": metrics,
            "guarantees": guarantees, "conclusion": conclusion, "verdict": verdict,
            "chart": chart, "logs": log_rows or [],
            "finished_at": time.strftime("%Y-%m-%d %H:%M:%S")}


def wait_converged(m, nodes=DEFAULT_NODES, prefix="", timeout=25.0, interval=0.3):
    """Block until every target replica is up and reports the same md5.

    A replica that is down must not be treated as "nothing to compare", or
    the wait would end while the cluster is still inconsistent.
    """
    def probe():
        cs = checksums(m, nodes, prefix)
        if len(cs) != len(nodes):
            return None
        vals = list(cs.values())
        if not vals or any(not isinstance(v, str) for v in vals):
            return None
        if len(set(vals)) == 1:
            return True
        return None
    return bool(wait_for(probe, timeout=timeout, interval=interval))


def snapshot(m, players=(HOT_PLAYER,), prefix="lb:", nodes=DEFAULT_NODES,
              checksum_prefix="lb:p7:"):
    """Capture the live state of the cluster before a scenario starts."""
    snap = {"ts": time.time(), "players": list(players), "prefix": prefix,
            "checksum_prefix": checksum_prefix}
    snap["sums"] = {p: node_sums(m, p, nodes, prefix) for p in players}
    snap["checksums"] = checksums(m, nodes, checksum_prefix)
    snap["stats"] = {}
    for nid in nodes:
        st = m.status(nid)
        snap["stats"]["node%d" % nid] = {
            "keys": st.get("keys", 0),
            "wal_ops": st.get("wal_ops", 0),
            "dupes": st.get("dupes_ignored", 0),
            "writes": st.get("writes_received", 0),
            "lamport": st.get("lamport", 0),
            "up": bool(st.get("up"))}
    return snap


def delta_map(base, cur):
    """Numeric difference between two node-keyed snapshots."""
    out = {"sums": {}, "stats": {}}
    for p, row in (cur.get("sums") or {}).items():
        brow = (base.get("sums") or {}).get(p, {})
        diff = {}
        for k, v in row.items():
            bv = brow.get(k)
            if isinstance(v, (int, float)) and isinstance(bv, (int, float)):
                diff[k] = v - bv
            else:
                diff[k] = None
        out["sums"][p] = diff
    for k, row in (cur.get("stats") or {}).items():
        brow = (base.get("stats") or {}).get(k, {})
        out["stats"][k] = {f: row.get(f, 0) - brow.get(f, 0)
                           for f in ("keys", "wal_ops", "dupes", "writes", "lamport")}
    return out


def clear_faults(m, nodes=(1, 2, 3, 4)):
    """Remove every leftover fault so the next scenario starts from a clean fault state."""
    for nid in nodes:
        if not m.alive(nid):
            continue
        try_post(m, nid, "/admin/fault", {"clear_faults": True, "clock_offset": 0,
                                           "conflict_mode": "logical",
                                           "ablate_cas_check": False,
                                           "drop_response_next": False})


def pause_ambient(m):
    """Stop the background traffic so a measurement can take a stable reading."""
    m.ambient_stop()


def resume_ambient(m, rate=0.2):
    """Let ordinary players keep scoring again."""
    m.ambient_start(rate)


def ensure_ready(m, prefix="lb:", timeout=25.0, sync=True, ambient=True):
    """Bring the cluster to a consistent live state without touching the data.

    Missing replicas are restarted, their WAL is replayed and no score is lost.
    Leftover fault configuration is cleared, the replicas pull whatever they
    missed, and the background traffic is switched back on so the cluster is
    genuinely busy again.

    The returned snapshot is the baseline that every later observation in the
    scenario is measured against, so it is taken over exactly the same key
    scope the scenario writes into. The consistency check itself runs over the
    whole leaderboard, because that is the live data that must not be lost.
    """
    m.ambient_stop()
    for nid in (1, 2, 3):
        if not m.alive(nid):
            m.spawn(nid)
    # A node that is up but not answering must not slip into the scenario.
    for nid in (1, 2, 3):
        if not m.alive(nid) or not m.wait_health(nid, timeout=10.0):
            raise RuntimeError("node%d did not come up, cannot start the scenario" % nid)
    clear_faults(m)
    time.sleep(0.3)
    if sync:
        for nid in (1, 2, 3):
            if m.alive(nid):
                try_post(m, nid, "/admin/sync_now", {}, timeout=8.0)
    wait_converged(m, prefix="lb:", timeout=timeout)
    wait_converged(m, prefix=prefix, timeout=timeout)
    base = snapshot(m, prefix=prefix, checksum_prefix=prefix)
    if ambient:
        m.ambient_start()
    return base


def seed_writes(m, total=24, player=HOT_PLAYER, prefix="lb:"):
    for i in range(total):
        shard = i % SHARDS
        node = shard % 3 + 1
        post(m, node, "/write", {"key": "%s%s:%d" % (prefix, player, shard),
                                 "type": "incr", "delta": 1})


def wal_count(m, nid, op_id):
    """How many times an op_id landed in the WAL of one node."""
    path = os.path.join(m.data_dir(nid), "wal.jsonl")
    if not os.path.exists(path):
        return 0
    hits = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if op_id in line:
                hits += 1
    return hits


def teardown(m, checksum_prefix="lb:p7:"):
    """Leave the cluster healthy and live for whatever runs next."""
    clear_faults(m)
    for nid in (1, 2, 3):
        if m.alive(nid):
            try_post(m, nid, "/admin/sync_now", {}, timeout=8.0)
    wait_converged(m, prefix=checksum_prefix, timeout=20.0)
    m.ambient_start()
