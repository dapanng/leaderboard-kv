#!/usr/bin/env python3
"""Run all 9 scenarios. Results are written to results/*.json.

The cluster is never reset: every scenario starts from the leaderboard that is
already running, injects its fault on top of it, and reports the increment.

Two ways to run:
    python dashboard.py            # terminal 1, the live cluster with its web page
    python experiments/run_all.py  # terminal 2, drives the 9 scenarios

When the dashboard is up it owns the cluster and the scenarios are driven
through it. When it is not up, this script starts a cluster of its own on ports
7101-7104 and runs the same scenarios against it, so the whole experiment can
be repeated from a single terminal.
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
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from experiments.transcript import (SCENARIO_ORDER, format_summary,  # noqa: E402
                                    write_transcript)

ORDER = SCENARIO_ORDER
RUN_LOG_DIR = os.path.join(ROOT, "logs", "run")


def call(path, body=None, timeout=180):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def dashboard_up():
    try:
        call("/api/status", timeout=2)
        return True
    except Exception:
        return False


def save_result(name, res):
    path = os.path.join(ROOT, "results", name + ".json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    return path


def run_via_dashboard():
    """Drive the cluster that the dashboard already owns."""
    summary = []
    log("INFO", "cluster keeps running across scenarios; no reset is performed")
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
    return summary


def run_standalone():
    """Start a cluster of our own and run every scenario on it."""
    from cluster import STANDALONE_PORTS, Manager
    import scenarios

    m = Manager(ports=STANDALONE_PORTS, data_sub="data_standalone",
                log_sub="logs_standalone")
    summary = []
    log("INFO", "cluster keeps running across scenarios; no reset is performed")
    try:
        for nid in (1, 2, 3):
            m.spawn(nid)
        m.seed_demo_scores()
        for i, name in enumerate(ORDER, 1):
            t0 = time.time()
            log("INFO", "scenario start name=%s" % name)
            try:
                res = scenarios.SCENARIOS[name](m)
                save_result(name, res)
                write_transcript(name, res, RUN_LOG_DIR, i, len(ORDER))
                log("PASS" if res.get("verdict") == "PASS" else "WARN",
                    "scenario done name=%s verdict=%s elapsed=%.1fs" %
                    (name, res.get("verdict"), time.time() - t0))
                summary.append({"name": name, "verdict": res.get("verdict"),
                                "conclusion": res.get("conclusion")})
            except Exception as e:
                log("ERROR", "scenario failed name=%s detail=%s" % (name, e))
                summary.append({"name": name, "verdict": "ERROR", "conclusion": str(e)})
    finally:
        m.ambient_stop()
        m.shutdown()
    return summary


def main():
    if dashboard_up():
        log("INFO", "using the cluster of the running dashboard on 9000")
        summary = run_via_dashboard()
    else:
        log("INFO", "dashboard not reachable; starting a temporary cluster on 7101-7104")
        summary = run_standalone()

    path = os.path.join(ROOT, "results", "summary.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    log("INFO", "results written path=%s" % path)

    os.makedirs(RUN_LOG_DIR, exist_ok=True)
    spath = os.path.join(RUN_LOG_DIR, "summary.txt")
    with open(spath, "w", encoding="utf-8") as f:
        f.write(format_summary(summary))
    log("INFO", "summary transcript path=%s" % spath)

    ok = sum(1 for r in summary if r.get("verdict") == "PASS")
    log("PASS" if ok == len(summary) else "WARN",
        "%d/%d scenarios passed" % (ok, len(summary)))


if __name__ == "__main__":
    main()
