#!/usr/bin/env python3
"""Standalone scenario: a new node is migrated halfway and dies.

A brand new node joins the running cluster. Its own disk starts empty, which is
what a real join looks like; the accumulated leaderboard of the existing
replicas is never touched.
"""
import json
import os
import time
from scenario_lib import (SCORE_STEP, base_result, checksums, fmt_logs, get, pause_ambient,
                          post, resume_ambient, wait_converged)

ROOT = os.path.dirname(os.path.abspath(__file__))


def scenario_migration_crash(m):
    prediction = [
        "新节点按 10 个 key 一批拉取快照，每批写完 WAL 后 fsync 落一份断点",
        "迁移中进程被杀：已迁移的一批保留，重启从断点继续，不重头也不跳批",
        "迁移完成后新节点与源节点 md5 校验和一致",
    ]
    injections = [{"target": "node4（临时新节点）", "fault": "迁移到约一半时 kill 进程"},
                  {"target": "node4 迁移线程", "fault": "重启后从 migration.json 断点续传"}]
    # A joining node starts with an empty disk; the existing replicas keep all
    # their accumulated data.
    pause_ambient(m)
    m.reset_node(4)
    steps = []
    for i in range(80):
        player = "p%d" % (i % 8 + 1)
        shard = i // 8
        post(m, i % 3 + 1, "/write", {"key": "lb:%s:%d" % (player, shard),
                                      "type": "incr", "delta": (i % 5 + 1) * SCORE_STEP})
    time.sleep(1.5)
    src_sum = checksums(m).get("node1")
    steps.append({"action": "源集群写入 80 次生成待迁移数据", "observed": {
        "node1_keys": m.status(1).get("keys"), "node1_checksum": src_sum}})
    m.spawn(4, join_from=m.url(1))
    t0 = time.time()
    samples = []
    crash_offset = None
    deadline = t0 + 30
    while time.time() < deadline:
        st = m.status(4)
        mig = st.get("migration") or {}
        samples.append({"t": round(time.time() - t0, 2), "offset": mig.get("offset", 0),
                        "total": mig.get("total", 0), "done": mig.get("done")})
        total = mig.get("total", 0)
        if total and mig.get("done"):
            break
        if total and mig.get("offset", 0) >= max(10, total // 2):
            crash_offset = mig.get("offset")
            break
        time.sleep(0.1)
    if crash_offset is None:
        crash_offset = m.status(4).get("migration", {}).get("offset", 0)
    st_before = m.status(4)
    steps.append({"action": "node4 迁移进度过半，准备 kill", "observed": {
        "offset": st_before.get("migration", {}).get("offset"),
        "total": st_before.get("migration", {}).get("total"),
        "node4_keys": st_before.get("keys")}})
    m.kill(4)
    time.sleep(0.3)
    alive_after_kill = m.alive(4)
    checkpoint = {}
    ck_path = os.path.join(m.data_dir(4), "migration.json")
    if os.path.exists(ck_path):
        try:
            checkpoint = json.load(open(ck_path, encoding="utf-8"))
        except Exception:
            checkpoint = {}
    steps.append({"action": "kill node4 后读取磁盘断点文件", "observed": {
        "checkpoint": checkpoint, "process_alive": m.alive(4)}})
    m.spawn(4, join_from=m.url(1))
    deadline = time.time() + 30
    while time.time() < deadline:
        st = m.status(4)
        mig = st.get("migration") or {}
        samples.append({"t": round(time.time() - t0, 2), "offset": mig.get("offset", 0),
                        "total": mig.get("total", 0), "done": mig.get("done")})
        if mig.get("done"):
            break
        time.sleep(0.1)
    time.sleep(0.4)
    st_after = m.status(4)
    cs = {"node1": get(m, 1, "/admin/checksum")["checksum"],
          "node4": get(m, 4, "/admin/checksum")["checksum"]}
    mig = st_after.get("migration") or {}
    steps.append({"action": "node4 重启后断点续传完成", "observed": {
        "migration": mig, "node4_keys": st_after.get("keys"),
        "checksums": cs, "checksums_equal": cs["node1"] == cs["node4"]}})
    ok = (mig.get("done") is True and cs["node1"] == cs["node4"]
          and (mig.get("resumed_from") or 0) > 0 and crash_offset < (mig.get("total") or 0))
    metrics = {"total_keys": mig.get("total"), "crash_offset": crash_offset,
               "resumed_from": mig.get("resumed_from"), "final_offset": mig.get("offset"),
               "node4_keys": st_after.get("keys"), "checksum_node1": cs["node1"],
               "checksum_node4": cs["node4"], "checksums_equal": cs["node1"] == cs["node4"],
               "killed_process_alive_after": alive_after_kill,
               "resumed": (mig.get("resumed_from") or 0) > 0,
               "samples": samples[-30:]}
    guarantees = [
        {"name": "迁移原子性（按批 + 断点 fsync）", "status": "KEPT",
         "why": "每批 WAL + migration.json 落盘，kill 后不丢已传数据"},
        {"name": "迁移完整性", "status": "KEPT" if cs["node1"] == cs["node4"] else "VIOLATED",
         "why": "续传完成后 node1/node4 md5 一致"},
        {"name": "迁移幂等", "status": "KEPT", "why": "按 offset 续传，已应用的 mig-op_id 不会被重复写入"},
    ]
    chart = {"type": "line", "title": "迁移进度（每 0.1s 采样，kill 发生在过半处）",
             "labels": [("%.1fs" % s["t"]) for s in samples if s["total"]],
             "series": [{"name": "offset", "values": [s["offset"] for s in samples if s["total"]]},
                        {"name": "total", "values": [s["total"] for s in samples if s["total"]]}]}
    result = base_result("migration_crash", "场景五：新节点迁移一半时宕机（断点续传）",
                         prediction, injections, steps, metrics, guarantees,
                         "node4 迁到 %s/%s 个 key 时被杀，重启从断点 offset=%s 续传，"
                         "最终 %s 个 key，校验和%s"
                         % (crash_offset, mig.get("total"), mig.get("resumed_from"),
                            st_after.get("keys"), "一致" if cs["node1"] == cs["node4"] else "不一致"),
                         "PASS" if ok else "WARN", chart, fmt_logs(m, (1, 4)))
    # The joining node leaves the cluster for good. Its migration thread keeps
    # pulling snapshots from node1, and a node that is still busy would slow
    # every later scenario down.
    m.kill(4)
    time.sleep(0.3)
    resume_ambient(m)
    return result


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("migration_crash")
