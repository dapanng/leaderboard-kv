#!/usr/bin/env python3
"""依次真实执行全部实验场景，结果由 dashboard 落盘到 results/。

用法：
    python dashboard.py            # 终端 1，保持运行
    python experiments/run_all.py  # 终端 2，执行 9 个场景
"""
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "http://127.0.0.1:9000"
ORDER = ["replica_crash", "partition_dup", "delayed_reorder", "restart_memory_loss",
         "migration_crash", "hot_key", "cas_race", "clock_rollback", "lost_ack"]


def call(path, body=None, timeout=180):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def main():
    print("reset cluster ...")
    call("/api/reset", {})
    summary = []
    for name in ORDER:
        t0 = time.time()
        print("running %-22s ..." % name, end=" ", flush=True)
        try:
            res = call("/api/scenario/" + name, {}, timeout=300)
            print("%s  (%s)  %.1fs" % (res.get("verdict"), res.get("name"), time.time() - t0))
            summary.append({"name": name, "verdict": res.get("verdict"),
                            "conclusion": res.get("conclusion")})
        except Exception as e:
            print("FAILED: %s" % e)
            summary.append({"name": name, "verdict": "ERROR", "conclusion": str(e)})
    with open(os.path.join(ROOT, "results", "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("\nresults ->", os.path.join(ROOT, "results"))


if __name__ == "__main__":
    main()
