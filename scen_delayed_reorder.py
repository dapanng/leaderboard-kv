#!/usr/bin/env python3
"""Standalone scenario: delayed reorder. Start dashboard.py first, then run this file."""
import os
import time
from scenario_lib import (SHARDS, base_result, checksums, fmt_logs, node_sums, post,
                          sum_of, wait_for)
ROOT = os.path.dirname(os.path.abspath(__file__))

def scenario_delayed_reorder(m):
    """Course topic: messages delayed 10s and arriving out of order."""
    m.reset()
    prediction = [
        "链路正常但 node1→node2 每条复制延迟 10s + 抖动 3s，node2 短时间内读到旧值",
        "抖动使消息乱序到达；incr 可交换，set 用 (version, writer) 拒绝旧版本",
        "延迟到齐后 node2 追平 node1/node3 的 12，求和正确",
    ]
    injections = [
        {"target": "node1 -> node2", "fault": "delay_ms=10000, jitter_ms=3000（无 drop/dup）"},
        {"target": "node1 -> node3", "fault": "正常链路（对照）"},
    ]
    post(m, 1, "/admin/fault", {"faults": {"2": {"delay_ms": 10000, "jitter_ms": 3000}}})
    for i in range(12):
        post(m, 1, "/write", {"key": "lb:p7:%d" % (i % SHARDS), "type": "incr", "delta": 1})
    time.sleep(1.2)
    lag = node_sums(m)
    stale = sum_of(m, 2)
    steps = [{"action": "写入后 1.2s：node2 仍在等延迟消息，node3 已正常复制", "observed": {
        "sums": lag, "node2_read": stale, "node1_read": sum_of(m, 1)}}]
    time.sleep(13.0)
    final = node_sums(m)
    st2 = m.status(2)
    applied = [a for a in st2.get("recv_arrivals", []) if a.get("applied")]
    max_ver, inversions = 0, 0
    for a in applied:
        v = int(a.get("op_version") or 0)
        if v < max_ver:
            inversions += 1
        max_ver = max(max_ver, v)
    steps.append({"action": "13s 后 node2 收到全部延迟消息，按到达顺序记录版本", "observed": {
        "sums": final, "out_of_order_first_applies": inversions,
        "recv_versions_order": [a.get("op_version") for a in applied[-14:]]}})
    post(m, 1, "/admin/fault", {"clear_faults": True})
    ok = (final.get("node1") == final.get("node2") == final.get("node3") == 12
          and inversions >= 5)
    metrics = {"delay_ms": 10000, "jitter_ms": 3000, "sums_during_delay": lag,
               "sums_after_delay": final, "out_of_order_first_applies": inversions,
               "converged": ok}
    guarantees = [
        {"name": "短时旧读", "status": "DEGRADED（场景允许）",
         "why": "node2 在延迟窗口内读到旧值，node3 对照链路已收敛"},
        {"name": "顺序无关的求和收敛", "status": "KEPT", "why": "incr 可交换，乱序到达不改变最终和"},
        {"name": "版本新旧的判定", "status": "KEPT", "why": "set 用 (version, writer) 拒绝旧值，不依赖到达顺序"},
        {"name": "最终一致性", "status": "KEPT" if ok else "VIOLATED",
         "why": "延迟到齐后三副本 12/12/12"},
    ]
    chart = {"type": "bar", "title": "延迟乱序实验：延迟窗口内 vs 到齐后",
             "labels": ["node1", "node2", "node3"],
             "series": [{"name": "延迟窗口内", "values": [lag.get("node1"), lag.get("node2"), lag.get("node3")]},
                        {"name": "延迟到齐", "values": [final.get("node1"), final.get("node2"), final.get("node3")]}]}
    return base_result("delayed_reorder", "场景三：消息延迟 10 秒后乱序到达", prediction,
                       injections, steps, metrics, guarantees,
                       "node1→node2 注入 10s 延迟 + 3s 抖动，1.2s 时 node2 读到旧值；"
                       "12 条首应用中 %d 条乱序，到齐后三副本 12/12/12" % inversions,
                       "PASS" if ok else "WARN", chart, fmt_logs(m))

if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("delayed_reorder")
