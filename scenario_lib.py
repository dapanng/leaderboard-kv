#!/usr/bin/env python3
"""Shared helpers for scenarios: HTTP calls, cluster views, and result structure."""
import json
import time
import urllib.request

SHARDS = 8


def http(url, body=None, timeout=3.0):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def get(m, nid, path, timeout=2.0):
    return http(m.url(nid) + path, timeout=timeout)


def post(m, nid, path, body, timeout=3.0):
    return http(m.url(nid) + path, body, timeout=timeout)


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


def sum_of(m, nid, player="p7"):
    d = get(m, nid, "/sum?player=%s&shards=%d" % (player, SHARDS))
    return d["sum"]


def node_sums(m, player="p7", nodes=(1, 2, 3)):
    out = {}
    for nid in nodes:
        st = m.status(nid)
        if st.get("up"):
            try:
                out["node%d" % nid] = sum_of(m, nid, player)
            except Exception:
                out["node%d" % nid] = "err"
        else:
            out["node%d" % nid] = "down"
    return out


def checksums(m, nodes=(1, 2, 3)):
    out = {}
    for nid in nodes:
        st = m.status(nid)
        if st.get("up"):
            try:
                out["node%d" % nid] = get(m, nid, "/admin/checksum")["checksum"]
            except Exception:
                out["node%d" % nid] = "err"
    return out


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


def seed_writes(m, total=24, player="p7"):
    for i in range(total):
        shard = i % SHARDS
        node = shard % 3 + 1
        post(m, node, "/write", {"key": "lb:%s:%d" % (player, shard), "type": "incr", "delta": 1})
