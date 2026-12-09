#!/usr/bin/env python3
"""PPT 第 1-7 页。"""
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches

from ppt_helpers import (ACCENT, AMBER, BG, GREEN, LINE, MUTED, PANEL, PANEL2,
                         PURPLE, SHOT, TEXT, W, H, bullet_list, codebox, header, image,
                         notes, rect, slide, table, tag, text)
import os


def shot(name):
    return os.path.join(SHOT, name)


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
    tag(s, Inches(0.9), Inches(2.78), Inches(5.7), Inches(0.38),
        "选题 3 · 写量大 / 短时旧读可接受 / 热门玩家形成热点", color=AMBER)
    text(s, Inches(0.9), Inches(3.55), Inches(7.6), Inches(1.5),
         "3 副本 · 异步复制 · 8 分片热 key · WAL(fsync) · 幂等重试\n"
         "9 个真实故障注入场景 · 全部 PASS", size=15, color=MUTED, spacing=1.5)
    text(s, Inches(0.9), Inches(5.35), Inches(9.8), Inches(1.4),
         "GitHub：https://github.com/dapanng/leaderboard-kv\n"
         "汇报人：____________    学号：____________\n"
         "2026-11-23", size=13, color=TEXT, spacing=1.55)
    for i, x in enumerate((8.4, 10.05, 11.7)):
        rect(s, Inches(x), Inches(4.55), Inches(1.35), Inches(1.15), fill=PANEL, line=LINE)
        text(s, Inches(x), Inches(4.72), Inches(1.35), Inches(0.3), "node%d" % (i + 1),
             size=12, color=ACCENT, bold=True, align=PP_ALIGN.CENTER)
        text(s, Inches(x), Inches(5.02), Inches(1.35), Inches(0.45), "WAL\n异步复制",
             size=9, color=MUTED, align=PP_ALIGN.CENTER, spacing=1.1)
    notes(s, "开场 30 秒：各位老师好，我是____，选题 3 游戏排行榜。Leaderboard-KV 是可用性优先、"
             "最终收敛的分布式 KV；代码与 README 在封面 GitHub，报告、7 份结果 JSON 和原始截图都在仓库。"
             "预期提问：为什么选 3？答：写热点、允许短时旧读，能完整练异步复制/幂等/分片与故障注入。")


def s2_scenario(prs):
    s = slide(prs)
    header(s, 2, "01 · 场景与目标", "选题拆解：先定义“可以放弃什么”")
    cards = [
        ("业务负载", "写多读少。一局结束大量分数变更同时到达；\n热门玩家的单个 key 可能占 50% 请求。", ACCENT),
        ("读的一致性", "排行榜短时间看到旧名次可接受；\n读取允许滞后，但求和不能丢、不能重。", GREEN),
        ("故障模型", "副本宕机、双向分区+重复 3 份、延迟 10s 乱序、重启丢内存态、\n迁移中断、热点 key、并发 CAS、时钟回拨、响应丢失。", AMBER),
        ("设计目标", "写路径高可用 + 最终收敛 + 幂等 + 热点打散；\n少量安全 key 用 2/3 quorum 单独处理。", PURPLE),
    ]
    for i, (title, body, color) in enumerate(cards):
        x = Inches(0.6 + (i % 2) * 6.15)
        y = Inches(1.65 + (i // 2) * 2.05)
        rect(s, x, y, Inches(5.85), Inches(1.8), fill=PANEL, line=LINE)
        rect(s, x, y, Inches(0.07), Inches(1.8), fill=color, line=None, shape=MSO_SHAPE.RECTANGLE)
        text(s, x + Inches(0.25), y + Inches(0.16), Inches(5.3), Inches(0.35), title,
             size=15, color=color, bold=True)
        text(s, x + Inches(0.25), y + Inches(0.62), Inches(5.35), Inches(1.0), body,
             size=12, color=TEXT, spacing=1.35)
    rect(s, Inches(0.6), Inches(5.95), Inches(12.15), Inches(0.85),
         fill=RGBColor(0x14, 0x23, 0x3D), line=LINE)
    text(s, Inches(0.85), Inches(6.12), Inches(11.7), Inches(0.55),
         "取舍核心：不为全局强一致买单——排行榜要的是“最终算对 + 热点不压死单机”，不是每次写都跨节点同步。",
         size=13, color=AMBER, bold=True)
    notes(s, "50 秒：排行榜三个特点：写多读少、短时旧读可接受、热门玩家单 key 热点。目标四件事："
             "写路径高可用、故障后收敛、重复/乱序不改变结果、热点写打散；少量安全 key 用 2/3 quorum。"
             "追问边界：场景没给 SLA，我按秒级收敛设计，分区实验 12s 后收敛，响应里不隐瞒滞后。")


def s3_arch(prs):
    s = slide(prs)
    header(s, 3, "02 · 系统设计", "架构总览：三副本、两条一致性路径")
    rect(s, Inches(0.55), Inches(1.72), Inches(1.9), Inches(1.15), fill=PANEL2, line=ACCENT)
    text(s, Inches(0.55), Inches(1.85), Inches(1.9), Inches(0.3), "客户端 / 写请求", size=12,
         color=TEXT, bold=True, align=PP_ALIGN.CENTER)
    text(s, Inches(0.55), Inches(2.18), Inches(1.9), Inches(0.45),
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
    text(s, Inches(3.05), Inches(3.22), Inches(9.3), Inches(0.3),
         "异步复制：写本地 WAL 后立即确认，再向另外两个副本发送 op（可注入 drop / dup / delay / jitter）",
         size=10.5, color=MUTED)
    rect(s, Inches(3.05), Inches(3.62), Inches(9.3), Inches(1.2), fill=PANEL2, line=LINE)
    text(s, Inches(3.25), Inches(3.74), Inches(8.9), Inches(0.95),
         "快路径 /write：acked_nodes = [自己]        安全路径 /safe_write：2/3 quorum，acked_nodes = [自己, 对端]\n"
         "排行榜 8 分片写散到 3 副本；读排行对 8 个分片求和（允许旧读）",
         size=11.5, color=TEXT, spacing=1.4)
    rect(s, Inches(0.55), Inches(5.1), Inches(7.6), Inches(1.35), fill=PANEL, line=PURPLE)
    text(s, Inches(0.75), Inches(5.22), Inches(7.2), Inches(0.3),
         "dashboard.py :9000（实验基础设施）", size=12, color=PURPLE, bold=True)
    text(s, Inches(0.75), Inches(5.6), Inches(7.2), Inches(0.7),
         "拉起/杀死节点进程 · 注入网络/时钟/磁盘故障 · 执行场景 · 真实截图与结果落盘",
         size=10.5, color=TEXT, spacing=1.3)
    tag(s, Inches(8.55), Inches(5.3), Inches(1.9), Inches(0.45), "快路径 1 份确认", color=AMBER)
    tag(s, Inches(10.6), Inches(5.3), Inches(1.9), Inches(0.45), "安全 key 2 份", color=GREEN)
    text(s, Inches(8.55), Inches(5.9), Inches(4.1), Inches(0.4), "写成功语义在响应中显式暴露",
         size=10, color=MUTED, align=PP_ALIGN.CENTER)
    notes(s, "60 秒：3 个对等副本，任何节点可写；本地 WAL fsync 后确认，再异步复制；读总是本地。"
             "重点讲两条路径：快路径 acked_nodes 只有自己；安全路径 2/3 quorum 返回两个节点。"
             "追问单 leader：热点下 leader 仍是瓶颈、分区少数派不可写；多写者+幂等更贴合，代价是读滞后。")


def s4_replication(prs):
    s = slide(prs)
    header(s, 4, "03 · 关键设计 A", "异步复制：用版本、op_id 和 WAL 把“最终一致”做实")
    bullet_list(s, Inches(0.6), Inches(1.55), Inches(5.4), Inches(4.9), [
        "先写 WAL 再应用：本地写与副本收到的复制 op 都落盘，重启可回放。",
        "版本用逻辑时钟：每个写带 (version, writer)，同版本用 writer 破平；set 拒绝旧版本。",
        "幂等去重：每个写带唯一 op_id，命中 applied 表直接返回 duplicate，不再二次生效。",
        "修复靠补发：/admin/resend 对比对端 oplog，只重推缺失 op；分区/时钟实验都用它收敛。",
        "取舍：读不走 quorum，允许短时旧值；强一致只留给 /safe_write 与 CAS。",
    ], size=12.5, gap=11, line_spacing=1.22)
    codebox(s, Inches(6.25), Inches(1.55), Inches(6.55), Inches(2.6),
            'def _newer(a, b):            # node.py:104\n'
            '    if conflict_mode == "physical":\n'
            '        return a["ts"] > b["ts"]\n'
            '    return (a["version"], a["writer"]) > \\\n'
            '           (b["version"], b["writer"])\n\n'
            '# node.py:112 幂等入口\n'
            'if op_id and op_id in self.applied:\n'
            '    return False, {**cached, "duplicate": True}',
            title="真实代码摘录（node.py）", size=10)
    rect(s, Inches(6.25), Inches(4.4), Inches(6.55), Inches(1.95), fill=PANEL, line=LINE)
    text(s, Inches(6.45), Inches(4.55), Inches(6.2), Inches(0.3), "实测证据（对应后面场景）",
         size=12, color=ACCENT, bold=True)
    text(s, Inches(6.45), Inches(4.98), Inches(6.15), Inches(1.25),
         "重复 3 份：node2 忽略 24 份重复，最终三副本 12/12/12\n"
         "回拨时钟：逻辑版本仍收敛；纯物理时钟会拒绝新写\n"
         "响应丢失：同 op_id 重试 2 次，WAL 仍 1 条，计数只 +5 一次",
         size=11, color=TEXT, spacing=1.45)
    notes(s, "60 秒：复制三件事——WAL、版本、op_id。set 拒绝旧版本，incr 可交换；op_id 命中直接 duplicate。"
             "副本 WAL 回放也幂等。预期提问：版本跨节点可比吗？答：本地 Lamport + writer 破平，每 key LWW 收敛，"
             "不追求跨 key 全序。")


def s5_hot_design(prs):
    s = slide(prs)
    header(s, 5, "03 · 关键设计 B", "热点分片：把 50% 的写从单节点摊开")
    bullet_list(s, Inches(0.6), Inches(1.55), Inches(5.25), Inches(2.8), [
        "p7 拆成 lb:p7:0 … lb:p7:7 八个分片键，写按分片轮转、按 shard%3 选节点。",
        "读排行对 8 个分片求和：多 7 次本地读，换写负载均衡。",
        "实测单分片 node1 占 68.8% 写；8 分片后最大节点占比 37.5%。",
        "两种模式 p7 总分都精确等于 600，读聚合不丢不重。",
    ], size=12, gap=9, line_spacing=1.18)
    tag(s, Inches(0.6), Inches(4.35), Inches(2.55), Inches(0.48),
        "负载分布 68.8% → 37.5%", color=GREEN)
    tag(s, Inches(3.3), Inches(4.35), Inches(2.55), Inches(0.48),
        "吞吐 0.95×（如实保留）", color=AMBER)
    rect(s, Inches(0.6), Inches(5.05), Inches(5.25), Inches(1.55), fill=PANEL, line=AMBER)
    text(s, Inches(0.8), Inches(5.18), Inches(4.95), Inches(1.2),
         "单机三进程共用一块磁盘，fsync 串行是瓶颈：分片改变负载分布，但不增加磁盘同步写能力。\n"
         "独立磁盘的真实集群才有机会把分布优势变成吞吐。",
         size=10.5, color=TEXT, spacing=1.35)
    image(s, shot("04_hot_key.png"), Inches(6.15), Inches(1.45), Inches(6.6), Inches(4.45),
          caption="真实截图：results/hot_key.json 结果页（Chrome 截屏，2026-11-23 12:51）")
    notes(s, "60 秒：p7 拆 8 分片，50% 流量摊到 3 进程；读求和。单分片 node1 68.8%，8 分片 37.5/37.5/25，"
             "p7 总分两次都 600。吞吐 318→303（0.95×），原因是共享磁盘 fsync 瓶颈，必须如实说明。"
             "追问 node3 25%：8 对 3 取模是 3/3/2，不是 bug。")


def s6_cas_clock(prs):
    s = slide(prs)
    header(s, 6, "03 · 关键设计 C", "安全 key：CAS 提交点在锁内二次比较；排序不靠墙钟")
    codebox(s, Inches(0.6), Inches(1.5), Inches(6.3), Inches(2.75),
            '# node.py:431  CAS 提交前二次比较（锁内）\n'
            'if not n.ablate_cas_check and cur_ver != expected:\n'
            '    n.cas_conflicts += 1\n'
            '    return {"ok": False, "conflict": True, ...}\n'
            '# 之后才写入 + WAL + 复制\n\n'
            '# 对照：ablate_cas_check=true 时跳过比较\n'
            '# 两个并发请求都会报成功 → 丢失更新',
            title="CAS 提交点（真实代码）", size=10)
    table(s, [["维度", "logical（默认）", "physical（对照）"],
              ["排序依据", "(version, writer)", "墙钟 ts"],
              ["时钟回拨", "不受影响", "新写被判旧、被拒绝"],
              ["同毫秒并发", "writer 破平", "无法区分"],
              ["实测", "C/D 修复后收敛", "C 与 D 分歧"]],
          Inches(0.6), Inches(4.45), Inches(6.3), [1.1, 2.0, 2.0],
          row_h=Inches(0.38), font_size=10)
    bullet_list(s, Inches(7.15), Inches(1.55), Inches(5.6), Inches(4.9), [
        "CAS 正常路径：两客户端都读到 v1、准备写 11 → 1 成功 1 冲突；失败者按最新版本重试 → 12。",
        "删除比较后：两个请求都成功，终值仍是 11（v3），两次 +1 只生效一次，丢失更新。",
        "逻辑版本：每个写在版本上单调，物理时间只做展示；回拨 60s 不影响新旧判断。",
        "纯物理时钟：node1 把时间戳早 60s 的新写 D 判旧拒绝，出现 C/D 分歧；切回逻辑版本重推后收敛。",
        "取舍：CAS 线性一致只承诺在协调者 node1 上；副本读仍可能滞后。",
    ], size=12, gap=9, line_spacing=1.18)
    notes(s, "60 秒：CAS 先读再 sleep 50-150ms 模拟窗口，锁内二次比较才提交；正常 1 成功 1 冲突，重试 12；"
             "删除比较后都成功、终值 11，丢失更新。时钟：逻辑版本收敛；物理 LWW 回拨后拒绝新写。"
             "追问 HLC：版本+writer 已满足每 key LWW，HLC 更复杂。")


def s7_method(prs):
    s = slide(prs)
    header(s, 7, "04 · 实验方法", "九个真实故障场景：预测 → 注入 → 观测 → 解释")
    for i, (t, c) in enumerate([("预测系统行为", ACCENT), ("运行故障注入", AMBER),
                                ("对照预测与实际", GREEN), ("解释保证/仍正确", PURPLE)]):
        x = Inches(0.6 + i * 3.15)
        rect(s, x, Inches(1.55), Inches(2.85), Inches(0.72), fill=PANEL, line=c, radius=0.18)
        text(s, x, Inches(1.55), Inches(2.85), Inches(0.72), "%d. %s" % (i + 1, t),
             size=12, color=c, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        if i < 3:
            text(s, x + Inches(2.86), Inches(1.62), Inches(0.3), Inches(0.5), "→",
                 size=16, color=MUTED)
    table(s, [
        ["场景", "注入", "关键观测（实测）", "结果"],
        ["1 副本宕机", "kill node3 + 宕机期间 10 写", "40/40/down → 40/40/40，校验和一致", "PASS"],
        ["2 双向分区+重复", "双向 drop；恢复后 dup=3", "重复忽略 24；12/12/12", "PASS"],
        ["3 延迟乱序", "delay=10s, jitter=3s（无 drop）", "1.2s 时 12/0/12；乱序 7 条；到齐 12/12/12", "PASS"],
        ["4 重启丢内存态", "kill node2 后原目录重启", "计数清零；checksum/p7 不变；applied 重建", "PASS"],
        ["5 迁移中断", "80 key 迁到 40 时 kill node4", "resumed_from=40；80/80；md5 一致", "PASS"],
        ["6 单 key 50%", "1200 ops，p7 占 600，单分片 vs 8 分片", "写占比 68.8%→37.5%；总分均 600", "PASS"],
        ["7 并发 CAS", "双客户端同 expected；删比较对照", "1 成功 1 冲突；删比较后 11（丢失更新）", "PASS"],
        ["8 时钟回拨", "node2 clock -60s；logical↔physical", "物理模式拒绝新写；修复后一致", "PASS"],
        ["9 响应丢失", "fsync 后断响应；同 op_id 重试 2 次", "WAL 1 条；计数只 +5；duplicate=true", "PASS"],
    ], Inches(0.6), Inches(2.42), Inches(12.15), [1.9, 3.4, 5.0, 0.7],
        row_h=Inches(0.42), font_size=9.5)
    text(s, Inches(0.6), Inches(6.45), Inches(12.1), Inches(0.4),
         "PASS ≠ 没有违反保证：分区场景的强一致是“预期内违反”；PASS 指预测与观测一致、修复路径成立。",
         size=10.5, color=AMBER)
    notes(s, "40 秒：固定四步；9 个场景严格按课程清单顺序，全部 PASS。PASS 不是没违反保证，分区场景强一致就是预期内违反；"
             "PASS 指预测与观测一致、修复成立。追问可复现：run_all.py 重跑，功能结果稳定，吞吐会随负载波动。")
