#!/usr/bin/env python3
"""PPT slides 1-7: cute style with detailed speaker-readable text."""
import os

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches

from ppt_helpers import (ACCENT, AMBER, BG, GREEN, LINE, MUTED, PANEL, PANEL2,
                         PURPLE, SHOT, TEXT, W, H, bullet_list, codebox, header, image,
                         notes, rect, slide, table, tag, text)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERM = os.path.join(ROOT, "screenshots", "terminal")
VSCODE = os.path.join(ROOT, "screenshots", "vscode")


def shot(name):
    return os.path.join(SHOT, name)


def term(name):
    return os.path.join(TERM, name)


def vscode(name):
    return os.path.join(VSCODE, name)


def s1_cover(prs):
    s = slide(prs)
    rect(s, 0, 0, W, H, fill=BG, line=None, shape=MSO_SHAPE.RECTANGLE)
    rect(s, Inches(0.6), Inches(0.55), Inches(0.08), Inches(1.5), fill=ACCENT, line=None,
         shape=MSO_SHAPE.RECTANGLE)
    text(s, Inches(0.85), Inches(0.55), Inches(10.5), Inches(0.4),
         "华南师范大学 · 分布式系统课程 · 实验报告", size=13, color=MUTED)
    text(s, Inches(0.85), Inches(1.15), Inches(11.8), Inches(0.9),
         "Leaderboard-KV", size=54, color=TEXT, bold=True, spacing=1.0)
    text(s, Inches(0.88), Inches(2.12), Inches(11.5), Inches(0.5),
         "面向游戏排行榜负载的分布式 KV Store", size=24, color=ACCENT, bold=True)
    tag(s, Inches(0.9), Inches(2.78), Inches(6.4), Inches(0.38),
        "选题 3 · 写量大 / 短时旧读可接受 / 热门玩家形成热点", color=AMBER)
    text(s, Inches(0.9), Inches(3.45), Inches(8.0), Inches(1.7),
         "3 副本 · 异步复制 · 8 分片热 key · WAL(fsync)\n"
         "幂等重试 · 2/3 quorum 安全路径 · CAS\n"
         "9 个真实故障注入场景 · 全部 PASS",
         size=15, color=MUTED, spacing=1.5)
    text(s, Inches(0.9), Inches(5.35), Inches(9.8), Inches(1.4),
         "GitHub：https://github.com/dapanng/leaderboard-kv\n"
         "汇报人：____________    学号：____________\n"
         "2026-12-09", size=13, color=TEXT, spacing=1.55)
    for i, x in enumerate((8.4, 10.05, 11.7)):
        rect(s, Inches(x), Inches(4.55), Inches(1.35), Inches(1.15), fill=PANEL, line=LINE)
        text(s, Inches(x), Inches(4.72), Inches(1.35), Inches(0.3), "node%d" % (i + 1),
             size=12, color=ACCENT, bold=True, align=PP_ALIGN.CENTER)
        text(s, Inches(x), Inches(5.02), Inches(1.35), Inches(0.45), "WAL\n异步复制",
             size=9, color=MUTED, align=PP_ALIGN.CENTER, spacing=1.1)
    notes(s, "开场 40 秒：各位老师好，我是____，选题 3 游戏排行榜。Leaderboard-KV 是一个可用性优先、"
             "最终收敛的分布式 KV。代码与 README 在封面 GitHub，报告、9 份结果 JSON、真实终端截图都在仓库。"
             "预期提问：为什么选 3？答：写热点、允许短时旧读，能完整练异步复制、幂等、分片与故障注入。")


def s2_scenario(prs):
    s = slide(prs)
    header(s, 2, "01 · 场景与目标", "选题拆解：先定义“可以放弃什么”")
    cards = [
        ("业务负载：写多读少", "一局比赛结束时会同时涌入大量分数变更，排行榜以展示为主，读请求远少于写。"
                          "写路径的吞吐与可用性是第一优先级。头部主播或职业选手的单个 key 可能占 50% 请求，形成热点。", ACCENT),
        ("读的一致性：短时旧值可接受", "名次晚几百毫秒更新，玩家几乎无感。因此不必为每次写付出跨节点同步代价；"
                                "但读取允许滞后，不代表可以算错：排行榜求和必须不丢、不重。", GREEN),
        ("故障模型：9 个课程 topic", "副本 crash-stop、双向分区 + 消息重复三次、延迟 10s 乱序、"
                                "节点重启丢内存态、迁移中断、单 key 50%、并发 CAS、时钟回拨、响应丢失。", AMBER),
        ("设计目标：两档一致性", "写路径高可用、故障后最终收敛、重复与乱序不改变结果、热点写被打散。"
                            "少量安全 key 走 2/3 quorum 与 CAS，避免为排行榜全局强一致付出不必要的代价。", PURPLE),
    ]
    for i, (title, body, color) in enumerate(cards):
        x = Inches(0.6 + (i % 2) * 6.15)
        y = Inches(1.55 + (i // 2) * 2.35)
        rect(s, x, y, Inches(5.85), Inches(2.1), fill=PANEL, line=LINE)
        rect(s, x, y, Inches(0.07), Inches(2.1), fill=color, line=None, shape=MSO_SHAPE.RECTANGLE)
        text(s, x + Inches(0.25), y + Inches(0.14), Inches(5.3), Inches(0.35), title,
             size=14.5, color=color, bold=True)
        text(s, x + Inches(0.25), y + Inches(0.58), Inches(5.35), Inches(1.4), body,
             size=11, color=TEXT, spacing=1.32)
    rect(s, Inches(0.6), Inches(6.35), Inches(12.15), Inches(0.55),
         fill=RGBColor(0xFF, 0xE4, 0xE9), line=LINE)
    text(s, Inches(0.85), Inches(6.46), Inches(11.7), Inches(0.35),
         "取舍核心：不为全局强一致买单——排行榜要的是“最终算对 + 热点不压死单机”，不是每次写都跨节点同步。",
         size=12, color=AMBER, bold=True)
    notes(s, "50 秒：按四块讲。第一，写多读少且热点集中；第二，短时旧读可接受，但求和不能错；"
             "第三，课程给了 9 个 topic，我全部做了真实注入；第四，目标不是全局强一致，而是高可用加最终收敛。"
             "追问边界：场景没给硬 SLA，我按秒级收敛设计，分区实验 13 秒后收敛。")


def s3_arch(prs):
    s = slide(prs)
    header(s, 3, "02 · 系统设计", "架构总览：三副本、两条一致性路径")
    rect(s, Inches(0.55), Inches(1.55), Inches(1.9), Inches(1.15), fill=PANEL2, line=ACCENT)
    text(s, Inches(0.55), Inches(1.68), Inches(1.9), Inches(0.3), "客户端 / 写请求", size=12,
         color=TEXT, bold=True, align=PP_ALIGN.CENTER)
    text(s, Inches(0.55), Inches(2.0), Inches(1.9), Inches(0.45),
         "/write · /safe_write\n/sum · /cas", size=9, color=MUTED, align=PP_ALIGN.CENTER)
    for i, x in enumerate((3.05, 6.35, 9.65)):
        rect(s, Inches(x), Inches(1.55), Inches(2.7), Inches(1.55), fill=PANEL, line=LINE)
        text(s, Inches(x), Inches(1.68), Inches(2.7), Inches(0.3),
             "node%d  127.0.0.1:%d" % (i + 1, 7001 + i),
             size=11.5, color=ACCENT, bold=True, align=PP_ALIGN.CENTER)
        text(s, Inches(x + 0.15), Inches(2.1), Inches(2.4), Inches(0.85),
             "全量分片数据\n本地 WAL + fsync\nLamport 版本 / op_id 去重",
             size=9.5, color=TEXT, align=PP_ALIGN.CENTER, spacing=1.3)
    for x in (2.55, 5.85, 9.15):
        arrow = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(2.08),
                                   Inches(0.4), Inches(0.22))
        arrow.fill.solid(); arrow.fill.fore_color.rgb = ACCENT; arrow.line.fill.background()
    text(s, Inches(3.05), Inches(3.2), Inches(9.3), Inches(0.3),
         "异步复制：写本地 WAL 后立即确认，再向另外两个副本发送 op（可注入 drop / dup / delay / jitter）",
         size=10.5, color=MUTED)
    bullet_list(s, Inches(0.6), Inches(3.62), Inches(6.0), Inches(3.1), [
        "三个副本是对等关系：任何节点都能接收写，没有单一 leader；写请求先在本地 WAL fsync，再异步复制到另外两个节点。",
        "读请求永远只读本地副本，所以复制在途或分区时可能读到旧值；这是场景允许的降级，而不是正确性错误。",
        "快路径 /write 只返回一个节点的确认；安全路径 /safe_write 同步等第二个副本，返回 2/3 quorum。",
        "排行榜分数走快路径；活动配额这类关键 key 走安全路径与 CAS，形成两档一致性。",
        "仪表盘 dashboard.py 在 9000 端口，只负责编排进程、注入故障、执行场景和落盘结果，不参与业务数据路径。",
    ], size=10.8, gap=7, line_spacing=1.18)
    rect(s, Inches(6.85), Inches(3.62), Inches(5.9), Inches(3.1), fill=PANEL, line=LINE)
    text(s, Inches(7.05), Inches(3.76), Inches(5.5), Inches(0.3),
         "真实代码位置（VS Code 截图）", size=12, color=ACCENT, bold=True)
    image(s, vscode("scen_faults_code.png"), Inches(6.95), Inches(4.08), Inches(5.7), Inches(2.4),
          caption="截图来自本机 VS Code：scen_faults.py 真实源码")
    notes(s, "60 秒：先讲三副本对等、任何节点可写；再讲本地 WAL fsync 后异步复制；"
             "然后强调读本地所以可能旧。两条路径是重点：快路径 acked_nodes 只有自己；"
             "安全路径 2/3 quorum 返回两个节点。追问单 leader：热点下 leader 仍是瓶颈、分区少数派不可写。")


def s4_replication(prs):
    s = slide(prs)
    header(s, 4, "03 · 关键设计 A", "异步复制：用版本、op_id 和 WAL 把“最终一致”做实")
    bullet_list(s, Inches(0.6), Inches(1.55), Inches(6.0), Inches(4.9), [
        "先写 WAL 再应用：本地写与副本收到的复制 op 都写各自 WAL。进程重启时回放 WAL，恢复 key、值、版本和 applied 去重表。",
        "版本用逻辑时钟：每个写带 (version, writer)，version 是节点本地 Lamport 风格自增；同版本用 writer id 打破平局，set 拒绝旧版本。",
        "幂等去重：每个写带唯一 op_id，应用前查 applied 表。命中就直接返回 duplicate=true，不再加一次；这对响应丢失和重复消息都关键。",
        "计数器可交换：incr 本身满足交换律，所以乱序到达也能得到正确总和；set 则靠版本比较拒绝旧值。",
        "修复靠补发：/admin/resend 对比对端 oplog，只重推缺失 op；分区恢复和时钟修复都走这条路径。",
        "取舍：读不走 quorum，允许短时旧值；强一致只留给 /safe_write 与 CAS。",
    ], size=10.8, gap=8, line_spacing=1.16)
    codebox(s, Inches(6.85), Inches(1.55), Inches(5.9), Inches(2.6),
            'def _newer(a, b):            # node.py:104\n'
            '    if conflict_mode == "physical":\n'
            '        return a["ts"] > b["ts"]\n'
            '    return (a["version"], a["writer"]) > \\\n'
            '           (b["version"], b["writer"])\n\n'
            '# node.py:112 幂等入口\n'
            'if op_id and op_id in self.applied:\n'
            '    return False, {**cached, "duplicate": True}',
            title="真实代码摘录（node.py）", size=10)
    rect(s, Inches(6.85), Inches(4.35), Inches(5.9), Inches(2.2), fill=PANEL, line=LINE)
    text(s, Inches(7.05), Inches(4.48), Inches(5.5), Inches(0.3), "实测证据（对应后面场景）",
         size=12, color=ACCENT, bold=True)
    text(s, Inches(7.05), Inches(4.9), Inches(5.5), Inches(1.5),
         "重复 3 份：node2 忽略 24 份重复，最终三副本 12/12/12。\n"
         "延迟乱序：7/12 首应用乱序，13s 后收敛到 12/12/12。\n"
         "重启丢内存：计数归零，但 checksum 与 applied 表由 WAL 恢复。\n"
         "响应丢失：同 op_id 重试 2 次，WAL 仍 1 条，计数只 +5 一次。",
         size=10.5, color=TEXT, spacing=1.4)
    notes(s, "60 秒：复制三件事——WAL、版本、op_id。set 拒绝旧版本，incr 可交换；op_id 命中直接 duplicate。"
             "副本 WAL 回放也幂等。预期提问：版本跨节点可比吗？答：本地 Lamport + writer 破平，每 key LWW 收敛，不追求跨 key 全序。")


def s5_hot_design(prs):
    s = slide(prs)
    header(s, 5, "03 · 关键设计 B", "热点分片：把 50% 的写从单节点摊开")
    bullet_list(s, Inches(0.6), Inches(1.55), Inches(6.0), Inches(2.8), [
        "热点玩家 p7 不放在一个 key 上，而是拆成 lb:p7:0 到 lb:p7:7 八个分片键。",
        "写请求按分片轮转，分片再按 shard%3 选节点；50% 的集中流量被摊到三个进程。",
        "读排行时对 8 个分片求和，多 7 次本地读，换写负载均衡。",
        "实测单分片 node1 占 68.8% 写；8 分片后最大节点占比 37.5%，分布为 3/3/2。",
        "两种模式 p7 总分都精确等于 600，说明读聚合没有丢也没有重。",
    ], size=10.8, gap=7, line_spacing=1.18)
    tag(s, Inches(0.6), Inches(4.35), Inches(2.55), Inches(0.48),
        "负载分布 68.8% → 37.5%", color=GREEN)
    tag(s, Inches(3.3), Inches(4.35), Inches(2.55), Inches(0.48),
        "吞吐 1.01×（如实保留）", color=AMBER)
    rect(s, Inches(0.6), Inches(5.05), Inches(5.25), Inches(1.55), fill=PANEL, line=AMBER)
    text(s, Inches(0.8), Inches(5.18), Inches(4.95), Inches(1.25),
         "本次吞吐 256.1 → 257.6 ops/s（1.01×），历史一轮 0.95×。"
         "三个进程共用同一块磁盘，fsync 串行是瓶颈；分片改变的是负载分布，不是单机 I/O 上限。",
         size=10.3, color=TEXT, spacing=1.35)
    image(s, term("hot_key.png"), Inches(6.15), Inches(1.45), Inches(6.6), Inches(5.0),
          caption="真实截图：终端运行 tools/show_result.py hot_key")
    notes(s, "60 秒：p7 拆 8 分片，50% 流量摊到 3 进程；读求和。单分片 node1 68.8%，8 分片 37.5/37.5/25，"
             "p7 总分两次都 600。本次吞吐 256→258（1.01×），之前一轮 0.95×。必须如实说明共享磁盘瓶颈。"
             "追问 node3 25%：8 对 3 取模是 3/3/2。")


def s6_cas_clock(prs):
    s = slide(prs)
    header(s, 6, "03 · 关键设计 C", "安全 key：CAS 提交点在锁内二次比较；排序不靠墙钟")
    codebox(s, Inches(0.6), Inches(1.5), Inches(6.0), Inches(2.5),
            '# node.py:431  CAS 提交前二次比较（锁内）\n'
            'if not n.ablate_cas_check and cur_ver != expected:\n'
            '    n.cas_conflicts += 1\n'
            '    return {"ok": False, "conflict": True, ...}\n\n'
            '# 对照：ablate_cas_check=true 时跳过比较\n'
            '# 两个并发请求都会报成功 → 丢失更新',
            title="CAS 提交点（真实代码）", size=10)
    table(s, [["维度", "logical（默认）", "physical（对照）"],
              ["排序依据", "(version, writer)", "墙钟 ts"],
              ["时钟回拨", "不受影响", "新写被判旧、被拒绝"],
              ["同毫秒并发", "writer 破平", "无法区分"],
              ["实测", "C/D 修复后收敛", "C 与 D 分歧"]],
          Inches(0.6), Inches(4.2), Inches(6.0), [1.1, 2.0, 2.0],
          row_h=Inches(0.38), font_size=10)
    bullet_list(s, Inches(6.85), Inches(1.55), Inches(5.9), Inches(4.9), [
        "CAS 正常路径：两个客户端都读到 v1、值 10，各自准备写 11；服务端在 50-150ms 的读改写窗口后，锁内二次比较版本才提交。",
        "结果 1 成功 1 冲突；失败者按最新版本重试，最终值 12（v3）。这是单主键上的线性一致提交点。",
        "对照组删除版本比较后，两个请求都返回成功，但终值仍是 11——两次 +1 只生效一次，即丢失更新。",
        "逻辑版本不依赖墙钟：每个写在版本上单调，物理时间只做展示。node2 时钟拨慢 60s 后写 B，逻辑模式仍收敛。",
        "纯物理时钟 LWW：node1 把时间戳早 60s 的新写 D 判旧拒绝，出现 C/D 分歧；切回逻辑版本重推后收敛。",
        "取舍：CAS 线性一致只承诺在协调者 node1 上；副本读仍可能滞后。",
    ], size=10.5, gap=7, line_spacing=1.15)
    notes(s, "60 秒：CAS 先读再 sleep 50-150ms 模拟窗口，锁内二次比较才提交；正常 1 成功 1 冲突，重试 12；"
             "删除比较后都成功、终值 11，丢失更新。时钟：逻辑版本收敛；物理 LWW 回拨后拒绝新写。"
             "追问 HLC：版本+writer 已满足每 key LWW，HLC 更复杂。")


def s7_method(prs):
    s = slide(prs)
    header(s, 7, "04 · 实验方法", "九个真实故障场景：预测 → 注入 → 观测 → 解释")
    for i, (t, c) in enumerate([("预测系统行为", ACCENT), ("运行故障注入", AMBER),
                                ("对照预测与实际", GREEN), ("解释保证/仍正确", PURPLE)]):
        x = Inches(0.6 + i * 3.15)
        rect(s, x, Inches(1.5), Inches(2.85), Inches(0.65), fill=PANEL, line=c, radius=0.18)
        text(s, x, Inches(1.5), Inches(2.85), Inches(0.65), "%d. %s" % (i + 1, t),
             size=11.5, color=c, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        if i < 3:
            text(s, x + Inches(2.86), Inches(1.57), Inches(0.3), Inches(0.5), "→",
                 size=16, color=MUTED)
    table(s, [
        ["场景", "注入", "关键观测（实测）", "结果"],
        ["1 副本宕机", "kill node3 + 宕机期间 10 写", "40/40/down → 40/40/40，校验和一致", "PASS"],
        ["2 分区+重复", "双向 drop；恢复后 dup=3", "重复忽略 24；12/12/12", "PASS"],
        ["3 延迟乱序", "delay=10s, jitter=3s（无 drop）", "1.2s 12/0/12；乱序 7 条；到齐 12/12/12", "PASS"],
        ["4 重启丢内存", "kill node2 后原目录重启", "计数清零；checksum/p7 不变；applied 重建", "PASS"],
        ["5 迁移中断", "80 key 迁到 40 时 kill node4", "resumed_from=40；80/80；md5 一致", "PASS"],
        ["6 单 key 50%", "1200 ops，p7 占 600，单分片 vs 8 分片", "写占比 68.8%→37.5%；总分均 600", "PASS"],
        ["7 并发 CAS", "双客户端同 expected；删比较对照", "1 成功 1 冲突；删比较后 11（丢失更新）", "PASS"],
        ["8 时钟回拨", "node2 clock -60s；logical↔physical", "物理模式拒绝新写；修复后一致", "PASS"],
        ["9 响应丢失", "fsync 后断响应；同 op_id 重试 2 次", "WAL 1 条；计数只 +5；duplicate=true", "PASS"],
    ], Inches(0.6), Inches(2.35), Inches(12.15), [1.9, 3.4, 5.0, 0.7],
        row_h=Inches(0.42), font_size=9.5)
    text(s, Inches(0.6), Inches(6.55), Inches(12.1), Inches(0.35),
         "PASS ≠ 没有违反保证：分区场景的强一致是“预期内违反”；PASS 指预测与观测一致、允许的降级被正确解释、修复路径成立。",
         size=10.5, color=AMBER)
    notes(s, "40 秒：固定四步；9 个场景严格按课程清单顺序，全部 PASS。PASS 不是没违反保证，分区场景强一致就是预期内违反；"
             "PASS 指预测与观测一致、修复成立。追问可复现：run_all.py 重跑，功能结果稳定，吞吐会随负载波动。")
