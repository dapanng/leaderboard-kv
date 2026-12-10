#!/usr/bin/env python3
"""统一终端日志格式：纯英文、带时间戳，不做中文叙述。"""
import time


def log(level, msg):
    print("[%s] %-5s %s" % (time.strftime("%H:%M:%S"), level.upper(), msg), flush=True)
