#!/usr/bin/env python3
"""Cluster process orchestration shared by the dashboard and standalone runs.

A Manager owns the node.py child processes and injects faults into them.
The dashboard serves one Manager over HTTP; a standalone scenario run builds
its own Manager, so a scenario never depends on the dashboard being up.

Data is never wiped between scenarios. The cluster keeps serving traffic and
keeps its leaderboard history, so every scenario observes the effect of a
fault on top of the state that already exists.
"""
import json
import os
import random
import subprocess
import sys
import threading
import time
import urllib.request
ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

DEFAULT_PORTS = {1: 7001, 2: 7002, 3: 7003, 4: 7004}
STANDALONE_PORTS = {1: 7101, 2: 7102, 3: 7103, 4: 7104}

PLAYERS = ["p%d" % i for i in range(1, 13)]
HOT_PLAYER = "p7"
BG_PLAYERS = [p for p in PLAYERS if p != HOT_PLAYER]

# Baseline scores for a realistic leaderboard display (p7 is the hot player and ranks first)
DEMO_TOTALS = {"p7": 9850, "p1": 8420, "p3": 7960, "p12": 7310, "p5": 6890,
               "p9": 6420, "p2": 5980, "p11": 5540, "p4": 5120, "p8": 4780,
               "p6": 4310, "p10": 3960}
DEMO_WEIGHTS = [16, 15, 14, 13, 12, 11, 10, 9]


class Manager:
    """Owns the node processes and the fault-injection surface."""

    def __init__(self, root=ROOT, ports=None, data_sub="data", log_sub="logs"):
        self.root = root
        self.ports = dict(ports or DEFAULT_PORTS)
        self.data_sub = data_sub
        self.log_sub = log_sub
        self.procs = {}
        self.pumps = {}
        self.lock = threading.RLock()
        self._bg_stop = None
        self._bg_thread = None
        self.last_spawn = {}

    # ----- process lifecycle -------------------------------------------------

    def url(self, nid):
        return "http://127.0.0.1:%d" % self.ports[nid]

    def data_dir(self, nid):
        return os.path.join(self.root, self.data_sub, "node%d" % nid)

    def _cmd(self, nid, join_from=None):
        peers = ",".join("%d:%d" % (i, self.ports[i]) for i in (1, 2, 3, 4))
        cmd = [PY, os.path.join(self.root, "node.py"), "--id", str(nid),
               "--port", str(self.ports[nid]),
               "--data", self.data_dir(nid),
               "--peers", peers]
        if join_from:
            cmd += ["--join-from", join_from]
        return cmd

    def _pump(self, stream, path):
        """Copy a child pipe into a log file.

        The child output is read from a pipe instead of an inherited file
        handle. A child that inherits a file handle from a long lived parent
        can be stopped by the sandbox before it writes anything, and then the
        log file stays empty and the exit code tells nothing. A pipe is
        anonymous, so the child keeps running and its output still ends up in
        the same log file.
        """
        try:
            with open(path, "w", encoding="utf-8") as f:
                for line in iter(stream.readline, b""):
                    if not line:
                        break
                    f.write(line.decode("utf-8", "replace"))
                    f.flush()
        except (OSError, ValueError):
            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    def _start_pumps(self, proc, out_path, err_path):
        """Attach the reader threads that keep the log files up to date."""
        threads = []
        if proc.stdout is not None:
            threads.append(threading.Thread(target=self._pump, args=(proc.stdout, out_path), daemon=True))
        if proc.stderr is not None:
            threads.append(threading.Thread(target=self._pump, args=(proc.stderr, err_path), daemon=True))
        for t in threads:
            t.start()
        return threads

    def spawn(self, nid, join_from=None):
        """Start one node process and wait until it answers /health.

        Every attempt gets its own log file, so a node that dies right after
        it was started can be inspected without guessing which attempt the
        output belongs to. A start that does not come up is retried, because a
        node that lost a race for its port must still end the scenario alive.
        """
        os.makedirs(self.data_dir(nid), exist_ok=True)
        os.makedirs(os.path.join(self.root, self.log_sub), exist_ok=True)
        last = {}
        for attempt in range(3):
            # A leftover process of an earlier run would keep the port and
            # answer the health probe, so it is stopped before the new node
            # is started.
            self.kill_orphans(nid)
            self.wait_port_free(nid, timeout=10.0)
            stamp = time.strftime("%H%M%S") + "-%03d" % (int(time.time() * 1000) % 1000)
            path = os.path.join(self.root, self.log_sub,
                                "node%d.%s.log" % (nid, stamp))
            # stdout and stderr go to separate files, so a traceback that is
            # printed during the startup is never mixed into the normal log
            # and the reason of a failed start stays readable.
            err_path = path[:-4] + ".err"
            open(path, "w", encoding="utf-8").close()
            open(err_path, "w", encoding="utf-8").close()
            env = dict(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            with self.lock:
                proc = subprocess.Popen(self._cmd(nid, join_from), cwd=self.root,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        env=env)
                self.procs[nid] = proc
                self.pumps[nid] = self._start_pumps(proc, path, err_path)
            # A child that dies right away is polled early, so the exit code
            # of a short lived process is not lost when the health check runs
            # into its timeout.
            time.sleep(0.3)
            early = proc.poll()
            pid = proc.pid
            # The health check has to confirm that the node which answers is
            # the process that was just started. A leftover process of an
            # earlier run can still hold the port and would answer the probe,
            # so the new child would look healthy while it is in fact unable
            # to bind the port itself.
            if self.wait_health(nid, pid=pid):
                rep = self.spawn_report(nid, path)
                rep["log_path"] = path
                rep["err_path"] = err_path
                rep["attempt"] = attempt + 1
                rep["pid"] = pid
                self.last_spawn[nid] = rep
                return rep
            last = self.spawn_report(nid, path)
            last["log_path"] = path
            last["err_path"] = err_path
            last["early_returncode"] = early
            last["attempt"] = attempt + 1
            last["pid"] = pid
            self.kill(nid)
            time.sleep(0.5)
        self.last_spawn[nid] = last
        return last

    def spawn_report(self, nid, path=None):
        """Explain the last spawn of one node: exit code plus the log tail.

        A node that dies right after it is spawned leaves no traceback behind,
        so the reason has to be read from the process state and the log file.
        """
        p = self.procs.get(nid)
        rc = p.poll() if p is not None else None
        tail = ""
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    tail = f.read()
            except OSError:
                pass
        return {"node": nid, "returncode": rc, "alive": self.alive(nid), "log_tail": tail}

    def wait_health(self, nid, timeout=8.0, pid=None):
        """Wait until a node answers on its port.

        When a pid is given, the answer has to come from exactly that
        process. A node that was left over from an earlier run can still own
        the port and would answer the probe, and then the caller would think
        that the node it has just started is up while it is not.
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(self.url(nid) + "/health", timeout=0.5) as r:
                    data = json.loads(r.read())
                    if data.get("ok"):
                        if pid is None or data.get("pid") == pid:
                            return True
            except Exception:
                pass
            time.sleep(0.15)
        return False

    def alive(self, nid):
        p = self.procs.get(nid)
        return p is not None and p.poll() is None

    def kill(self, nid):
        """Stop one node and wait until its port is really free again.

        On Windows the socket of a killed process can stay busy for a moment,
        and a node that is started too early would fail to bind its port. The
        port is therefore polled until it accepts a new socket again.
        """
        with self.lock:
            p = self.procs.get(nid)
            if p and p.poll() is None:
                p.kill()
                try:
                    p.wait(timeout=5)
                except Exception:
                    pass
            self.procs.pop(nid, None)
            self.pumps.pop(nid, None)
        self.wait_port_free(nid, timeout=10.0)

    def kill_orphans(self, nid):
        """Stop every process that still serves this node's port.

        A node can be left behind when a run is interrupted, and such a
        leftover keeps the port busy and answers the health probe. The new
        child would then fail to bind the port and die silently, while the
        probe would still be answered by the leftover. Finding the leftover
        by the port it owns and stopping it keeps the cluster honest.
        """
        import socket
        for _ in range(10):
            pid = self.port_owner_pid(nid)
            if not pid:
                return True
            self.terminate_pid(pid)
            time.sleep(0.3)
        return self.port_owner_pid(nid) is None

    def port_owner_pid(self, nid, port=None):
        """Find the process that listens on a port, if any.

        The port can be given directly, which is used for the dashboard port
        that does not belong to any node.
        """
        if port is None:
            port = self.ports[nid]
        try:
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 timeout=10).stdout.decode("utf-8", "replace")
        except Exception:
            return None
        for line in out.splitlines():
            parts = line.split()
            if len(parts) < 5:
                continue
            local = parts[1]
            if not local.endswith(":%d" % port):
                continue
            if parts[3].upper() != "LISTENING":
                continue
            try:
                return int(parts[-1])
            except ValueError:
                return None
        return None

    def terminate_pid(self, pid):
        """Stop a process that was found by its port."""
        if not pid:
            return
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=15)
        except Exception:
            pass

    def wait_port_free(self, nid, timeout=10.0):
        """Block until the node's TCP port can be bound again.

        The socket is bound without SO_REUSEADDR on purpose. With that option
        Windows reports the port as free even while another process is still
        listening on it, and the node that is started next would fail to
        bind the port and die without a message.
        """
        import socket
        deadline = time.time() + timeout
        while time.time() < deadline:
            s = socket.socket()
            try:
                s.bind(("127.0.0.1", self.ports[nid]))
                s.close()
                return True
            except OSError:
                s.close()
                time.sleep(0.2)
        return False

    def shutdown(self):
        for nid in list(self.procs):
            self.kill(nid)

    # ----- data handling -----------------------------------------------------

    def _clear_node_files(self, nid):
        ddir = self.data_dir(nid)
        os.makedirs(ddir, exist_ok=True)
        for fn in ("wal.jsonl", "node.log", "migration.json"):
            fp = os.path.join(ddir, fn)
            try:
                open(fp, "w", encoding="utf-8").close()
            except OSError:
                pass
        try:
            open(os.path.join(self.root, self.log_sub, "node%d.out" % nid), "w",
                 encoding="utf-8").close()
        except OSError:
            pass

    def reset(self):
        """Wipe the whole cluster. Only used for an explicit fresh start."""
        for nid in list(self.procs):
            self.kill(nid)
        for nid in (1, 2, 3, 4):
            self._clear_node_files(nid)
        for nid in (1, 2, 3):
            self.spawn(nid)
        time.sleep(0.4)
        return {"ok": True}

    def reset_node(self, nid):
        """Clear one node's own files, e.g. a node that is about to join."""
        self.kill(nid)
        self._clear_node_files(nid)
        return {"ok": True}

    def seed_demo_scores(self):
        """Give every player a realistic starting score, but only where it is missing.

        Existing scores are never overwritten, so the leaderboard keeps growing
        across a whole session instead of being reset to a fixed picture.
        """
        for nid in (1, 2, 3):
            if not self.alive(nid):
                self.spawn(nid)
        for player, total in DEMO_TOTALS.items():
            for shard, weight in enumerate(DEMO_WEIGHTS):
                key = "lb:%s:%d" % (player, shard)
                if self._has_key(key):
                    continue
                value = int(round(total * weight / 100.0))
                req = urllib.request.Request(
                    self.url(1) + "/write", method="POST",
                    data=json.dumps({"key": key, "type": "set",
                                     "value": value, "op_id": "demo-%s-%d" % (player, shard)}).encode(),
                    headers={"Content-Type": "application/json"})
                try:
                    urllib.request.urlopen(req, timeout=3).read()
                except Exception:
                    pass
        time.sleep(0.5)
        return {"ok": True, "players": len(DEMO_TOTALS), "shards": len(DEMO_WEIGHTS)}

    def _has_key(self, key):
        try:
            with urllib.request.urlopen(self.url(1) + "/read?key=%s" % key, timeout=1.0) as r:
                return json.loads(r.read()).get("cell") is not None
        except Exception:
            return False

    # ----- observation -------------------------------------------------------

    def status(self, nid):
        try:
            with urllib.request.urlopen(self.url(nid) + "/admin/status", timeout=1.0) as r:
                st = json.loads(r.read())
            st["up"] = True
            return st
        except Exception:
            return {"id": nid, "port": self.ports[nid], "up": False, "keys": 0, "wal_ops": 0,
                    "lamport": 0, "dupes_ignored": 0, "writes_received": 0, "logs": [],
                    "faults": {}, "clock_offset": 0, "conflict_mode": "logical",
                    "ablate_cas_check": False, "migration": {}, "recv_arrivals": []}

    def cluster_status(self):
        nodes = [self.status(i) for i in (1, 2, 3)]
        if self.alive(4):
            nodes.append(self.status(4))
        leader = next((n for n in nodes[:3] if n["up"]), None)
        board = []
        if leader:
            for p in PLAYERS:
                try:
                    with urllib.request.urlopen(self.url(leader["id"]) + "/sum?player=%s&shards=8" % p,
                                                timeout=0.6) as r:
                        d = json.loads(r.read())
                    board.append({"player": p, "sum": d["sum"]})
                except Exception:
                    board.append({"player": p, "sum": None})
        lag = {}
        for p in (HOT_PLAYER,):
            for n in nodes[:3]:
                if n["up"]:
                    try:
                        with urllib.request.urlopen(self.url(n["id"]) + "/sum?player=%s&shards=8" % p,
                                                    timeout=0.6) as r:
                            lag["node%d" % n["id"]] = json.loads(r.read())["sum"]
                    except Exception:
                        pass
                else:
                    lag["node%d" % n["id"]] = "down"
        return {"nodes": nodes, "leaderboard": board, "hot_player_sums": lag,
                "time": round(time.time(), 2)}

    # ----- background business traffic --------------------------------------

    def ambient_running(self):
        return self._bg_thread is not None and self._bg_thread.is_alive()

    def ambient_start(self, rate=0.2):
        """Keep the leaderboard alive: ordinary players keep scoring.

        The traffic only touches the non-hot players, so a scenario that
        measures the hot player stays exactly readable while the cluster is
        genuinely busy carrying live writes.
        """
        if self.ambient_running():
            return {"ok": True, "already_running": True}
        self._bg_stop = threading.Event()
        stop = self._bg_stop

        def worker():
            rnd = random.Random()
            while not stop.is_set():
                player = rnd.choice(BG_PLAYERS)
                shard = rnd.randrange(8)
                body = {"key": "lb:%s:%d" % (player, shard), "type": "incr",
                        "delta": rnd.choice([1, 1, 2, 3, 5])}
                req = urllib.request.Request(
                    self.url(1) + "/write", method="POST",
                    data=json.dumps(body).encode(),
                    headers={"Content-Type": "application/json"})
                try:
                    urllib.request.urlopen(req, timeout=3).read()
                except Exception:
                    pass
                stop.wait(rate)

        self._bg_thread = threading.Thread(target=worker, daemon=True)
        self._bg_thread.start()
        return {"ok": True, "rate": rate}

    def ambient_stop(self):
        if self._bg_stop is not None:
            self._bg_stop.set()
        self._bg_thread = None
        self._bg_stop = None
        return {"ok": True}
