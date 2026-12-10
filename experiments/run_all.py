#!/usr/bin/env python3
"""Run all 9 scenarios via dashboard API. Results are written to results/*.json.

Usage:
    python dashboard.py            # terminal 1
    python experiments/run_all.py  # terminal 2
"""
import json
import os
import time
import urllib.request

try:
    from .logutil import log
except ImportError:
    from logutil import log

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "http://127.0.0.1:9000"
ORDER = ["replica_crash", "partition_dup", "delayed_reorder", "restart_memory_loss",
         "migration_crash", "hot_key", "cas_race", "clock_rollback", "lost_ack"]


def call(path, body=None, timeout=180):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def main():
    log("INFO", "reset cluster")
    call("/api/reset", {})
    summary = []
    for name in ORDER:
        t0 = time.time()
        log("INFO", "scenario start name=%s" % name)
        try:
            res = call("/api/scenario/" + name, {}, timeout=300)
            log("PASS" if res.get("verdict") == "PASS" else "WARN",
                "scenario done name=%s verdict=%s elapsed=%.1fs" %
                (name, res.get("verdict"), time.time() - t0))
            summary.append({"name": name, "verdict": res.get("verdict"),
                            "conclusion": res.get("conclusion")})
        except Exception as e:
            log("ERROR", "scenario failed name=%s detail=%s" % (name, e))
            summary.append({"name": name, "verdict": "ERROR", "conclusion": str(e)})
    path = os.path.join(ROOT, "results", "summary.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    log("INFO", "results written path=%s" % path)


if __name__ == "__main__":
    main()
