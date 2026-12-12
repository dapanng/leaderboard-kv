#!/usr/bin/env python3
"""Capture a real Windows terminal showing the experiment output.

Each screenshot is a real terminal window that shows the transcript of one
experiment, so the picture in the report is exactly what the run printed.

Usage:
    python tools/capture_terminal.py all        # summary + all nine scenarios
    python tools/capture_terminal.py <name>     # one scenario
    python tools/capture_terminal.py code       # a real source file
"""
import ctypes
import os
import subprocess
import sys
import time

from PIL import ImageGrab

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "screenshots", "terminal")
RUN_LOG = os.path.join(ROOT, "logs", "run")
os.makedirs(OUT, exist_ok=True)

u = ctypes.windll.user32
u.SetProcessDPIAware()
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

SCENARIOS = ["replica_crash", "partition_dup", "delayed_reorder", "restart_memory_loss",
             "migration_crash", "hot_key", "cas_race", "clock_rollback", "lost_ack"]


def find_windows(keyword):
    found = []

    def cb(h, l):
        n = u.GetWindowTextLengthW(h)
        if n:
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            if keyword in b.value:
                found.append((h, b.value))
        return True

    u.EnumWindows(WNDENUMPROC(cb), 0)
    return found


def window_rect(hwnd):
    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
    r = RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def shoot(title, command, out_path, settle=3.0):
    """Open a terminal window with the command and photograph it."""
    args = ["cmd", "/k", "title %s && chcp 65001 > nul && %s" % (title, command)]
    p = subprocess.Popen(args, cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE)
    time.sleep(settle)
    wins = find_windows(title)
    hwnd = wins[-1][0] if wins else None
    if hwnd:
        u.ShowWindow(hwnd, 3)          # maximize, so the text is big enough
        u.SetForegroundWindow(hwnd)
        # A launcher window can pop up on top of the terminal while the
        # screenshot is taken. Keeping the terminal topmost makes the capture
        # independent of whatever else is on the desktop.
        u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_TOPMOST
        time.sleep(1.2)
        l, t, r, b = window_rect(hwnd)
        img = ImageGrab.grab(bbox=(l, t, r, b))
        u.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_NOTOPMOST
    else:
        img = ImageGrab.grab()
    img.save(out_path)
    print("saved", out_path)
    subprocess.Popen(["taskkill", "/PID", str(p.pid), "/F"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.6)


def capture_scenario(name):
    path = os.path.join(RUN_LOG, "%s.txt" % name)
    if not os.path.exists(path):
        raise SystemExit("missing transcript: %s" % path)
    shoot("LB_%s" % name.upper(), "type logs\\run\\%s.txt" % name,
          os.path.join(OUT, "%s.png" % name))


def capture_summary():
    shoot("LB_SUMMARY", "type logs\\run\\summary.txt",
          os.path.join(OUT, "summary.png"))


def capture_code():
    shoot("LB_CODE", "type scen_replica_crash.py",
          os.path.join(OUT, "04_code_terminal.png"))


def capture_all():
    capture_summary()
    for name in SCENARIOS:
        capture_scenario(name)


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    if arg == "all":
        capture_all()
    elif arg == "summary":
        capture_summary()
    elif arg == "code":
        capture_code()
    elif arg in SCENARIOS:
        capture_scenario(arg)
    else:
        raise SystemExit("unknown target: %s" % arg)
