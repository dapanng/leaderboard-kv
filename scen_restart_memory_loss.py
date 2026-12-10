#!/usr/bin/env python3
"""Standalone scenario: restart memory loss. Start dashboard.py first, then run this file."""
import os
import time
from scenario_lib import (SHARDS, base_result, checksums, fmt_logs, node_sums, post,
                          sum_of, wait_for)
ROOT = os.path.dirname(os.path.abspath(__file__))

def scenario_restart_memory_loss(m):
    """Course topic: restart loses in-memory state; WAL rebuilds durable state."""
    m.reset()
    prediction = [
        "kill node2 后其全部内存态（计数器、故障配置、到达日志）随之丢失",
        "已落 WAL 的 key/值/版本与 applied 去重表由 WAL 回放重建，进程内计数器不会恢复",
        "重启后 checksum 与 p7 总分与宕机前一致；同一 op_id 重试仍返回 duplicate",
    ]
    injections = [{"target": "node2", "fault": "SIGKILL 后原 data 目录重启（内存态清零）"},
                  {"target": "node1 -> node2", "fault": "dup=3（先制造重复计数与到达日志）"}]
    writes = []
    for i in range(5):
        op_id = "mem-loss-%d" % i
        key = "lb:p7:%d" % ((i + 2) % SHARDS)
        writes.append((op_id, key))
        post(m, 2, "/write", {"key": key, "type": "incr", "delta": 1, "op_id": op_id})
    for i in range(12):
        post(m, 1, "/write", {"key": "lb:p7:%d" % (i % SHARDS), "type": "incr", "delta": 1})
    time.sleep(1.2)
    post(m, 1, "/admin/fault", {"faults": {"2": {"dup": 3}}})
    post(m, 1, "/admin/resend", {})
    time.sleep(1.2)
    post(m, 1, "/admin/fault", {"clear_faults": True})
    before = m.status(2)
    before_sums = node_sums(m)
    before_cs = checksums(m)
    vol_keys = ("writes_received", "dupes_ignored", "wal_ops", "replicated", "dropped")
    before_volatile = {k: before.get(k) for k in vol_keys}
    before_volatile["recv_arrivals"] = len(before.get("recv_arrivals", []))
    before_persistent = {"keys": before.get("keys"), "lamport": before.get("lamport"),
                         "oplog": before.get("oplog"), "p7_sum": sum_of(m, 2),
                         "checksum": before_cs.get("node2")}
    steps = [{"action": "重启前 node2 的持久态与内存态快照", "observed": {
        "persistent": before_persistent, "volatile": before_volatile,
        "sums": before_sums, "checksums": before_cs}}]
    m.kill(2)
    time.sleep(0.3)
    steps.append({"action": "kill node2（进程与内存态消失）", "observed": {"node2": "connect refused"}})
    m.spawn(2)
    time.sleep(0.6)
    wait_for(lambda: checksums(m), timeout=5.0)
    after = m.status(2)
    after_volatile = {k: after.get(k) for k in vol_keys}
    after_volatile["recv_arrivals"] = len(after.get("recv_arrivals", []))
    after_persistent = {"keys": after.get("keys"), "lamport": after.get("lamport"),
                        "oplog": after.get("oplog"), "p7_sum": sum_of(m, 2),
                        "checksum": checksums(m).get("node2")}
    steps.append({"action": "原 data 目录重启：WAL 回放 + catch-up 之后", "observed": {
        "persistent": after_persistent, "volatile": after_volatile,
        "sums": node_sums(m), "checksums": checksums(m)}})
    op_id, key = writes[0]
    retry = post(m, 2, "/write", {"key": key, "type": "incr", "delta": 1, "op_id": op_id})
    steps.append({"action": "用重启前的 op_id 在 node2 重放一次写", "observed": {
        "op_id": op_id, "response": retry, "p7_sum_after": sum_of(m, 2),
        "说明": "命中 WAL 回放重建的 applied 表，不应再 +1"}})
    cs = checksums(m)
    persistent_ok = (after_persistent["keys"] == before_persistent["keys"]
                     and after_persistent["p7_sum"] == before_persistent["p7_sum"]
                     and after_persistent["lamport"] == before_persistent["lamport"]
                     and after_persistent["checksum"] == before_persistent["checksum"])
    volatile_lost = (after_volatile["writes_received"] == 0
                     and after_volatile["recv_arrivals"] == 0)
    idem_ok = bool(retry.get("duplicate")) and after_persistent["p7_sum"] == sum_of(m, 2)
    ok = persistent_ok and volatile_lost and idem_ok and len(set(cs.values())) == 1
    metrics = {"persistent_before": before_persistent, "persistent_after": after_persistent,
               "volatile_before": before_volatile, "volatile_after": after_volatile,
               "persistent_kept": persistent_ok, "volatile_lost": volatile_lost,
               "dedup_table_rebuilt": idem_ok, "checksums_equal": len(set(cs.values())) == 1}
    guarantees = [
        {"name": "持久性（已确认写 + WAL）", "status": "KEPT",
         "why": "key/值/版本随 WAL fsync 落盘，重启回放后 checksum 不变"},
        {"name": "幂等表", "status": "KEPT", "why": "applied 由 WAL 记录重建，同 op_id 重试返回 duplicate"},
        {"name": "内存运行态（计数器 / 到达日志 / 故障配置）", "status": "DEGRADED（预期）",
         "why": "这些字段未落盘，重启后归零；不影响业务数据正确性"},
        {"name": "最终一致性", "status": "KEPT" if ok else "VIOLATED", "why": "重启后三副本 checksum 一致"},
    ]
    chart = {"type": "bar", "title": "node2 重启前 / 后：持久态与内存态计数",
             "labels": ["key 数", "p7 总分", "writes_received", "recv_arrivals"],
             "series": [{"name": "重启前", "values": [before_persistent["keys"], before_persistent["p7_sum"],
                                                      before_volatile["writes_received"],
                                                      before_volatile["recv_arrivals"]]},
                        {"name": "重启后", "values": [after_persistent["keys"], after_persistent["p7_sum"],
                                                     after_volatile["writes_received"],
                                                     after_volatile["recv_arrivals"]]}]}
    return base_result("restart_memory_loss", "场景四：节点重启后丢失内存状态", prediction,
                       injections, steps, metrics, guarantees,
                       "node2 SIGKILL 后内存计数与到达日志清零；WAL 回放重建 key/值/版本与 applied 表，"
                       "checksum 与 p7 总分不变，同 op_id 重试仍为 duplicate",
                       "PASS" if ok else "WARN", chart, fmt_logs(m))

if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("restart_memory_loss")
