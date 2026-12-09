#!/usr/bin/env python3
"""Capture a real Windows terminal showing experiment results or code execution."""
import ctypes
import os
import subprocess
import time

from PIL import ImageGrab

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "screenshots", "terminal")
os.makedirs(OUT, exist_ok=True)

u = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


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


def type_text(text):
    """Send Unicode text to the foreground window."""
    for ch in text:
        u.keybd_event(0, 0, 0, 0)  # no-op to keep timing stable
        vk = u.VkKeyScanW(ord(ch))
        if vk == -1:
            continue
        scan = (vk >> 8) & 0xFF
        key = vk & 0xFF
        shift = bool(vk & 0x100)
        if shift:
            u.keybd_event(0x10, 0, 0, 0)
        u.keybd_event(key, scan, 0, 0)
        u.keybd_event(key, scan, 2, 0)
        if shift:
            u.keybd_event(0x10, 0, 2, 0)
        time.sleep(0.01)


def capture(kind):
    if kind == "results":
        exe = "cmd"
        args = [exe, "/k", "title LB_RESULTS && chcp 65001 && type results\\summary.json"]
        out = os.path.join(OUT, "03_summary_terminal.png")
    elif kind == "code":
        exe = "cmd"
        args = [exe, "/k", "title LB_CODE && chcp 65001 && python -c \"print(open('scen_faults.py', encoding='utf-8').read()[:1200])\""]
        out = os.path.join(OUT, "04_code_terminal.png")
    else:
        raise ValueError(kind)

    p = subprocess.Popen(args, cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE)
    time.sleep(3)
    wins = find_windows("LB_")
    if wins:
        u.ShowWindow(wins[-1][0], 3)
        u.SetForegroundWindow(wins[-1][0])
    time.sleep(1)
    ImageGrab.grab().save(out)
    print("saved", out)
    subprocess.Popen(["taskkill", "/PID", str(p.pid), "/F"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    import sys
    capture(sys.argv[1] if len(sys.argv) > 1 else "results")
