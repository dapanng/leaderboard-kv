#!/usr/bin/env python3
"""Run one scenario by name: python experiments/run_one.py <scenario_name>.

The dashboard is used when it is up. When it is not, a temporary cluster is
started on ports 7101-7104 so a scenario file can always be run on its own.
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


def call(path, body=None, timeout=300):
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


def open_browser(url):
    """Show the live leaderboard and the result page without blocking a run."""
    try:
        import webbrowser
        webbrowser.open(url, new=2)
    except Exception:
        pass


def run_via_dashboard(name):
    t0 = time.time()
    log("INFO", "scenario start name=%s via=dashboard" % name)
    # Open the live leaderboard first: the ranking moves while the fault runs.
    open_browser(BASE + "/")
    try:
        res = call("/api/scenario/" + name, {}, timeout=300)
    except Exception as e:
        log("ERROR", "scenario failed name=%s detail=%s" % (name, e))
        return None
    log("PASS" if res.get("verdict") == "PASS" else "WARN",
        "scenario done name=%s verdict=%s elapsed=%.1fs" %
        (name, res.get("verdict"), time.time() - t0))
    path = os.path.join(ROOT, "results", name + ".json")
    log("INFO", "result written path=%s" % path)
    # Open the real result page so the browser shows the measured outcome.
    open_browser(BASE + "/results.html?name=" + name)
    return res


def run_standalone(name):
    """Start a throwaway cluster on 7101-7104 and run the scenario on it."""
    from cluster import STANDALONE_PORTS, Manager
    import scenarios

    fn = scenarios.SCENARIOS.get(name)
    if not fn:
        log("ERROR", "unknown scenario name=%s" % name)
        return None

    m = Manager(ports=STANDALONE_PORTS, data_sub="data_standalone", log_sub="logs_standalone")
    t0 = time.time()
    log("INFO", "scenario start name=%s via=standalone ports=7101-7104" % name)
    try:
        for nid in (1, 2, 3):
            m.spawn(nid)
        m.seed_demo_scores()
        res = fn(m)
    except Exception as e:
        log("ERROR", "scenario failed name=%s detail=%s" % (name, e))
        return None
    finally:
        m.ambient_stop()
        m.shutdown()
    path = os.path.join(ROOT, "results", name + ".json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    log("PASS" if res.get("verdict") == "PASS" else "WARN",
        "scenario done name=%s verdict=%s elapsed=%.1fs" %
        (name, res.get("verdict"), time.time() - t0))
    log("INFO", "result written path=%s" % path)
    return res


def run(name):
    """Run one scenario and save results/<name>.json."""
    if dashboard_up():
        return run_via_dashboard(name)
    log("INFO", "dashboard not reachable; starting a temporary cluster instead")
    log("INFO", "no web page in this mode; run 'python dashboard.py' first to watch the live leaderboard")
    return run_standalone(name)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        log("ERROR", "usage: python experiments/run_one.py <scenario_name>")
        sys.exit(1)
    run(sys.argv[1])
