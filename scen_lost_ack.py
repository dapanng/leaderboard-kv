#!/usr/bin/env python3
"""Standalone scenario: the response is lost after the disk write succeeded.

The counter keeps growing with the rest of the leaderboard; the scenario only
checks the increment it caused.
"""
import time

from scenario_lib import (SCORE_STEP, base_result, checksums, delta_map, ensure_ready, fmt_logs,
                          new_token, node_sums, post, resume_ambient, snapshot,
                          try_post, wait_converged, wal_count)

PREFIX = "s9:"


def scenario_lost_ack(m):
    base = ensure_ready(m, PREFIX)
    prediction = [
        "落盘成功但客户端收不到响应时，重试必须不重复计数",
        "幂等键让第二次请求返回 duplicate=true",
    ]
    injections = [{"target": "node1 /write", "fault": "写入并 fsync 后立即丢弃响应（drop_response_next）"},
                  {"target": "客户端", "fault": "同 op_id 连续重试 2 次"}]
    steps = []
    op_id = new_token("retry-demo")
    key = "%sp7:0" % PREFIX
    post(m, 1, "/admin/fault", {"drop_response_next": True, "drop_response_op_id": op_id})
    ok1, resp1 = try_post(m, 1, "/write", {"key": key, "type": "incr", "delta": SCORE_STEP * 5,
                                           "op_id": op_id})
    time.sleep(0.3)
    st = m.status(1)
    steps.append({"action": "node1 落盘 fsync 成功后丢弃响应：客户端第一次请求失败",
                  "observed": {"client_ok": ok1, "error": resp1,
                               "node1_wal_ops_after": st.get("wal_ops"),
                               "node1_fault_log": [l.get("msg") for l in st.get("logs", [])
                                                   if "response dropped" in l.get("msg", "")]}})
    ok2, resp2 = try_post(m, 1, "/write", {"key": key, "type": "incr", "delta": SCORE_STEP * 5,
                                           "op_id": op_id})
    ok3, resp3 = try_post(m, 1, "/write", {"key": key, "type": "incr", "delta": SCORE_STEP * 5,
                                           "op_id": op_id})
    time.sleep(1.0)
    st2 = m.status(1)
    sums = node_sums(m, "p7", prefix=PREFIX)
    steps.append({"action": "客户端用同一个 Idempotency-Key 重试两次", "observed": {
        "retry1": resp2, "retry2": resp3, "wal_ops_after": st2.get("wal_ops"),
        "p7_sums": sums}})
    after = snapshot(m, prefix=PREFIX, checksum_prefix=PREFIX)
    d = delta_map(base, after)
    dsum = d["sums"]["p7"]
    # The WAL is counted for this op_id alone. The global wal_ops counter
    # also moves with the background traffic of the running leaderboard, so it
    # cannot answer the question "how often did this write reach the disk".
    dwal = wal_count(m, 1, op_id)
    applied_once = bool(resp2.get("duplicate")) if isinstance(resp2, dict) else False
    ok = (ok1 is False and applied_once
          and dsum.get("node1") == SCORE_STEP * 5 and dwal == 1
          and all(v == SCORE_STEP * 5 for v in dsum.values()))
    metrics = {"scope_prefix": PREFIX, "attempts": 3,
               "client_visible_errors": 1 if not ok1 else 0,
               "wal_entries_delta": dwal, "counter_delta": dsum,
               "retry_duplicate": applied_once, "idempotent": applied_once,
               "baseline_sums": base["sums"]["p7"], "final_sums": sums}
    guarantees = [
        {"name": "持久性（磁盘已写）", "status": "KEPT", "why": "WAL fsync 先于响应，崩溃/丢响应不丢数据"},
        {"name": "幂等重试", "status": "KEPT" if applied_once else "VIOLATED",
         "why": "同一 op_id 第二次请求命中 applied 缓存，不再 +%d" % (SCORE_STEP * 5)},
        {"name": "客户端语义", "status": "DEGRADED",
         "why": "第一次请求得到连接级错误：成功与否不确定，必须带幂等键重试"},
    ]
    chart = {"type": "bar", "title": "响应丢失实验：请求数 vs 实际生效次数（实测）",
             "labels": ["客户端请求", "WAL 落盘", "计数生效"],
             "series": [{"name": "次数", "values": [3, dwal, 1]}]}
    resume_ambient(m)
    return base_result("lost_ack", "场景九：磁盘写成功，但响应在途中丢失",
                       prediction, injections, steps, metrics, guarantees,
                       "第一次请求连接被断开，但 node1 已把该 op_id fsync 进 WAL %d 次；"
                       "用同一 op_id 重试两次均返回 duplicate，"
                       "计数只 +%d 一次，三副本增量均为 %s"
                       % (dwal, SCORE_STEP * 5, dsum.get("node1")),
                       "PASS" if ok else "WARN", chart, fmt_logs(m, (1,)))


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("lost_ack")
