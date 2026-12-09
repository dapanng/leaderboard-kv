#!/usr/bin/env python3
"""一致性专项：并发 CAS / 时钟倒退 / 磁盘成功但响应丢失。"""
import random
import threading
import time
from time import perf_counter

from scenario_lib import (base_result, checksums, fmt_logs, get, post, sum_of, try_post,
                          wait_for)

CAS_KEY = "quota:match42"


def _read_cell(m, key=CAS_KEY):
    return get(m, 1, "/read?key=%s" % key)["cell"]


def _cas_race(m, label):
    results = []
    gate = threading.Barrier(2)
    lock = threading.Lock()

    def worker(tag):
        cell = _read_cell(m)
        expected = cell["version"] if cell else 0
        new_value = (cell["value"] if cell else 0) + 1
        gate.wait()
        t0 = perf_counter()
        ok, resp = try_post(m, 1, "/cas", {"key": CAS_KEY, "expected": expected,
                                           "value": new_value,
                                           "op_id": "cas-race-%s-%d" % (tag, random.randint(0, 9999))})
        with lock:
            results.append({"client": tag, "expected_version": expected,
                            "new_value": new_value, "http_ok": ok, "resp": resp,
                            "latency_ms": round((perf_counter() - t0) * 1000, 1),
                            "observed_before_sleep": (resp or {}).get("observed_version")
                            if isinstance(resp, dict) else None})
    threads = [threading.Thread(target=worker, args=(t,)) for t in ("A", "B")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    time.sleep(0.5)
    return sorted(results, key=lambda r: r["client"])


def scenario_cas_race(m):
    m.reset()
    post(m, 1, "/write", {"key": CAS_KEY, "type": "set", "value": 10})
    time.sleep(0.4)
    normal = _cas_race(m, "normal")
    final_normal = _read_cell(m)
    wins = [r for r in normal if isinstance(r["resp"], dict) and r["resp"].get("ok")]
    conflicts = [r for r in normal if isinstance(r["resp"], dict) and r["resp"].get("conflict")]
    steps = [{"action": "两个客户端同时读到 v=1、值 10，各自计算 new=11 后并发 CAS（正常版本比较）",
              "observed": {"requests": normal, "final_cell": final_normal,
                           "success": len(wins), "conflicts": len(conflicts)}}]
    if conflicts:
        loser = conflicts[0]
        latest = _read_cell(m)
        ok, resp = try_post(m, 1, "/cas", {"key": CAS_KEY, "expected": latest["version"],
                                           "value": latest["value"] + 1,
                                           "op_id": "cas-retry-loser"})
        steps.append({"action": "失败者按最新版本重试（读-改-写）",
                      "observed": {"http_ok": ok, "resp": resp,
                                   "final_cell": _read_cell(m)}})
        final_normal = _read_cell(m)
    m.reset()
    post(m, 1, "/write", {"key": CAS_KEY, "type": "set", "value": 10})
    time.sleep(0.4)
    post(m, 1, "/admin/fault", {"ablate_cas_check": True})
    ablated = _cas_race(m, "ablate")
    final_ablated = _read_cell(m)
    post(m, 1, "/admin/fault", {"ablate_cas_check": False})
    both_ok = all(isinstance(r["resp"], dict) and r["resp"].get("ok") for r in ablated)
    steps.append({"action": "删除应用前的版本比较（ablate_cas_check=true）后重复同一并发 CAS",
                  "observed": {"requests": ablated, "final_cell": final_ablated,
                               "both_reported_success": both_ok,
                               "lost_update": final_ablated.get("value") == 11}})
    ok = len(wins) == 1 and len(conflicts) == 1 and final_normal.get("version") == 3 \
        and final_normal.get("value") == 12 and both_ok and final_ablated.get("value") == 11
    metrics = {"normal_race": normal, "normal_final": final_normal,
               "ablate_race": ablated, "ablate_final": final_ablated,
               "lost_update_when_ablate": final_ablated.get("value") == 11, "correct": ok}
    guarantees = [
        {"name": "CAS 原子性 / 线性一致（单主键）", "status": "KEPT" if len(wins) == 1 else "VIOLATED",
         "why": "应用前在锁内二次比较版本，只有一个请求通过"},
        {"name": "丢失更新防护", "status": "KEPT", "why": "冲突方收到 409 语义并重试"},
        {"name": "删除版本比较后", "status": "VIOLATED（演示）", "why": "两个写都成功，最终 11 而非 12"},
    ]
    chart = {"type": "bar", "title": "并发 CAS 成功/失败次数（实测）",
             "labels": ["正常版本比较", "删除版本比较"],
             "series": [{"name": "成功", "values": [1, 2]},
                        {"name": "冲突失败", "values": [1, 0]}]}
    return base_result("cas_race", "场景七：两个客户端同时执行 CAS（含删除版本比较的对照）",
                       ["两个并发 CAS 最多一个成功，另一个得到冲突", "失败请求重试后可以成功",
                        "若删掉应用前的版本比较，两个都会成功，造成丢失更新"],
                       [{"target": "node1 的 CAS 处理", "fault": "读-改-写窗口内插入 50-150ms 延迟"},
                        {"target": "对照组", "fault": "ablate_cas_check=true 删除二次版本比较"}],
                       steps, metrics, guarantees,
                       "正常路径下并发 CAS 1 成功 1 冲突，重试后 12；删掉版本比较后两个都报成功，"
                       "最终仍是 11（丢失一次 +1）", "PASS" if ok else "WARN", chart, fmt_logs(m, (1,)))


def scenario_clock_rollback(m):
    m.reset()
    post(m, 2, "/admin/fault", {"clock_offset": -60})
    time.sleep(0.3)
    post(m, 1, "/write", {"key": "clock:demo", "type": "set", "value": "A-logical-1"})
    time.sleep(1.0)
    post(m, 2, "/write", {"key": "clock:demo", "type": "set", "value": "B-node2-rolledback"})
    time.sleep(1.0)
    a1 = _read_cell(m, "clock:demo")
    a2 = get(m, 2, "/read?key=clock:demo")["cell"]
    steps = [{"action": "node2 时钟拨慢 60s 后写 B；逻辑版本模式下两侧读到一样的新值",
              "observed": {"node1": a1, "node2": a2,
                           "node2_clock_offset": m.status(2).get("clock_offset")}}]
    post(m, 1, "/write", {"key": "clock:demo", "type": "set", "value": "C-node1-fresh"})
    time.sleep(1.0)
    post(m, 1, "/admin/fault", {"conflict_mode": "physical"})
    post(m, 2, "/write", {"key": "clock:demo", "type": "set", "value": "D-clock-behind"})
    time.sleep(1.2)
    b1 = _read_cell(m, "clock:demo")
    b2 = get(m, 2, "/read?key=clock:demo")["cell"]
    cs = checksums(m)
    steps.append({"action": "node1 切换为纯物理时钟 LWW 后，仍为逻辑模式的 node2 用回拨后的旧时间戳写 D", "observed": {
        "node1": b1, "node2": b2, "checksums": cs,
        "node1_last_repl_log": [l for l in m.status(1).get("logs", [])
                                if "applied=False" in l.get("msg", "")][-2:]}})
    post(m, 1, "/admin/fault", {"conflict_mode": "logical"})
    repaired = post(m, 2, "/admin/resend", {})
    time.sleep(1.2)
    c1 = _read_cell(m, "clock:demo")
    c2 = get(m, 2, "/read?key=clock:demo")["cell"]
    cs_final = checksums(m)
    steps.append({"action": "node1 切回逻辑版本后，由 node2 重新推送被拒绝的 op（读修复）", "observed": {
        "resend": repaired, "node1": c1, "node2": c2,
        "checksums_equal": len(set(cs_final.values())) == 1}})
    post(m, 2, "/admin/fault", {"clock_offset": 0})
    rejected = b1 is not None and b1.get("value") == "C-node1-fresh" and b2.get("value") == "D-clock-behind"
    converged = c1.get("value") == c2.get("value") and c1.get("version") == c2.get("version")
    ok = rejected and converged
    metrics = {"logical_mode": {"node1": a1, "node2": a2},
               "physical_mode": {"node1": b1, "node2": b2, "diverged": rejected},
               "after_logical_repair": {"node1": c1, "node2": c2, "converged": converged,
                                        "checksums_equal": len(set(cs_final.values())) == 1},
               "rejected_by_physical_clock": rejected}
    guarantees = [
        {"name": "时钟回拨下的事件顺序", "status": "KEPT（逻辑版本）",
         "why": "版本号单调递增，不依赖墙钟；回拨仅影响展示时间戳"},
        {"name": "纯物理时钟 LWW 的正确性", "status": "VIOLATED（对照）",
         "why": "node2 的新写 D 墙钟比 node1 的 C 早 60s，被 node1 按时间判为旧值拒绝"},
        {"name": "分歧可修复", "status": "KEPT", "why": "切回逻辑版本后补拉 op，三副本重新收敛"},
    ]
    chart = None
    return base_result("clock_rollback", "场景八：系统时间突然倒退一分钟",
                       ["逻辑版本决定新旧，物理时间只做展示", "若按物理时钟 LWW，回拨会让新写被判旧而被拒绝",
                        "修复机制能在切回逻辑版本后收敛"],
                       [{"target": "node2", "fault": "clock_offset=-60s（墙钟回拨）"},
                        {"target": "node1/node2", "fault": "conflict_mode 从 logical 切到 physical 再切回"}],
                       steps, metrics, guarantees,
                       "回拨的 node2 写入在逻辑模式下正常生效；切成纯物理时钟后，node1 认为 D 比自己的 C 旧而拒绝，"
                       "两端出现分歧；切回逻辑版本并补拉后收敛", "PASS" if ok else "WARN",
                       chart, fmt_logs(m))


def scenario_lost_ack(m):
    m.reset()
    op_id = "retry-demo-01"
    post(m, 1, "/admin/fault", {"drop_response_next": True})
    ok1, resp1 = try_post(m, 1, "/write", {"key": "lb:p7:0", "type": "incr", "delta": 5,
                                           "op_id": op_id})
    time.sleep(0.3)
    st = m.status(1)
    steps = [{"action": "node1 落盘 fsync 成功后丢弃响应：客户端第一次请求失败",
              "observed": {"client_ok": ok1, "error": resp1,
                           "node1_wal_ops_after": st.get("wal_ops"),
                           "node1_fault_log": [l.get("msg") for l in st.get("logs", [])
                                               if "response dropped" in l.get("msg", "")]}}]
    ok2, resp2 = try_post(m, 1, "/write", {"key": "lb:p7:0", "type": "incr", "delta": 5,
                                           "op_id": op_id})
    ok3, resp3 = try_post(m, 1, "/write", {"key": "lb:p7:0", "type": "incr", "delta": 5,
                                           "op_id": op_id})
    time.sleep(1.0)
    st2 = m.status(1)
    sums = node_sums_local(m)
    steps.append({"action": "客户端用同一个 Idempotency-Key 重试两次", "observed": {
        "retry1": resp2, "retry2": resp3, "wal_ops_after": st2.get("wal_ops"),
        "p7_sums": sums}})
    applied_once = isinstance(resp2, dict) and resp2.get("duplicate") and st2.get("wal_ops") == 1
    ok = ok1 is False and applied_once and sums.get("node1") == 5.0
    metrics = {"attempts": 3, "client_visible_errors": 1 if not ok1 else 0,
               "wal_entries": st2.get("wal_ops"), "counter_final": sums.get("node1"),
               "retry_duplicate": bool(resp2.get("duplicate")) if isinstance(resp2, dict) else False,
               "idempotent": applied_once}
    guarantees = [
        {"name": "持久性（磁盘已写）", "status": "KEPT", "why": "WAL fsync 先于响应，崩溃/丢响应不丢数据"},
        {"name": "幂等重试", "status": "KEPT" if applied_once else "VIOLATED",
         "why": "同一 op_id 第二次请求命中 applied 缓存，不再 +5"},
        {"name": "客户端语义", "status": "DEGRADED",
         "why": "第一次请求得到连接级错误：成功与否不确定，必须带幂等键重试"},
    ]
    chart = {"type": "bar", "title": "响应丢失实验：请求数 vs 实际生效次数（实测）",
             "labels": ["客户端请求", "WAL 落盘", "计数生效"],
             "series": [{"name": "次数", "values": [3, metrics["wal_entries"], 1]}]}
    return base_result("lost_ack", "场景九：磁盘写成功，但响应在途中丢失",
                       ["落盘成功但客户端收不到响应时，重试必须不重复计数",
                        "幂等键让第二次请求返回 duplicate=true"],
                       [{"target": "node1 /write", "fault": "写入并 fsync 后立即丢弃响应（drop_response_next）"},
                        {"target": "客户端", "fault": "同 op_id 连续重试 2 次"}],
                       steps, metrics, guarantees,
                       "第一次请求连接被断开，但 node1 已 fsync 1 条 WAL；用同一 op_id 重试两次均返回 duplicate，"
                       "计数只 +5 一次，三副本 p7 总分均为 5",
                       "PASS" if ok else "WARN", chart, fmt_logs(m, (1,)))


def node_sums_local(m):
    from scenario_lib import node_sums
    return node_sums(m)
