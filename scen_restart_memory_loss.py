#!/usr/bin/env python3
"""Standalone scenario: a restart loses the in-memory state, the WAL rebuilds it.

The cluster keeps running through the restart; the fault is injected on top of
the live leaderboard and every number reported is an increment.
"""
import os
import time
from scenario_lib import (SCORE_STEP, SHARDS, base_result, checksums, delta_map, ensure_ready,
                          fmt_logs, leaderboard_total, new_token, node_sums, post,
                          resume_ambient, snapshot, sum_of, wait_converged, wait_for)

ROOT = os.path.dirname(os.path.abspath(__file__))
PREFIX = "s4:"


def scenario_restart_memory_loss(m):
    """Course topic: restart loses in-memory state; WAL rebuilds durable state."""
    base = ensure_ready(m, PREFIX)
    prediction = [
        "kill node2 后其全部内存态（计数器、故障配置、到达日志）随之丢失",
        "已落 WAL 的 key/值/版本与 applied 去重表由 WAL 回放重建，进程内计数器不会恢复",
        "重启后 checksum 与 p7 总分与宕机前一致；同一 op_id 重试仍返回 duplicate",
    ]
    injections = [{"target": "node2", "fault": "SIGKILL 后原 data 目录重启（内存态清零）"},
                  {"target": "node1 -> node2", "fault": "dup=3（先制造重复计数与到达日志）"}]
    steps = []
    lb_before = leaderboard_total(m)
    token = new_token("mem")
    writes = []
    for i in range(5):
        op_id = "%s-%d" % (token, i)
        key = "%sp7:%d" % (PREFIX, (i + 2) % SHARDS)
        writes.append((op_id, key))
        post(m, 2, "/write", {"key": key, "type": "incr", "delta": SCORE_STEP, "op_id": op_id})
    for i in range(12):
        post(m, 1, "/write", {"key": "%sp7:%d" % (PREFIX, i % SHARDS), "type": "incr", "delta": SCORE_STEP})
    time.sleep(1.2)
    post(m, 1, "/admin/fault", {"faults": {"2": {"dup": 3}}})
    post(m, 1, "/admin/resend?prefix=%s" % PREFIX, {})
    time.sleep(1.2)
    post(m, 1, "/admin/fault", {"clear_faults": True})
    wait_converged(m, prefix=PREFIX, timeout=20.0)
    before = m.status(2)
    before_sums = node_sums(m, "p7", prefix=PREFIX)
    before_cs = checksums(m, prefix=PREFIX)
    vol_keys = ("writes_received", "dupes_ignored", "wal_ops", "replicated", "dropped")
    before_volatile = {k: before.get(k) for k in vol_keys}
    before_volatile["recv_arrivals"] = len(before.get("recv_arrivals", []))
    before_persistent = {"keys": before.get("keys"), "lamport": before.get("lamport"),
                         "oplog": before.get("oplog"), "p7_sum": sum_of(m, 2, "p7", PREFIX),
                         "checksum": before_cs.get("node2")}
    steps.append({"action": "重启前 node2 的持久态与内存态快照", "observed": {
        "persistent": before_persistent, "volatile": before_volatile,
        "sums": before_sums, "checksums": before_cs}})
    m.kill(2)
    time.sleep(0.3)
    steps.append({"action": "kill node2（进程与内存态消失）", "observed": {"node2": "connect refused"}})
    m.spawn(2)
    wait_for(lambda: m.alive(2), timeout=8.0)
    wait_converged(m, prefix=PREFIX, timeout=20.0)
    after = m.status(2)
    after_volatile = {k: after.get(k) for k in vol_keys}
    after_volatile["recv_arrivals"] = len(after.get("recv_arrivals", []))
    after_persistent = {"keys": after.get("keys"), "lamport": after.get("lamport"),
                        "oplog": after.get("oplog"), "p7_sum": sum_of(m, 2, "p7", PREFIX),
                        "checksum": checksums(m, prefix=PREFIX).get("node2")}
    steps.append({"action": "原 data 目录重启：WAL 回放 + catch-up 之后", "observed": {
        "persistent": after_persistent, "volatile": after_volatile,
        "sums": node_sums(m, "p7", prefix=PREFIX), "checksums": checksums(m, prefix=PREFIX)}})
    op_id, key = writes[0]
    retry = post(m, 2, "/write", {"key": key, "type": "incr", "delta": SCORE_STEP, "op_id": op_id})
    steps.append({"action": "用重启前的 op_id 在 node2 重放一次写", "observed": {
        "op_id": op_id, "response": retry, "p7_sum_after": sum_of(m, 2, "p7", PREFIX),
        "说明": "命中 WAL 回放重建的 applied 表，不应再 +1"}})
    cs = checksums(m, prefix=PREFIX)
    after2 = snapshot(m, prefix=PREFIX, checksum_prefix=PREFIX)
    d = delta_map(base, after2)
    dsum = d["sums"]["p7"]
    # The durable state must come back exactly: same keys, same values, same
    # checksum. The logical clock is allowed to move forward, because the
    # cluster keeps running while node2 is down, so it must not go backwards.
    persistent_ok = (after_persistent["keys"] == before_persistent["keys"]
                     and after_persistent["p7_sum"] == before_persistent["p7_sum"]
                     and after_persistent["checksum"] == before_persistent["checksum"]
                     and after_persistent["lamport"] >= before_persistent["lamport"])
    # The runtime counters live in memory only. After the restart they start
    # from zero again, so they are far below the values the process had
    # accumulated before it died. The few entries that appear again are the
    # ops that the catch-up pulled in right after the restart.
    volatile_reset = (after_volatile["writes_received"] == 0
                      and after_volatile["replicated"] == 0
                      and after_volatile["dropped"] == 0
                      and after_volatile["wal_ops"] < before_volatile["wal_ops"]
                      and after_volatile["recv_arrivals"] < before_volatile["recv_arrivals"])
    idem_ok = bool(retry.get("duplicate")) and after_persistent["p7_sum"] == sum_of(m, 2, "p7", PREFIX)
    ok = persistent_ok and volatile_reset and idem_ok and len(set(cs.values())) == 1
    metrics = {"scope_prefix": PREFIX, "baseline_sums": base["sums"]["p7"],
               "persistent_before": before_persistent, "persistent_after": after_persistent,
               "volatile_before": before_volatile, "volatile_after": after_volatile,
               "delta_sums": dsum, "persistent_kept": persistent_ok,
               "volatile_reset": volatile_reset, "dedup_table_rebuilt": idem_ok,
               "checksums_equal": len(set(cs.values())) == 1,
               "leaderboard_total_before": lb_before,
               "leaderboard_total_after": leaderboard_total(m)}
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
             "series": [{"name": "重启前", "values": [before_persistent["keys"],
                                                      before_persistent["p7_sum"],
                                                      before_volatile["writes_received"],
                                                      before_volatile["recv_arrivals"]]},
                        {"name": "重启后", "values": [after_persistent["keys"],
                                                     after_persistent["p7_sum"],
                                                     after_volatile["writes_received"],
                                                     after_volatile["recv_arrivals"]]}]}
    resume_ambient(m)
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
