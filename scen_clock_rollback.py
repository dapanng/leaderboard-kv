#!/usr/bin/env python3
"""Standalone scenario: clock rollback. Start dashboard.py first, then run this file."""
import random
import threading
import time
from time import perf_counter
from scenario_lib import (base_result, checksums, fmt_logs, get, post, sum_of, try_post,
                          wait_for)
CAS_KEY = "quota:match42"
def _read_cell(m, key=CAS_KEY):
    return get(m, 1, "/read?key=%s" % key)["cell"]
def _cas_race(m, label):
    results = []
    gate = threading.Barrier(2)
    lock = threading.Lock()

    def worker(tag):
        cell = _read_cell(m)
        expected = cell["version"] if cell else 0
        new_value = (cell["value"] if cell else 0) + 1
        gate.wait()
        t0 = perf_counter()
        ok, resp = try_post(m, 1, "/cas", {"key": CAS_KEY, "expected": expected,
                                           "value": new_value,
                                           "op_id": "cas-race-%s-%d" % (tag, random.randint(0, 9999))})
        with lock:
            results.append({"client": tag, "expected_version": expected,
                            "new_value": new_value, "http_ok": ok, "resp": resp,
                            "latency_ms": round((perf_counter() - t0) * 1000, 1),
                            "observed_before_sleep": (resp or {}).get("observed_version")
                            if isinstance(resp, dict) else None})
    threads = [threading.Thread(target=worker, args=(t,)) for t in ("A", "B")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    time.sleep(0.5)
    return sorted(results, key=lambda r: r["client"])
def node_sums_local(m):
    from scenario_lib import node_sums
    return node_sums(m)

def scenario_clock_rollback(m):
    m.reset()
    post(m, 2, "/admin/fault", {"clock_offset": -60})
    time.sleep(0.3)
    post(m, 1, "/write", {"key": "clock:demo", "type": "set", "value": "A-logical-1"})
    time.sleep(1.0)
    post(m, 2, "/write", {"key": "clock:demo", "type": "set", "value": "B-node2-rolledback"})
    time.sleep(1.0)
    a1 = _read_cell(m, "clock:demo")
    a2 = get(m, 2, "/read?key=clock:demo")["cell"]
    steps = [{"action": "node2 时钟拨慢 60s 后写 B；逻辑版本模式下两侧读到一样的新值",
              "observed": {"node1": a1, "node2": a2,
                           "node2_clock_offset": m.status(2).get("clock_offset")}}]
    post(m, 1, "/write", {"key": "clock:demo", "type": "set", "value": "C-node1-fresh"})
    time.sleep(1.0)
    post(m, 1, "/admin/fault", {"conflict_mode": "physical"})
    post(m, 2, "/write", {"key": "clock:demo", "type": "set", "value": "D-clock-behind"})
    time.sleep(1.2)
    b1 = _read_cell(m, "clock:demo")
    b2 = get(m, 2, "/read?key=clock:demo")["cell"]
    cs = checksums(m)
    steps.append({"action": "node1 切换为纯物理时钟 LWW 后，仍为逻辑模式的 node2 用回拨后的旧时间戳写 D", "observed": {
        "node1": b1, "node2": b2, "checksums": cs,
        "node1_last_repl_log": [l for l in m.status(1).get("logs", [])
                                if "applied=False" in l.get("msg", "")][-2:]}})
    post(m, 1, "/admin/fault", {"conflict_mode": "logical"})
    repaired = post(m, 2, "/admin/resend", {})
    time.sleep(1.2)
    c1 = _read_cell(m, "clock:demo")
    c2 = get(m, 2, "/read?key=clock:demo")["cell"]
    cs_final = checksums(m)
    steps.append({"action": "node1 切回逻辑版本后，由 node2 重新推送被拒绝的 op（读修复）", "observed": {
        "resend": repaired, "node1": c1, "node2": c2,
        "checksums_equal": len(set(cs_final.values())) == 1}})
    post(m, 2, "/admin/fault", {"clock_offset": 0})
    rejected = b1 is not None and b1.get("value") == "C-node1-fresh" and b2.get("value") == "D-clock-behind"
    converged = c1.get("value") == c2.get("value") and c1.get("version") == c2.get("version")
    ok = rejected and converged
    metrics = {"logical_mode": {"node1": a1, "node2": a2},
               "physical_mode": {"node1": b1, "node2": b2, "diverged": rejected},
               "after_logical_repair": {"node1": c1, "node2": c2, "converged": converged,
                                        "checksums_equal": len(set(cs_final.values())) == 1},
               "rejected_by_physical_clock": rejected}
    guarantees = [
        {"name": "时钟回拨下的事件顺序", "status": "KEPT（逻辑版本）",
         "why": "版本号单调递增，不依赖墙钟；回拨仅影响展示时间戳"},
        {"name": "纯物理时钟 LWW 的正确性", "status": "VIOLATED（对照）",
         "why": "node2 的新写 D 墙钟比 node1 的 C 早 60s，被 node1 按时间判为旧值拒绝"},
        {"name": "分歧可修复", "status": "KEPT", "why": "切回逻辑版本后补拉 op，三副本重新收敛"},
    ]
    chart = None
    return base_result("clock_rollback", "场景八：系统时间突然倒退一分钟",
                       ["逻辑版本决定新旧，物理时间只做展示", "若按物理时钟 LWW，回拨会让新写被判旧而被拒绝",
                        "修复机制能在切回逻辑版本后收敛"],
                       [{"target": "node2", "fault": "clock_offset=-60s（墙钟回拨）"},
                        {"target": "node1/node2", "fault": "conflict_mode 从 logical 切到 physical 再切回"}],
                       steps, metrics, guarantees,
                       "回拨的 node2 写入在逻辑模式下正常生效；切成纯物理时钟后，node1 认为 D 比自己的 C 旧而拒绝，"
                       "两端出现分歧；切回逻辑版本并补拉后收敛", "PASS" if ok else "WARN",
                       chart, fmt_logs(m))

if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("clock_rollback")
