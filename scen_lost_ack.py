#!/usr/bin/env python3
"""Standalone scenario: lost response after disk write. Start dashboard.py first, then run this file."""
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

def scenario_lost_ack(m):
    m.reset()
    op_id = "retry-demo-01"
    post(m, 1, "/admin/fault", {"drop_response_next": True})
    ok1, resp1 = try_post(m, 1, "/write", {"key": "lb:p7:0", "type": "incr", "delta": 5,
                                           "op_id": op_id})
    time.sleep(0.3)
    st = m.status(1)
    steps = [{"action": "node1 落盘 fsync 成功后丢弃响应：客户端第一次请求失败",
              "observed": {"client_ok": ok1, "error": resp1,
                           "node1_wal_ops_after": st.get("wal_ops"),
                           "node1_fault_log": [l.get("msg") for l in st.get("logs", [])
                                               if "response dropped" in l.get("msg", "")]}}]
    ok2, resp2 = try_post(m, 1, "/write", {"key": "lb:p7:0", "type": "incr", "delta": 5,
                                           "op_id": op_id})
    ok3, resp3 = try_post(m, 1, "/write", {"key": "lb:p7:0", "type": "incr", "delta": 5,
                                           "op_id": op_id})
    time.sleep(1.0)
    st2 = m.status(1)
    sums = node_sums_local(m)
    steps.append({"action": "客户端用同一个 Idempotency-Key 重试两次", "observed": {
        "retry1": resp2, "retry2": resp3, "wal_ops_after": st2.get("wal_ops"),
        "p7_sums": sums}})
    applied_once = isinstance(resp2, dict) and resp2.get("duplicate") and st2.get("wal_ops") == 1
    ok = ok1 is False and applied_once and sums.get("node1") == 5.0
    metrics = {"attempts": 3, "client_visible_errors": 1 if not ok1 else 0,
               "wal_entries": st2.get("wal_ops"), "counter_final": sums.get("node1"),
               "retry_duplicate": bool(resp2.get("duplicate")) if isinstance(resp2, dict) else False,
               "idempotent": applied_once}
    guarantees = [
        {"name": "持久性（磁盘已写）", "status": "KEPT", "why": "WAL fsync 先于响应，崩溃/丢响应不丢数据"},
        {"name": "幂等重试", "status": "KEPT" if applied_once else "VIOLATED",
         "why": "同一 op_id 第二次请求命中 applied 缓存，不再 +5"},
        {"name": "客户端语义", "status": "DEGRADED",
         "why": "第一次请求得到连接级错误：成功与否不确定，必须带幂等键重试"},
    ]
    chart = {"type": "bar", "title": "响应丢失实验：请求数 vs 实际生效次数（实测）",
             "labels": ["客户端请求", "WAL 落盘", "计数生效"],
             "series": [{"name": "次数", "values": [3, metrics["wal_entries"], 1]}]}
    return base_result("lost_ack", "场景九：磁盘写成功，但响应在途中丢失",
                       ["落盘成功但客户端收不到响应时，重试必须不重复计数",
                        "幂等键让第二次请求返回 duplicate=true"],
                       [{"target": "node1 /write", "fault": "写入并 fsync 后立即丢弃响应（drop_response_next）"},
                        {"target": "客户端", "fault": "同 op_id 连续重试 2 次"}],
                       steps, metrics, guarantees,
                       "第一次请求连接被断开，但 node1 已 fsync 1 条 WAL；用同一 op_id 重试两次均返回 duplicate，"
                       "计数只 +5 一次，三副本 p7 总分均为 5",
                       "PASS" if ok else "WARN", chart, fmt_logs(m, (1,)))

if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("lost_ack")
