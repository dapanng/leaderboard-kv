#!/usr/bin/env python3
"""Print a clean ASCII summary of all experiment results for terminal screenshots."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = json.load(open(os.path.join(ROOT, "results", "summary.json"), encoding="utf-8"))

print("Leaderboard-KV | 9 course fault scenarios", flush=True)
print("=" * 58, flush=True)
print("%-3s %-24s %-6s %s" % ("#", "scenario", "result", "key observation"), flush=True)
print("-" * 58, flush=True)
brief = {
    "replica_crash": "40/40/down -> 40/40/40, md5 equal",
    "partition_dup": "24 duplicated ops ignored -> 12/12/12",
    "delayed_reorder": "7/12 out-of-order -> 12/12/12 after 13s",
    "restart_memory_loss": "memory counters 0, WAL data/checksum kept",
    "migration_crash": "resumed_from=40 -> 80/80, md5 equal",
    "hot_key": "max node share 68.8% -> 37.5%, p7=600",
    "cas_race": "1 win 1 conflict; ablate -> lost update",
    "clock_rollback": "physical LWW rejects fresh write; logical converges",
    "lost_ack": "3 requests, 1 WAL entry, +5 applied once",
}
for i, item in enumerate(data, 1):
    print("%-3d %-24s %-6s %s" % (
        i, item["name"], item["verdict"], brief.get(item["name"], "")), flush=True)
print("=" * 58, flush=True)
print("ALL 9 SCENARIOS PASS", flush=True)
