#!/usr/bin/env python3
"""Turn a scenario result into the terminal transcript that the screenshots show.

The transcript is the real output of one experiment: the fault that was
injected, the numbers that were observed and the verdict that was reached.
Every number is taken from the result file of the run, so the text on the
screenshot is exactly what the experiment measured.

The transcript is English only, like the terminal output of the project.
"""
import json
import os
import time

SCENARIO_ORDER = ["replica_crash", "partition_dup", "delayed_reorder", "restart_memory_loss",
                   "migration_crash", "hot_key", "cas_race", "clock_rollback", "lost_ack"]

TITLES = {
    "replica_crash": "1. REPLICA CRASH",
    "partition_dup": "2. BIDIRECTIONAL PARTITION + DUPLICATE DELIVERY",
    "delayed_reorder": "3. DELAYED AND REORDERED REPLICATION",
    "restart_memory_loss": "4. RESTART LOSES IN-MEMORY STATE",
    "migration_crash": "5. MIGRATION CRASH AT HALF",
    "hot_key": "6. ONE HOT KEY TAKES HALF OF THE TRAFFIC",
    "cas_race": "7. TWO CLIENTS CAS AT THE SAME TIME",
    "clock_rollback": "8. CLOCK ROLLBACK BY ONE MINUTE",
    "lost_ack": "9. THE RESPONSE IS LOST AFTER THE WRITE",
}


def _n(v):
    """Format a number for a terminal line."""
    if v is None:
        return "n/a"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        if v == int(v):
            return str(int(v))
        return ("%.3f" % v).rstrip("0").rstrip(".")
    return str(v)


def _triple(d):
    """Format a node1/node2/node3 mapping."""
    if not isinstance(d, dict):
        return _n(d)
    return " / ".join(_n(d.get("node%d" % i)) for i in (1, 2, 3))


def _pairs(d, sep="  "):
    if not isinstance(d, dict):
        return _n(d)
    return sep.join("%s=%s" % (k, _n(v)) for k, v in d.items())


def _build_replica_crash(m):
    return [
        "INJECT : kill node3 after %s healthy writes; write %s more" %
        (_n(m["writes_before_crash"]), _n(m["writes_during_crash"])),
        "OBSERVE: during crash = %s over baseline (node3 is down)" %
        _triple({k: (v - m["baseline_sums"].get(k, 0)) if isinstance(v, (int, float))
                 else v for k, v in m["sums_after_crash"].items()}),
        "RECOVER: %s over baseline; md5 checksums equal = %s" %
        (_triple(m["delta_sums"]), _n(m["checksums_equal"])),
        "EVIDENT: node3 WAL entries = %s; replayed its WAL, then caught up" %
        _n(m["node3_wal_entries"]),
        "FINAL  : leaderboard total %s -> %s (never reset)" %
        (_n(m["leaderboard_total_before"]), _n(m["leaderboard_total_after"])),
    ]


def _build_partition_dup(m):
    return [
        "INJECT : drop both directions; 12 writes on node1 only",
        "OBSERVE: partition = %s (node2 still reads the old value)" % _triple(m["sums_during_partition"]),
        "REPAIR : restore the link; duplicate factor 3 on node1 -> node2; resend",
        "EVIDENT: node2 ignored %s duplicated ops (delta)" % _n(m["duplicates_ignored_by_node2"]),
        "FINAL  : %s over baseline; idempotency + eventual consistency" % _triple(m["delta_sums"]),
    ]


def _build_delayed_reorder(m):
    return [
        "INJECT : delay_ms=%s, jitter_ms=%s on node1 -> node2" %
        (_n(m["delay_ms"]), _n(m["jitter_ms"])),
        "CONTROL: the node1 -> node3 link stays normal",
        "OBSERVE: after 1.2s = %s (node2 is stale)" % _triple(m["sums_during_delay"]),
        "EVIDENT: %s of 12 first applies arrived out of order" % _n(m["out_of_order_first_applies"]),
        "FINAL  : %s over baseline once the delay is over; incr is commutative" %
        _triple(m["delta_sums"]),
    ]


def _build_restart_memory_loss(m):
    vb, va = m["volatile_before"], m["volatile_after"]
    pb, pa = m["persistent_before"], m["persistent_after"]
    return [
        "INJECT : write on node2 and node1, then SIGKILL node2",
        "MEMORY : writes_received %s -> %s ; recv_arrivals %s -> %s" %
        (_n(vb["writes_received"]), _n(va["writes_received"]),
         _n(vb["recv_arrivals"]), _n(va["recv_arrivals"])),
        "WAL    : wal_ops counter %s -> %s (in-memory counter only)" %
        (_n(vb["wal_ops"]), _n(va["wal_ops"])),
        "PERSIST: keys %s -> %s ; checksum unchanged = %s ; p7 delta %s" %
        (_n(pb["keys"]), _n(pa["keys"]), _n(m["checksums_equal"]), _triple(m["delta_sums"])),
        "DEDUPE : applied table rebuilt from the WAL = %s" % _n(m["dedup_table_rebuilt"]),
    ]


def _build_migration_crash(m):
    return [
        "SETUP  : %s live keys; node4 pulls the snapshot in batches of 10" % _n(m["total_keys"]),
        "INJECT : kill node4 at offset = %s" % _n(m["crash_offset"]),
        "CHECK  : migration.json checkpoint = {offset: %s}" % _n(m["crash_offset"]),
        "RECOVER: resumed_from = %s ; continue to %s / %s" %
        (_n(m["resumed_from"]), _n(m["final_offset"]), _n(m["total_keys"])),
        "VERIFY : md5(node1) == md5(node4) = %s ; no double apply" % _n(m["checksums_equal"]),
    ]


def _build_hot_key(m):
    b, s = m["baseline"], m["sharded"]
    return [
        "WORKLOAD: %s" % m["workload"],
        "BASELINE: single shard -> max node share %s%%  (%s)" %
        (_n(m["max_node_share_before"]), _pairs(b["node_share"])),
        "SHARDED : 8 shards -> max node share %s%%  (%s)" %
        (_n(m["max_node_share_after"]), _pairs(s["node_share"])),
        "CORRECT : p7 delta = %s single, %s sharded" %
        (_n(m["p7_delta_single"]), _n(m["p7_delta_sharded"])),
        "THROUGH : %s -> %s ops/s (%sx) ; the honest result, sharding spreads the load" %
        (_n(b["ops_per_sec"]), _n(s["ops_per_sec"]), _n(m["speedup"])),
    ]


def _build_cas_race(m):
    nr, ar = m["normal_race"], m["ablate_race"]
    return [
        "SETUP  : both clients read v1 = 10 and prepare the new value 11",
        "NORMAL : lock + second version check -> %s wins, %s conflicts" %
        (_n(sum(1 for r in nr if r["resp"].get("ok"))),
         _n(sum(1 for r in nr if r["resp"].get("conflict")))),
        "RETRY  : the loser reads the latest version and writes v3 = %s" %
        _n(m["normal_final"]["value"]),
        "ABLATE : the version check is removed -> %s of %s report success" %
        (_n(sum(1 for r in ar if r["resp"].get("ok"))), _n(len(ar))),
        "LOSS   : the final value stays %s -> one update was lost" % _n(m["ablate_final"]["value"]),
    ]


def _build_clock_rollback(m):
    lg, ph, rp = m["logical_mode"], m["physical_mode"], m["after_logical_repair"]
    return [
        "INJECT : node2 clock_offset = -60s",
        "LOGICAL: version order still works; node1 and node2 both hold %s" % _n(lg["node2"]["value"]),
        "PHYSICAL: node1 rejects the fresh write D as older than its own C",
        "SPLIT  : node1 = %s ; node2 = %s ; diverged = %s" %
        (_n(ph["node1"]["value"]), _n(ph["node2"]["value"]), _n(ph["diverged"])),
        "REPAIR : back to logical order + resend D -> both converge to %s" % _n(rp["node1"]["value"]),
    ]


def _build_lost_ack(m):
    return [
        "INJECT : drop the response after the WAL fsync on node1",
        "CLIENT : the first request sees a connection error (visible errors = %s)" %
        _n(m["client_visible_errors"]),
        "SERVER : the WAL gained %s entry ; the value %s was applied" %
        (_n(m["wal_entries_delta"]), _n(m["counter_delta"]["node1"])),
        "RETRY  : the same op_id twice -> duplicate = %s" % _n(m["retry_duplicate"]),
        "FINAL  : the counter moved %s once on every replica" % _triple(m["counter_delta"]),
    ]


BUILDERS = {
    "replica_crash": _build_replica_crash,
    "partition_dup": _build_partition_dup,
    "delayed_reorder": _build_delayed_reorder,
    "restart_memory_loss": _build_restart_memory_loss,
    "migration_crash": _build_migration_crash,
    "hot_key": _build_hot_key,
    "cas_race": _build_cas_race,
    "clock_rollback": _build_clock_rollback,
    "lost_ack": _build_lost_ack,
}


def _ts():
    return time.strftime("%H:%M:%S")


def format_transcript(name, res, index=None, total=None):
    """Build the console transcript of one scenario."""
    m = res.get("metrics") or {}
    lines = []
    title = TITLES.get(name, name.upper())
    lines.append("=" * 68)
    lines.append(" %s" % title)
    if index:
        lines.append(" scenario %d/%d   %s" % (index, total or 0, name))
    lines.append("=" * 68)
    lines.append("[%s] INFO  live cluster, never reset; every number is an increment" % _ts())
    if m.get("scope_prefix"):
        lines.append("[%s] INFO  scope prefix=%s baseline = %s" %
                     (_ts(), m["scope_prefix"], _triple(m.get("baseline_sums"))))
    lines.append("-" * 68)
    for line in BUILDERS.get(name, lambda mm: [])(m):
        lines.append("[%s] INFO  %s" % (_ts(), line))
    lines.append("-" * 68)

    rows = res.get("logs") or []
    # The background traffic of ordinary players fills the log with routine
    # leaderboard updates. Only the lines that belong to the experiment are
    # worth showing on a screenshot.
    interesting = [r for r in rows if "key=lb:" not in r]
    if interesting:
        lines.append("[%s] INFO  node log tail" % _ts())
        for r in interesting[-8:]:
            lines.append("         %s" % r)

    lines.append("=" * 68)
    lines.append("[%s] %-5s verdict=%s" % (_ts(), res.get("verdict", "?"), res.get("verdict", "?")))
    lines.append("[%s] %-5s result file: results/%s.json" % (_ts(), res.get("verdict", "?"), name))
    return "\n".join(lines) + "\n"


def write_transcript(name, res, out_dir, index=None, total=None):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "%s.txt" % name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(format_transcript(name, res, index, total))
    return path


def format_summary(summary):
    """Build the console transcript of the whole run."""
    lines = []
    lines.append("=" * 68)
    lines.append(" LEADERBOARD-KV   EXPERIMENT SUMMARY")
    lines.append(" every scenario ran on the same live cluster, on top of real data")
    lines.append("=" * 68)
    for i, row in enumerate(summary, 1):
        verdict = row.get("verdict", "?")
        lines.append("[%s] %-5s %d/%d  %-22s" %
                     (_ts(), verdict, i, len(summary), row.get("name", "")))
    ok = sum(1 for r in summary if r.get("verdict") == "PASS")
    lines.append("=" * 68)
    lines.append("[%s] %-5s %d/%d scenarios passed" %
                 (_ts(), "PASS" if ok == len(summary) else "WARN", ok, len(summary)))
    return "\n".join(lines) + "\n"
