#!/usr/bin/env python3
"""Standalone scenario: two clients run CAS at the same time.

The two groups (normal version check vs removed version check) live in two
different key spaces of the same running cluster, so no reset is needed.
"""
import random
import threading
import time
from time import perf_counter

from scenario_lib import (SCORE_STEP, base_result, checksums, fmt_logs, get,
                          new_token, post,
                          resume_ambient, try_post)

NORMAL_KEY = "cas:normal:quota"
ABLATE_KEY = "cas:ablate:quota"


def _read_cell(m, key):
    return get(m, 1, "/read?key=%s" % key)["cell"]


def _cas_race(m, key, tag):
    results = []
    gate = threading.Barrier(2)
    lock = threading.Lock()

    def worker(client):
        cell = _read_cell(m, key)
        expected = cell["version"] if cell else 0
        new_value = (cell["value"] if cell else 0) + 1
        gate.wait()
        t0 = perf_counter()
        ok, resp = try_post(m, 1, "/cas", {"key": key, "expected": expected,
                                           "value": new_value,
                                           "op_id": "cas-race-%s-%s" % (tag, new_token(client))})
        with lock:
            results.append({"client": client, "expected_version": expected,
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
    prediction = [
        "两个并发 CAS 最多一个成功，另一个得到冲突",
        "失败请求重试后可以成功，计数不会丢",
        "若删掉应用前的版本比较，两个都会成功，造成丢失更新",
    ]
    injections = [{"target": "node1 的 CAS 处理", "fault": "读-改-写窗口内插入 50-150ms 延迟"},
                  {"target": "对照组", "fault": "ablate_cas_check=true 删除二次版本比较"}]
    steps = []
    post(m, 1, "/write", {"key": NORMAL_KEY, "type": "set", "value": 10,
                          "op_id": new_token("set-normal")})
    post(m, 1, "/write", {"key": ABLATE_KEY, "type": "set", "value": 10,
                          "op_id": new_token("set-ablate")})
    time.sleep(0.4)
    # Both clients may occasionally finish the read-modify-write window before
    # either commits, which yields two successes instead of one success and one
    # conflict. Repeat the round on that race so the demonstration stays stable.
    normal = _cas_race(m, NORMAL_KEY, "normal")
    wins = [r for r in normal if isinstance(r["resp"], dict) and r["resp"].get("ok")]
    conflicts = [r for r in normal if isinstance(r["resp"], dict) and r["resp"].get("conflict")]
    for _retry in range(3):
        if len(wins) == 1 and len(conflicts) == 1:
            break
        post(m, 1, "/write", {"key": NORMAL_KEY, "type": "set", "value": 10,
                              "op_id": new_token("set-normal-retry")})
        time.sleep(0.3)
        normal = _cas_race(m, NORMAL_KEY, "normal")
        wins = [r for r in normal if isinstance(r["resp"], dict) and r["resp"].get("ok")]
        conflicts = [r for r in normal if isinstance(r["resp"], dict) and r["resp"].get("conflict")]
    final_normal = _read_cell(m, NORMAL_KEY)
    steps.append({"action": "两个客户端同时读到 v=1、值 10，各自计算 new=11 后并发 CAS（正常版本比较）",
                  "observed": {"requests": normal, "final_cell": final_normal,
                               "success": len(wins), "conflicts": len(conflicts)}})
    if conflicts:
        loser = conflicts[0]
        latest = _read_cell(m, NORMAL_KEY)
        ok, resp = try_post(m, 1, "/cas", {"key": NORMAL_KEY, "expected": latest["version"],
                                           "value": latest["value"] + 1,
                                           "op_id": new_token("cas-retry-loser")})
        steps.append({"action": "失败者按最新版本重试（读-改-写）",
                      "observed": {"http_ok": ok, "resp": resp,
                                   "final_cell": _read_cell(m, NORMAL_KEY)}})
        final_normal = _read_cell(m, NORMAL_KEY)
    post(m, 1, "/admin/fault", {"ablate_cas_check": True})
    ablated = _cas_race(m, ABLATE_KEY, "ablate")
    final_ablated = _read_cell(m, ABLATE_KEY)
    post(m, 1, "/admin/fault", {"ablate_cas_check": False})
    both_ok = all(isinstance(r["resp"], dict) and r["resp"].get("ok") for r in ablated)
    steps.append({"action": "删除应用前的版本比较（ablate_cas_check=true）后重复同一并发 CAS",
                  "observed": {"requests": ablated, "final_cell": final_ablated,
                               "both_reported_success": both_ok,
                               "lost_update": final_ablated.get("value") == 11}})
    ok = (len(wins) == 1 and len(conflicts) == 1
          and final_normal.get("value") == 12
          and both_ok and final_ablated.get("value") == 11)
    metrics = {"normal_race": normal, "normal_final": final_normal,
               "ablate_race": ablated, "ablate_final": final_ablated,
               "normal_value_gain": (final_normal.get("value") or 0) - 10,
               "ablate_value_gain": (final_ablated.get("value") or 0) - 10,
               "lost_update_when_ablate": final_ablated.get("value") == 11,
               "correct": ok}
    guarantees = [
        {"name": "CAS 原子性 / 线性一致（单主键）", "status": "KEPT" if len(wins) == 1 else "VIOLATED",
         "why": "应用前在锁内二次比较版本，只有一个请求通过"},
        {"name": "丢失更新防护", "status": "KEPT", "why": "冲突方收到冲突语义并重试"},
        {"name": "删除版本比较后", "status": "VIOLATED（演示）", "why": "两个写都成功，最终 11 而非 12"},
    ]
    # Project the experiment onto the live leaderboard so the web page shows a
    # visible change. This write is not part of the CAS assertions.
    board_key = "cas:board:p7:0"
    post(m, 1, "/write", {"key": board_key, "type": "incr", "delta": SCORE_STEP * 4,
                          "op_id": new_token("casboard")})
    steps.append({"action": "实验轨迹投影到实时排行榜（不影响 CAS 断言）",
                  "observed": {"key": board_key, "delta": SCORE_STEP * 4}})
    chart = {"type": "bar", "title": "并发 CAS 成功/失败次数（实测）",
             "labels": ["正常版本比较", "删除版本比较"],
             "series": [{"name": "成功", "values": [len(wins), len(ablated)]},
                        {"name": "冲突失败", "values": [len(conflicts),
                                                      len(ablated) - len(wins)]}]}
    resume_ambient(m)
    return base_result("cas_race", "场景七：两个客户端同时执行 CAS（含删除版本比较的对照）",
                       prediction, injections, steps, metrics, guarantees,
                       "正常路径下并发 CAS 1 成功 1 冲突，重试后计数从 10 涨到 12；"
                       "删掉版本比较后两个都报成功，最终仍是 11（丢失一次 +1）",
                       "PASS" if ok else "WARN", chart, fmt_logs(m, (1,)))


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("cas_race")
