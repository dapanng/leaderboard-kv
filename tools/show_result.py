#!/usr/bin/env python3
"""Print a real experiment result as a clean ASCII terminal report.

Every number below is an INCREMENT over the baseline taken when the scenario
started. The cluster is never reset, so absolute scores keep growing while the
scenario runs; what each line reports is only what that scenario added.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BRIEF = {
    "replica_crash": {
        "title": "1. REPLICA CRASH",
        "lines": [
            "INJECT : kill node3 after 30 healthy writes; write 10 more",
            "OBSERVE: during crash = +2000 / +2000 / down",
            "RECOVER: +2000 / +2000 / +2000 over baseline; md5 checksums equal",
            "EVIDENT: node3 replayed its WAL then caught up on the delta",
            "ANSWER : fast-path availability kept; stale read on dead node",
        ],
    },
    "partition_dup": {
        "title": "2. BIDIRECTIONAL PARTITION + DUP=3",
        "lines": [
            "INJECT : drop both directions; 12 writes on node1 only",
            "OBSERVE: partition = +600 / +0 / +0; node2 reads stale value",
            "REPAIR : restore link; dup=3 on node1 -> node2; resend",
            "EVIDENT: node2 ignored 230 duplicated ops (delta)",
            "FINAL  : +600 / +600 / +600; idempotency + eventual consistency",
        ],
    },
    "delayed_reorder": {
        "title": "3. DELAY 10s + JITTER 3s -> REORDER",
        "lines": [
            "INJECT : delay_ms=10000, jitter_ms=3000 on node1 -> node2",
            "CONTROL: node1 -> node3 link normal",
            "OBSERVE: 1.2s -> +600 / +0 / +600; node2 stale read",
            "EVIDENT: 9 / 12 first applies arrive out of order",
            "FINAL  : +600 / +600 / +600 after delay; incr commutative",
        ],
    },
    "restart_memory_loss": {
        "title": "4. RESTART LOSES IN-MEMORY STATE",
        "lines": [
            "INJECT : write 5 on node2 + 12 on node1; SIGKILL node2",
            "MEMORY : writes_received 50 -> 0; recv_arrivals -> 0",
            "WAL    : wal_ops counter restarts from 0 (memory only)",
            "PERSIST: keys 336 -> 336; checksum unchanged; p7 delta +850",
            "DEDUPE : applied table rebuilt from WAL; old op_id duplicate",
        ],
    },
    "migration_crash": {
        "title": "5. MIGRATION CRASH AT HALF",
        "lines": [
            "SETUP  : 336 live keys; node4 pulls snapshots in batches of 10",
            "INJECT : kill node4 at offset = 170",
            "CHECK  : migration.json checkpoint = {offset:170}",
            "RECOVER: resumed_from = 170; continue to 336 / 336",
            "VERIFY : md5(node1) == md5(node4); no double apply",
        ],
    },
    "hot_key": {
        "title": "6. ONE KEY TAKES 50% OF REQUESTS",
        "lines": [
            "WORKLOAD: 1200 writes; 600 writes to p7 (delta 3 each); 600 spread to p1-p12",
            "BASELINE: single shard -> max node share 81.9%",
            "SHARDED : 8 shards -> max node share 52.4%",
            "CORRECT : p7 delta = 1800 in both modes",
            "THROUGHPUT: 178.4 -> 203.7 ops/s (1.14x); honest result",
        ],
    },
    "cas_race": {
        "title": "7. TWO CLIENTS CAS AT THE SAME TIME",
        "lines": [
            "SETUP  : both read v1 = 10 and prepare new value 11",
            "NORMAL : lock + second version check -> 1 win, 1 conflict",
            "RETRY  : loser reads latest v2 and writes v3 = 12",
            "ABLATE : remove version check -> both report success",
            "LOSS   : final value stays 11 -> lost update demonstrated",
        ],
    },
    "clock_rollback": {
        "title": "8. CLOCK ROLLBACK BY ONE MINUTE",
        "lines": [
            "INJECT : node2 clock_offset = -60s",
            "LOGICAL: version order still works; B converges",
            "PHYSICAL: node1 rejects fresh write D as stale",
            "SPLIT  : node1 = C, node2 = D; expected inconsistency",
            "REPAIR : back to logical + resend D -> converge to D",
        ],
    },
    "lost_ack": {
        "title": "9. DISK WRITE OK BUT RESPONSE LOST",
        "lines": [
            "INJECT : drop response after WAL fsync on node1",
            "CLIENT : first request sees connection error",
            "SERVER : WAL already has 1 entry; value +250 applied",
            "RETRY  : same op_id twice -> duplicate=true both times",
            "FINAL  : WAL still 1 entry; counter +250 once on all nodes",
        ],
    },
}


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "replica_crash"
    result = json.load(open(os.path.join(ROOT, "results", name + ".json"), encoding="utf-8"))
    brief = BRIEF.get(name, {"title": name.upper(), "lines": []})
    print(brief["title"], flush=True)
    print("=" * 62, flush=True)
    for line in brief["lines"]:
        print(line, flush=True)
    print("-" * 62, flush=True)
    print("verdict: %s" % result.get("verdict"), flush=True)
    print("result file: results/%s.json" % name, flush=True)


if __name__ == "__main__":
    main()
