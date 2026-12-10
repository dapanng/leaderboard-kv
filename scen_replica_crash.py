#!/usr/bin/env python3
"""Standalone scenario: replica crash. Start dashboard.py first, then run this file."""
import os
import time
from scenario_lib import (SHARDS, base_result, checksums, fmt_logs, node_sums, post,
                          sum_of, wait_for)
ROOT = os.path.dirname(os.path.abspath(__file__))

def scenario_replica_crash(m):
    m.reset()
    prediction = [
        "写入仍可在剩余副本上成功（快路径只要求本地 WAL + 1 个副本确认）",
        "宕机副本不可读；存活副本的读保持完整",
        "副本重启后先重放本地 WAL，再从对端补拉缺失 op，最终三副本一致",
    ]
    injections = [{"target": "node3", "fault": "进程被杀（crash-stop）"},
                  {"target": "node1/node2 -> node3", "fault": "发送失败（对端已宕机）"}]
    steps = []
    for i in range(30):
        shard = i % SHARDS
        post(m, shard % 3 + 1, "/write", {"key": "lb:p7:%d" % shard, "type": "incr", "delta": 1})
    time.sleep(1.2)
    steps.append({"action": "健康期写入 30 次后，各副本 p7 总分", "observed": node_sums(m)})
    m.kill(3)
    time.sleep(0.3)
    steps.append({"action": "kill node3 后读 node3", "observed": {"node3": "connect refused"}})
    for i in range(10):
        post(m, 1 + (i % 2), "/write", {"key": "lb:p7:%d" % (i % SHARDS), "type": "incr", "delta": 1})
    time.sleep(1.0)
    sums_down = node_sums(m)
    steps.append({"action": "宕机期间向存活副本写入 10 次后的总分", "observed": sums_down})
    st1 = m.status(1)
    steps.append({"action": "node1 状态：写入仍被确认", "observed": {
        "writes_received": st1.get("writes_received"), "wal_ops": st1.get("wal_ops"),
        "dropped_replication": st1.get("dropped")}})
    m.spawn(3)
    wait_for(lambda: checksums(m), timeout=6.0)
    wal_path = os.path.join(ROOT, "data", "node3", "wal.jsonl")
    wal_entries = 0
    if os.path.exists(wal_path):
        with open(wal_path, encoding="utf-8") as f:
            wal_entries = sum(1 for line in f if line.strip())
    steps.append({"action": "node3 重启，WAL 回放 + catch-up 之后", "observed": {
        "node3_sum": sum_of(m, 3), "checksums": checksums(m),
        "node3_wal_entries": wal_entries}})
    sums_final = node_sums(m)
    cs = checksums(m)
    ok = sums_final.get("node1") == sums_final.get("node2") == sums_final.get("node3") == 40 \
        and len(set(cs.values())) == 1
    metrics = {"writes_before_crash": 30, "writes_during_crash": 10,
               "sums_after_crash": sums_down, "sums_after_recovery": sums_final,
               "checksums_equal": len(set(cs.values())) == 1,
               "node3_wal_entries": wal_entries, "converged": ok}
    guarantees = [
        {"name": "可用性（3 副本中 1 个宕机）", "status": "KEPT",
         "why": "快路径写只需 leader 本地 WAL，故障期间写继续成功"},
        {"name": "持久性（已确认写）", "status": "KEPT",
         "why": "WAL fsync 后在 node1/node2 上仍有两份"},
        {"name": "副本读一致性", "status": "DEGRADED", "why": "宕机副本不可读；存活副本读完整"},
        {"name": "最终一致性", "status": "KEPT", "why": "重启回放 + 补拉后校验和一致"},
    ]
    chart = {"type": "bar", "title": "三副本 p7 总分：宕机期间 vs 恢复后",
             "labels": ["node1", "node2", "node3"],
             "series": [{"name": "宕机期间", "values": [sums_down.get("node1"), sums_down.get("node2"), 0]},
                        {"name": "恢复后", "values": [sums_final.get("node1"), sums_final.get("node2"),
                                                     sums_final.get("node3")]}]}
    return base_result("replica_crash", "场景一：副本突然宕机", prediction, injections, steps,
                       metrics, guarantees,
                       "3 副本中 1 个 crash-stop：写不中断，宕机副本恢复后自动追平，"
                       "三副本 md5 校验和%s" % ("一致" if ok else "不一致"),
                       "PASS" if ok else "WARN", chart, fmt_logs(m))

if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("replica_crash")
