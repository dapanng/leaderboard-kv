#!/usr/bin/env python3
"""运行单个场景：python experiments/run_one.py <scenario_name>。

也可直接运行独立场景文件，例如：
    python scen_hot_key.py
"""
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "http://127.0.0.1:9000"


def call(path, body=None, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def run(name):
    """通过 dashboard API 运行一个场景，结果写入 results/<name>.json。"""
    try:
        call("/api/status", timeout=2)
    except Exception:
        print("ERROR: dashboard 未启动。请先在一个终端运行：python dashboard.py")
        return None
    t0 = time.time()
    print("running %-22s ..." % name, end=" ", flush=True)
    try:
        res = call("/api/scenario/" + name, {}, timeout=300)
        print("%s  (%.1fs)" % (res.get("verdict"), time.time() - t0))
        print("conclusion:", res.get("conclusion"))
        print("result ->", os.path.join(ROOT, "results", name + ".json"))
        return res
    except Exception as e:
        print("FAILED:", e)
        return None


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: python experiments/run_one.py <scenario_name>")
        sys.exit(1)
    run(sys.argv[1])
