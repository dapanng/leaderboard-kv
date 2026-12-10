#!/usr/bin/env python3
"""Run one scenario by name: python experiments/run_one.py <scenario_name>.

A standalone scenario file can also be run directly, e.g. python scen_hot_key.py.
"""
import json
import os
import sys
import time
import urllib.request

try:
    from .logutil import log
except ImportError:
    from logutil import log

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "http://127.0.0.1:9000"


def call(path, body=None, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def run(name):
    """Run one scenario through dashboard API and save results/<name>.json."""
    try:
        call("/api/status", timeout=2)
    except Exception:
        log("ERROR", "dashboard not reachable; start it first with python dashboard.py")
        return None
    t0 = time.time()
    log("INFO", "scenario start name=%s" % name)
    try:
        res = call("/api/scenario/" + name, {}, timeout=300)
        log("PASS" if res.get("verdict") == "PASS" else "WARN",
            "scenario done name=%s verdict=%s elapsed=%.1fs" %
            (name, res.get("verdict"), time.time() - t0))
        path = os.path.join(ROOT, "results", name + ".json")
        log("INFO", "result written path=%s" % path)
        return res
    except Exception as e:
        log("ERROR", "scenario failed name=%s detail=%s" % (name, e))
        return None


if __name__ == "__main__":
    if len(sys.argv) < 2:
        log("ERROR", "usage: python experiments/run_one.py <scenario_name>")
        sys.exit(1)
    run(sys.argv[1])
