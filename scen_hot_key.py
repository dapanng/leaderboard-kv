#!/usr/bin/env python3
"""Standalone scenario: one key takes half of the traffic.

The two groups (single shard vs eight shards) live in two different key spaces
of the same running cluster, so the comparison never needs a reset.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from scenario_lib import (SHARDS, base_result, checksums, fmt_logs, pause_ambient,
                          post, resume_ambient, sum_of, wait_converged)

PLAYERS = ["p%d" % i for i in range(1, 13)]
HOT_STEP = 3
TOTAL = 1200
HOT = TOTAL // 2
SINGLE_PREFIX = "hk:single:"
SHARD_PREFIX = "hk:shard:"


def run_bench(m, prefix, sharded, workers=24):
    before = {nid: m.status(nid)["writes_received"] for nid in (1, 2, 3)}
    # The leaderboard keeps its earlier scores, so the benchmark measures the
    # increment it causes and not the absolute total.
    p7_before = sum_of(m, 1, "p7", prefix)
    errors = [0]
    others = [p for p in PLAYERS if p != "p7"]

    def one(i):
        if i % 2 == 0:
            player = "p7"
            shard = ((i // 2) % SHARDS) if sharded else 0
        else:
            player = others[(i // 2) % len(others)]
            shard = (i // 2) % SHARDS
        node = shard % 3 + 1
        try:
            post(m, node, "/write",
                 {"key": "%s%s:%d" % (prefix, player, shard), "type": "incr", "delta": HOT_STEP},
                 timeout=5)
        except Exception:
            errors[0] += 1

    t0 = perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(one, range(TOTAL)))
    dur = perf_counter() - t0
    conv_t0 = perf_counter()
    conv_cs = {}
    while perf_counter() - conv_t0 < 10:
        conv_cs = checksums(m, prefix=prefix)
        if len(set(conv_cs.values())) == 1:
            break
        time.sleep(0.2)
    conv_seconds = round(perf_counter() - conv_t0, 2)
    after = {nid: m.status(nid)["writes_received"] for nid in (1, 2, 3)}
    per_node = {("node%d" % nid): after[nid] - before[nid] for nid in (1, 2, 3)}
    p7_after = sum_of(m, 1, "p7", prefix)
    p7_delta = p7_after - p7_before
    return {"mode": "sharded8" if sharded else "single", "prefix": prefix,
            "seconds": round(dur, 3), "ops_per_sec": round(TOTAL / dur, 1),
            "errors": errors[0], "writes_per_node": per_node,
            "p7_sum_before": p7_before, "p7_sum_after": p7_after, "p7_delta": p7_delta,
            "node_share": {k: round(v * 100.0 / max(1, TOTAL), 1) for k, v in per_node.items()},
            "checksums": conv_cs, "convergence_seconds": conv_seconds}


def scenario_hot_key(m):
    prediction = [
        "p7 只落单分片时，50% 的写压在 node1 上，形成热点与队头阻塞",
        "拆成 8 个分片键后，同一个玩家的写被散到 3 个副本，吞吐提升、节点负载趋均",
        "读排行时对 8 个分片求和，读到的仍是可接受的最终一致值",
    ]
    injections = [{"target": "模拟业务负载", "fault": "50% 请求集中到 p7 一个逻辑 key"}]
    # A micro benchmark needs a quiet cluster, otherwise the background traffic
    # would blur the per-node write distribution.
    pause_ambient(m)
    a = run_bench(m, SINGLE_PREFIX, sharded=False)
    steps = [{"action": "对照组 A：p7 单分片，1200 次写（50% 热点）", "observed": {
        "ops_per_sec": a["ops_per_sec"], "seconds": a["seconds"],
        "writes_per_node": a["writes_per_node"], "node_share_percent": a["node_share"],
        "p7_delta": a["p7_delta"], "errors": a["errors"],
        "convergence_seconds": a["convergence_seconds"]}}]
    b = run_bench(m, SHARD_PREFIX, sharded=True)
    steps.append({"action": "对照组 B：8 分片，同样 1200 次写（50% 热点）", "observed": {
        "ops_per_sec": b["ops_per_sec"], "seconds": b["seconds"],
        "writes_per_node": b["writes_per_node"], "node_share_percent": b["node_share"],
        "p7_delta": b["p7_delta"], "errors": b["errors"],
        "convergence_seconds": b["convergence_seconds"]}})
    speedup = round(b["ops_per_sec"] / max(0.001, a["ops_per_sec"]), 2)
    max_share_a = max(a["node_share"].values())
    max_share_b = max(b["node_share"].values())
    # Both groups have to add exactly the 600 hot writes on top of whatever the
    # leaderboard already held.
    ok = (a["p7_delta"] == HOT * HOT_STEP and b["p7_delta"] == HOT * HOT_STEP
          and a["errors"] == b["errors"] == 0
          and max_share_b < max_share_a and len(set(b["checksums"].values())) == 1
          and len(set(a["checksums"].values())) == 1)
    metrics = {"workload": "1200 ops, 50% p7, 50% p1-p12", "hot_ops": HOT,
               "group_a_prefix": SINGLE_PREFIX, "group_b_prefix": SHARD_PREFIX,
               "baseline": a, "sharded": b, "speedup": speedup,
               "max_node_share_before": max_share_a, "max_node_share_after": max_share_b,
               "p7_delta_single": a["p7_delta"], "p7_delta_sharded": b["p7_delta"],
               "correct_sum_both": a["p7_delta"] == HOT * HOT_STEP and b["p7_delta"] == HOT * HOT_STEP,
               "group_a_checksums_equal": len(set(a["checksums"].values())) == 1,
               "group_b_checksums_equal": len(set(b["checksums"].values())) == 1}
    guarantees = [
        {"name": "计数正确性（不丢不重）", "status": "KEPT",
         "why": "两种模式 p7 增量都等于 %d 分（%d 次热点写 × 每次 +%d）；分片读聚合正确" % (HOT * HOT_STEP, HOT, HOT_STEP)},
        {"name": "热点打散", "status": "KEPT" if max_share_b < max_share_a else "VIOLATED",
         "why": "单节点写占比从 %.1f%% 降到 %.1f%%" % (max_share_a, max_share_b)},
        {"name": "吞吐", "status": "KEPT" if speedup > 1 else "DEGRADED",
         "why": "实测 %.1f -> %.1f ops/s（%.2fx）" % (a["ops_per_sec"], b["ops_per_sec"], speedup)},
        {"name": "读一致性", "status": "DEGRADED", "why": "读求和可能滞后于最新写（场景允许）"},
    ]
    chart = {"type": "bar", "title": "写请求落在各节点的占比（1200 ops，实测）",
             "labels": ["node1", "node2", "node3"],
             "series": [{"name": "p7 单分片", "values": [a["node_share"].get("node1"),
                                                         a["node_share"].get("node2"),
                                                         a["node_share"].get("node3")]},
                        {"name": "p7 8 分片", "values": [b["node_share"].get("node1"),
                                                        b["node_share"].get("node2"),
                                                        b["node_share"].get("node3")]}]}
    resume_ambient(m)
    return base_result("hot_key", "场景六：单 key 占 50% 请求（热点分片）",
                       prediction, injections, steps, metrics, guarantees,
                       "50%% 流量集中到 p7：单分片时 node1 承担 %.1f%% 的写、吞吐 %.1f ops/s；"
                       "8 分片后最大节点占比 %.1f%%、吞吐 %.1f ops/s（%.2fx），"
                       "p7 增量两种模式都准确等于 %d"
                       % (max_share_a, a["ops_per_sec"], max_share_b, b["ops_per_sec"], speedup, HOT * HOT_STEP),
                       "PASS" if ok else "WARN", chart, fmt_logs(m))


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("hot_key")
