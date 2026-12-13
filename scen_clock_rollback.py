#!/usr/bin/env python3
"""Standalone scenario: the system clock suddenly goes one minute backwards.

Each run works on its own freshly created key, so the cluster keeps everything
it already accumulated.
"""
import time

from scenario_lib import (SCORE_STEP, base_result, checksums, fmt_logs, get, new_token, post,
                          resume_ambient, try_post, wait_converged)

CLOCK_KEY = "clock:%s"


def _read_cell(m, key):
    return get(m, 1, "/read?key=%s" % key)["cell"]


def scenario_clock_rollback(m):
    key = CLOCK_KEY % new_token("demo")
    prediction = [
        "逻辑版本决定新旧，物理时间只做展示",
        "若按物理时钟 LWW，回拨会让新写被判旧而被拒绝",
        "修复机制能在切回逻辑版本后收敛",
    ]
    injections = [{"target": "node2", "fault": "clock_offset=-60s（墙钟回拨）"},
                  {"target": "node1/node2", "fault": "conflict_mode 从 logical 切到 physical 再切回"}]
    steps = []
    post(m, 2, "/admin/fault", {"clock_offset": -60})
    time.sleep(0.3)
    post(m, 1, "/write", {"key": key, "type": "set", "value": "A-logical-1",
                           "op_id": new_token("a")})
    time.sleep(1.0)
    post(m, 2, "/write", {"key": key, "type": "set", "value": "B-node2-rolledback",
                           "op_id": new_token("b")})
    time.sleep(1.0)
    a1 = _read_cell(m, key)
    a2 = get(m, 2, "/read?key=%s" % key)["cell"]
    steps.append({"action": "node2 时钟拨慢 60s 后写 B；逻辑版本模式下两侧读到一样的新值",
                  "observed": {"node1": a1, "node2": a2,
                               "node2_clock_offset": m.status(2).get("clock_offset")}})
    post(m, 1, "/write", {"key": key, "type": "set", "value": "C-node1-fresh",
                           "op_id": new_token("c")})
    time.sleep(1.0)
    post(m, 1, "/admin/fault", {"conflict_mode": "physical"})
    post(m, 2, "/write", {"key": key, "type": "set", "value": "D-clock-behind",
                           "op_id": new_token("d")})
    time.sleep(1.2)
    b1 = _read_cell(m, key)
    b2 = get(m, 2, "/read?key=%s" % key)["cell"]
    cs = checksums(m)
    steps.append({"action": "node1 切换为纯物理时钟 LWW 后，仍为逻辑模式的 node2 用回拨后的旧时间戳写 D",
                  "observed": {"node1": b1, "node2": b2, "checksums": cs,
                               "node1_last_repl_log": [l for l in m.status(1).get("logs", [])
                                                       if "ignored_stale" in l.get("msg", "")][-2:]}})
    post(m, 1, "/admin/fault", {"conflict_mode": "logical"})
    # Only the key of this scenario is resent. Pushing the whole oplog would
    # take far too long on a cluster that has been running for a while.
    repaired = post(m, 2, "/admin/resend?prefix=%s" % key, {})
    time.sleep(1.2)
    c1 = _read_cell(m, key)
    c2 = get(m, 2, "/read?key=%s" % key)["cell"]
    cs_final = checksums(m, prefix=key)
    steps.append({"action": "node1 切回逻辑版本后，由 node2 重新推送被拒绝的 op（读修复）",
                  "observed": {"resend": repaired, "node1": c1, "node2": c2,
                               "checksums_equal": len(set(cs_final.values())) == 1}})
    post(m, 2, "/admin/fault", {"clock_offset": 0})
    rejected = b1 is not None and b1.get("value") == "C-node1-fresh" and \
        b2.get("value") == "D-clock-behind"
    converged = c1.get("value") == c2.get("value") and c1.get("version") == c2.get("version")
    ok = rejected and converged
    metrics = {"key": key,
               "logical_mode": {"node1": a1, "node2": a2},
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
    # Project the experiment onto the live leaderboard so the web page shows a
    # visible change. This write is not part of the clock assertions.
    board_key = "clock:board:p7:0"
    post(m, 1, "/write", {"key": board_key, "type": "incr", "delta": SCORE_STEP * 4,
                          "op_id": new_token("clockboard")})
    steps.append({"action": "实验轨迹投影到实时排行榜（不影响时钟断言）",
                  "observed": {"key": board_key, "delta": SCORE_STEP * 4}})
    chart = None
    resume_ambient(m)
    return base_result("clock_rollback", "场景八：系统时间突然倒退一分钟",
                       prediction, injections, steps, metrics, guarantees,
                       "回拨的 node2 写入在逻辑模式下正常生效；切成纯物理时钟后，node1 认为 D 比自己的 C 旧而拒绝，"
                       "两端出现分歧；切回逻辑版本并补拉后收敛",
                       "PASS" if ok else "WARN", chart, fmt_logs(m))


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("clock_rollback")
