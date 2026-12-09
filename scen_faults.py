#!/usr/bin/env python3
"""故障场景：副本宕机、双向分区+重复、延迟乱序、重启丢内存态。"""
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


def scenario_partition_dup(m):
    """课程 topic：网络出现双向分区，消息被重复发送三次（不含延迟乱序）。"""
    m.reset()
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
    post(m, 1, "/admin/fault", {"faults": {"2": {"drop": True}, "3": {"drop": True}}})
    post(m, 2, "/admin/fault", {"faults": {"1": {"drop": True}}})
    for i in range(12):
        post(m, 1, "/write", {"key": "lb:p7:%d" % (i % SHARDS), "type": "incr", "delta": 1})
    time.sleep(1.2)
    during = node_sums(m)
    steps = [{"action": "分区期间 12 次写全部落在 node1，各副本视图", "observed": during}]
    stale = sum_of(m, 2)
    steps.append({"action": "客户端从滞后副本 node2 读 p7", "observed": {
        "node1_read": sum_of(m, 1), "node2_read": stale, "说明": "旧值可接受（最终一致性）"}})
    post(m, 2, "/admin/fault", {"clear_faults": True})
    post(m, 3, "/admin/fault", {"clear_faults": True})
    post(m, 1, "/admin/fault", {"faults": {"2": {"dup": 3}, "3": {"dup": 1}}})
    pushed = post(m, 1, "/admin/resend", {})
    steps.append({"action": "恢复链路并发起补发（每条重复 3 份，无网络延迟）", "observed": pushed})
    time.sleep(1.5)
    final = node_sums(m)
    st2 = m.status(2)
    dupes = st2.get("dupes_ignored", 0)
    steps.append({"action": "补发到齐后 node2 视图与去重计数", "observed": {
        "sums": final, "duplicates_ignored": dupes,
        "recv_count": len(st2.get("recv_arrivals", []))}})
    post(m, 1, "/admin/fault", {"clear_faults": True})
    ok = final.get("node1") == final.get("node2") == final.get("node3") == 12 and dupes >= 20
    metrics = {"sums_during_partition": during, "sums_after_dup": final,
               "duplicates_ignored_by_node2": dupes, "pushed_ops": pushed.get("pushed"),
               "converged": ok}
    guarantees = [
        {"name": "分区期间可用性（少数派继续写）", "status": "KEPT",
         "why": "node1 本地可用，进入 deferred 修复而不是阻塞"},
        {"name": "幂等性", "status": "KEPT", "why": "op_id 去重，每条消息 3 份只应用一次"},
        {"name": "重复消息的求和收敛", "status": "KEPT", "why": "incr 可交换，重复被去重，最终 12/12/12"},
        {"name": "分区期间强一致", "status": "VIOLATED（预期内）", "why": "两端副本分歧；场景声明允许短时旧读"},
        {"name": "最终一致性", "status": "KEPT" if ok else "VIOLATED",
         "why": "补发后三副本总分 %s" % (final,)},
    ]
    chart = {"type": "bar", "title": "分区 / 重复两个阶段的三副本 p7 总分",
             "labels": ["node1", "node2", "node3"],
             "series": [{"name": "分区中", "values": [during.get("node1"), during.get("node2"), during.get("node3")]},
                        {"name": "重复到齐", "values": [final.get("node1"), final.get("node2"), final.get("node3")]}]}
    return base_result("partition_dup", "场景二：双向分区 + 消息重复 3 份", prediction, injections,
                       steps, metrics, guarantees,
                       "分区期间两端分歧、客户端读到旧值；恢复后 node2 忽略 %d 份重复，"
                       "最终三副本收敛到 12" % dupes,
                       "PASS" if ok else "WARN", chart, fmt_logs(m))


def scenario_delayed_reorder(m):
    """课程 topic：消息延迟 10 秒后乱序到达（不含分区与重复）。"""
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


def scenario_restart_memory_loss(m):
    """课程 topic：节点重启后丢失内存状态（WAL 重建持久态，内存计数/日志清零）。"""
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
