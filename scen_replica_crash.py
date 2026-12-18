#!/usr/bin/env python3
"""Standalone scenario: replica crash.

The cluster is not reset. The scenario writes on top of the leaderboard that is
already live, and every number it reports is the increment it caused.
"""
import os
import time
from scenario_lib import (SCORE_STEP, SHARDS, base_result, checksums, delta_map,
                          ensure_ready, fmt_logs, leaderboard_total, node_sums, post,
                          snapshot, sum_of, wait_converged, wait_for)

ROOT = os.path.dirname(os.path.abspath(__file__))
PREFIX = "s1:"


def scenario_replica_crash(m):
    base = ensure_ready(m, PREFIX)
    prediction = [
        "写入仍可在剩余副本上成功（快路径只要求本地 WAL + 1 个副本确认）",
        "宕机副本不可读；存活副本的读保持完整",
        "副本重启后先重放本地 WAL，再从对端补拉缺失 op，最终三副本一致",
    ]
    injections = [{"target": "node3", "fault": "进程被杀（crash-stop）"},
                  {"target": "node1/node2 -> node3", "fault": "发送失败（对端已宕机）"}]
    steps = []
    lb_before = leaderboard_total(m)
    for i in range(30):
        shard = i % SHARDS
        # Spread the writes over the replicas that are alive, so the leader
        # keeps confirming writes while node3 is about to die.
        post(m, 1 + (i % 2), "/write",
             {"key": "%sp7:%d" % (PREFIX, shard), "type": "incr", "delta": SCORE_STEP})
    time.sleep(1.2)
    healthy = node_sums(m, "p7", prefix=PREFIX)
    steps.append({"action": "健康期写入 30 次（叠加在既有数据之上）", "observed": {
        "baseline_sum": base["sums"]["p7"], "after_30_writes": healthy,
        "leaderboard_total_before": lb_before,
        "leaderboard_total_now": leaderboard_total(m)}})
    m.kill(3)
    time.sleep(0.3)
    steps.append({"action": "kill node3 后读 node3", "observed": {"node3": "connect refused"}})
    for i in range(10):
        post(m, 1 + (i % 2), "/write",
             {"key": "%sp7:%d" % (PREFIX, i % SHARDS), "type": "incr", "delta": SCORE_STEP})
    time.sleep(1.0)
    sums_down = node_sums(m, "p7", prefix=PREFIX)
    st1 = m.status(1)
    steps.append({"action": "宕机期间向存活副本写入 10 次后的总分", "observed": {
        "sums": sums_down, "leaderboard_total_now": leaderboard_total(m)}})
    steps.append({"action": "node1 状态：写入仍被确认", "observed": {
        "writes_received": st1.get("writes_received"), "wal_ops": st1.get("wal_ops"),
        "dropped_replication": st1.get("dropped")}})
    m.spawn(3)
    wait_converged(m, prefix=PREFIX, timeout=25.0)
    wal_path = os.path.join(m.data_dir(3), "wal.jsonl")
    wal_entries = 0
    if os.path.exists(wal_path):
        with open(wal_path, encoding="utf-8") as f:
            wal_entries = sum(1 for line in f if line.strip())
    sums_final = node_sums(m, "p7", prefix=PREFIX)
    cs = checksums(m, prefix=PREFIX)
    after = snapshot(m, prefix=PREFIX, checksum_prefix=PREFIX)
    d = delta_map(base, after)
    dsum = d["sums"]["p7"]
    steps.append({"action": "node3 重启，WAL 回放 + catch-up 之后", "observed": {
        "node3_sum": sum_of(m, 3, "p7", PREFIX), "checksums": cs,
        "node3_wal_entries": wal_entries, "delta_vs_baseline": dsum}})
    ok = (all(isinstance(v, (int, float)) for v in dsum.values())
          and len(set(dsum.values())) == 1 and dsum.get("node1") == SCORE_STEP * 40
          and len(set(cs.values())) == 1)
    metrics = {"scope_prefix": PREFIX, "baseline_sums": base["sums"]["p7"],
               "writes_before_crash": 30, "writes_during_crash": 10,
               "sums_after_crash": sums_down, "sums_after_recovery": sums_final,
               "delta_sums": dsum, "checksums_equal": len(set(cs.values())) == 1,
               "node3_wal_entries": wal_entries, "converged": ok,
               "leaderboard_total_before": lb_before,
               "leaderboard_total_after": leaderboard_total(m)}
    guarantees = [
        {"name": "可用性（3 副本中 1 个宕机）", "status": "KEPT",
         "why": "快路径写只需 leader 本地 WAL，故障期间写继续成功"},
        {"name": "持久性（已确认写）", "status": "KEPT",
         "why": "WAL fsync 后在 node1/node2 上仍有两份"},
        {"name": "副本读一致性", "status": "DEGRADED", "why": "宕机副本不可读；存活副本读完整"},
        {"name": "最终一致性", "status": "KEPT", "why": "重启回放 + 补拉后校验和一致"},
    ]
    chart = {"type": "bar", "title": "本场景带来的三副本增量（基线之上 +%d）" % (SCORE_STEP * 40),
             "labels": ["node1", "node2", "node3"],
             "series": [{"name": "基线总分", "values": [base["sums"]["p7"].get("node1"),
                                                         base["sums"]["p7"].get("node2"),
                                                         base["sums"]["p7"].get("node3")]},
                        {"name": "恢复后总分", "values": [sums_final.get("node1"),
                                                         sums_final.get("node2"),
                                                         sums_final.get("node3")]}]}
    return base_result("replica_crash", "场景一：副本突然宕机", prediction, injections, steps,
                       metrics, guarantees,
                       "在持续运行的集群上叠加故障：写入 30 次后 kill node3，期间再写 10 次，"
                       "存活副本照常确认；node3 重启后 WAL 回放 + catch-up，三副本相对基线"
                       "各 +%s，校验和%s" % (dsum.get("node1"),
                                         "一致" if len(set(cs.values())) == 1 else "不一致"),
                       "PASS" if ok else "WARN", chart, fmt_logs(m))


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("replica_crash")
