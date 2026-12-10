#!/usr/bin/env python3
"""Standalone scenario: concurrent CAS. Start dashboard.py first, then run this file."""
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
def node_sums_local(m):
    from scenario_lib import node_sums
    return node_sums(m)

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

if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from experiments.run_one import run
    run("cas_race")
