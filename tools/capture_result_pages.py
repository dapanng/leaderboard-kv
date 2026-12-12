#!/usr/bin/env python3
"""Re-capture the nine result-page screenshots used by the Word report.

A small local HTTP server serves the real result files through the same API the
dashboard uses, and headless Chrome renders the real result page. No cluster
process is started: the numbers come from results/*.json written by the run.

Usage:
    python tools/capture_result_pages.py
"""
import json
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
RESULTS = os.path.join(ROOT, "results")
OUT = os.path.join(ROOT, "screenshots", "crops")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORT = 9107

# file name in crops/ -> scenario name
PAGES = {
    "02_replica_crash.png": "replica_crash",
    "03_partition_dup.png": "partition_dup",
    "09_delayed_reorder.png": "delayed_reorder",
    "10_restart_memory_loss.png": "restart_memory_loss",
    "08_migration_crash.png": "migration_crash",
    "04_hot_key.png": "hot_key",
    "05_cas_race.png": "cas_race",
    "06_clock_rollback.png": "clock_rollback",
    "07_lost_ack.png": "lost_ack",
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body, ctype):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        if p == "/results.html":
            self._send(open(os.path.join(WEB, "results.html"), encoding="utf-8").read(),
                       "text/html; charset=utf-8")
        elif p == "/style.css":
            self._send(open(os.path.join(WEB, "style.css"), encoding="utf-8").read(),
                       "text/css; charset=utf-8")
        elif p.startswith("/api/results/"):
            name = p.rsplit("/", 1)[-1]
            path = os.path.join(RESULTS, name + ".json")
            if os.path.exists(path):
                self._send(open(path, encoding="utf-8").read(), "application/json; charset=utf-8")
            else:
                self._send("{}", "application/json")
        else:
            self._send("not found", "text/plain")


def render(html_path, name, out_path):
    tmp = os.path.join(ROOT, "logs", "capture_%s.png" % name)
    if os.path.exists(tmp):
        os.remove(tmp)
    cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
           "--force-device-scale-factor=1", "--window-size=1680,3000",
           "--virtual-time-budget=6000", "--screenshot=%s" % tmp,
           "http://127.0.0.1:%d/results.html?name=%s" % (PORT, name)]
    subprocess.run(cmd, cwd=ROOT, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=90)
    if not os.path.exists(tmp):
        print("MISSING", name)
        return
    img = Image.open(tmp).convert("RGB")
    # The report expects a compact full-page picture. The tall window shows
    # the whole page; trim the empty space below the footer before scaling.
    # A row-by-row scan is used instead of getbbox() because the scrollbar
    # would otherwise keep the whole window height in the bounding box.
    import numpy as np
    arr = np.asarray(img).astype(int)
    bg = arr[0, 0]
    diff = np.max(np.abs(arr - bg), axis=2)
    counts = (diff > 12).sum(axis=1)
    rows = np.where(counts > 4)[0]
    if len(rows):
        bottom = min(int(rows[-1]) + 40, img.height)
        img = img.crop((0, 0, img.width, bottom))
    img = img.resize((1680, 1020), Image.LANCZOS)
    img.save(out_path)
    print("saved", out_path, img.size)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.5)
    os.makedirs(OUT, exist_ok=True)
    try:
        for filename, name in PAGES.items():
            render(OUT, name, os.path.join(OUT, filename))
    finally:
        srv.shutdown()


if __name__ == "__main__":
    main()
