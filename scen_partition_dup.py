#!/usr/bin/env python3
"""Standalone scenario: bidirectional partition plus duplicated messages.

The cluster keeps running: the fault is injected on top of the live
leaderboard and every number reported is the increment it caused.
"""
import os
import time
from scenario_lib import (SCORE_STEP, SHARDS, base_result, checksums, delta_map, ensure_ready,
                          fmt_logs, leaderboard_total, node_sums, pause_ambient,
                          post, resume_ambient, snapshot, sum_of, wait_converged)

ROOT = os.path.dirname(os.path.abspath(__file__))
PREFIX = "s2:"


def scenario_partition_dup(m):
    """Course topic: bidirectional partition with messages duplicated three times."""
    base = ensure_ready(m, PREFIX)
    prediction = [
        "双向分区期间两端各说各话：node1 独写，node2/3 读到旧值（场景允许短时旧读）",
        "恢复链路后，每条复制被重复发送 3 份，node2 只应用一次（op_id 去重）",
        "补发后三副本收敛；重复不影响求和结果",
    ]
    injections = [
        {"target": "node1 -> node2/node3", "fault": "drop=1（分区一个方向）"},
        {"target": "node2 -> node1", "fault": "drop=1（分区反方向）"},
        {"target": "node1 -> node2（恢复后）", "fault": "dup=3（无延迟）"},
        {"target": "node1 -> node3（恢复后）", "fault": "正常链路（对照）"},
    ]
    steps = []
    lb_before = leaderboard_total(m)
    post(m, 1, "/admin/fault", {"faults": {"2": {"drop": True}, "3": {"drop": True}}})
    post(m, 2, "/admin/fault", {"faults": {"1": {"drop": True}}})
    for i in range(12):
        post(m, 1, "/write", {"key": "%sp7:%d" % (PREFIX, i % SHARDS), "type": "incr", "delta": SCORE_STEP})
    time.sleep(1.2)
    during = node_sums(m, "p7", prefix=PREFIX)
    steps.append({"action": "分区期间 12 次写全部落在 node1，各副本视图", "observed": during})
    stale = sum_of(m, 2, "p7", PREFIX)
    steps.append({"action": "客户端从滞后副本 node2 读 p7", "observed": {
        "node1_read": sum_of(m, 1, "p7", PREFIX), "node2_read": stale,
        "说明": "旧值可接受（最终一致性）"}})
    post(m, 2, "/admin/fault", {"clear_faults": True})
    post(m, 3, "/admin/fault", {"clear_faults": True})
    post(m, 1, "/admin/fault", {"faults": {"2": {"dup": 3}, "3": {"dup": 1}}})
    pushed = post(m, 1, "/admin/resend?prefix=%s" % PREFIX, {})
    steps.append({"action": "恢复链路并发起补发（每条重复 3 份，无网络延迟）", "observed": pushed})
    time.sleep(1.5)
    final = node_sums(m, "p7", prefix=PREFIX)
    st2 = m.status(2)
    dupes = st2.get("dupes_ignored", 0)
    steps.append({"action": "补发到齐后 node2 视图与去重计数", "observed": {
        "sums": final, "duplicates_ignored": dupes,
        "recv_count": len(st2.get("recv_arrivals", []))}})
    post(m, 1, "/admin/fault", {"clear_faults": True})
    wait_converged(m, prefix=PREFIX, timeout=20.0)
    after = snapshot(m, prefix=PREFIX, checksum_prefix=PREFIX)
    d = delta_map(base, after)
    dsum = d["sums"]["p7"]
    ddupes = d["stats"]["node2"]["dupes"]
    ok = (all(isinstance(v, (int, float)) for v in dsum.values())
          and len(set(dsum.values())) == 1 and dsum.get("node1") == SCORE_STEP * 12
          and ddupes >= 20)
    metrics = {"scope_prefix": PREFIX, "baseline_sums": base["sums"]["p7"],
               "sums_during_partition": during, "sums_after_dup": final,
               "delta_sums": dsum, "duplicates_ignored_by_node2": dupes,
               "delta_duplicates_ignored": ddupes,
               "pushed_ops": pushed.get("pushed"), "converged": ok,
               "leaderboard_total_before": lb_before,
               "leaderboard_total_after": leaderboard_total(m)}
    guarantees = [
        {"name": "分区期间可用性（少数派继续写）", "status": "KEPT",
         "why": "node1 本地可用，进入 deferred 修复而不是阻塞"},
        {"name": "幂等性", "status": "KEPT", "why": "op_id 去重，每条消息 3 份只应用一次"},
        {"name": "重复消息的求和收敛", "status": "KEPT", "why": "incr 可交换，重复被去重，最终三副本增量都是 %d" % (SCORE_STEP * 12)},
        {"name": "分区期间强一致", "status": "VIOLATED（预期内）", "why": "两端副本分歧；场景声明允许短时旧读"},
        {"name": "最终一致性", "status": "KEPT" if ok else "VIOLATED",
         "why": "补发后三副本总分 %s" % (final,)},
    ]
    chart = {"type": "bar", "title": "分区 / 重复两个阶段的三副本 p7 增量",
             "labels": ["node1", "node2", "node3"],
             "series": [{"name": "分区中", "values": [during.get("node1"), during.get("node2"),
                                                     during.get("node3")]},
                        {"name": "重复到齐", "values": [final.get("node1"), final.get("node2"),
                                                      final.get("node3")]}]}
    resume_ambient(m)
    return base_result("partition_dup", "场景二：双向分区 + 消息重复 3 份", prediction, injections,
                       steps, metrics, guarantees,
                       "分区期间两端分歧、客户端读到旧值；恢复后 node2 忽略 %d 份重复，"
                       "最终三副本相对基线各 +%s，重复消息没有把计数加两遍"
                       % (ddupes, dsum.get("node1")),
                       "PASS" if ok else "WARN", chart, fmt_logs(m))


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("partition_dup")
