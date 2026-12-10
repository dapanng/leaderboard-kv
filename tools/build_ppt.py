#!/usr/bin/env python3
"""Build the 18-slide PPT: python tools/build_ppt.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import slides_a
import slides_b
from ppt_helpers import new_prs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "slides", "Leaderboard-KV-报告.pptx")


def main():
    prs = new_prs()
    slides_a.s1_cover(prs)
    slides_a.s2_scenario(prs)
    slides_a.s3_arch(prs)
    slides_a.s4_replication(prs)
    slides_a.s5_hot_design(prs)
    slides_a.s6_cas_clock(prs)
    slides_a.s7_method(prs)
    slides_b.s8_crash(prs)
    slides_b.s9_partition_dup(prs)
    slides_b.s10_delayed_reorder(prs)
    slides_b.s11_restart_memory(prs)
    slides_b.s12_migration(prs)
    slides_b.s13_hot(prs)
    slides_b.s14_cas(prs)
    slides_b.s15_clock(prs)
    slides_b.s16_lost_ack(prs)
    slides_b.s17_qa(prs)
    slides_b.s18_summary(prs)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    prs.save(OUT)
    print("saved:", OUT, "slides:", len(prs.slides))


if __name__ == "__main__":
    main()
