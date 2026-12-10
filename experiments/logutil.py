#!/usr/bin/env python3
"""Shared terminal log format: English only, timestamped, no prose."""
import time


def log(level, msg):
    print("[%s] %-5s %s" % (time.strftime("%H:%M:%S"), level.upper(), msg), flush=True)
