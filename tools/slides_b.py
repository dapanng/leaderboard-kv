#!/usr/bin/env python3
"""PPT 第 8-17 页：9 个实验严格按课程图片顺序排列。"""
import os

from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches

from ppt_helpers import (ACCENT, AMBER, GREEN, LINE, MUTED, PANEL, PANEL2, PURPLE, RED,
                         SHOT, TEXT, bullet_list, codebox, header, image, notes,
                         rect, slide, table, tag, text)


def shot(name):
    return os.path.join(SHOT, name)


def s8_crash(prs):
    s = slide(prs)
    header(s, 8, "05 · 实验一", "副本突然宕机：写不中断，重启回放 + 补拉后三副本一致")
    bullet_list(s, Inches(0.6), Inches(1.55), Inches(5.3), Inches(4.4), [
        "预测：写继续；宕机副本不可读；重启后 WAL 回放并补拉。",
        "注入：健康期写 30 次后 kill node3，再向存活副本写 10 次。",
        "观测：宕机期间 node1/node2 的 p7 总分都是 40，node3=down。",
        "重启后 40/40/40，三副本 md5 校验和一致；node3 WAL 30 条。",
        "结论：快路径可用性 + 已确认写持久性成立；降级的是宕机副本的读，恢复自动完成。",
    ], size=12, gap=9, line_spacing=1.2)
    tag(s, Inches(0.6), Inches(5.75), Inches(2.2), Inches(0.45), "宕机副本读降级", color=AMBER)
    tag(s, Inches(3.0), Inches(5.75), Inches(2.6), Inches(0.45), "确认写仍在 2 副本", color=GREEN)
    image(s, shot("02_replica_crash.png"), Inches(6.05), Inches(1.42), Inches(6.7), Inches(5.55),
          caption="真实截图：results/replica_crash.json 结果页")
    notes(s, "60 秒：30 次健康写后 kill node3，再写 10 次；宕机中 40/40/down，重启后 40/40/40，校验和一致；"
             "node3 WAL 30 条，回放后补拉 10 条宕机窗口。追问两副本同时宕机：快路径仍确认，只剩一份，"
             "持久性降级，应切安全路径；当前未自动降级，是局限。")


def s9_partition_dup(prs):
    s = slide(prs)
    header(s, 9, "05 · 实验二", "双向分区 + 消息重复 3 份：幂等去重与最终收敛")
    image(s, shot("03_partition_dup.png"), Inches(0.55), Inches(1.42),
          Inches(7.15), Inches(4.55),
          caption="真实截图：results/partition_dup.json（分区视图与去重计数）")
    bullet_list(s, Inches(7.95), Inches(1.5), Inches(4.85), Inches(3.3), [
        "分区期间 node1=12，node2/node3=0；客户端从 node2 读到旧值 0。",
        "恢复链路后 node1→node2 每条复制 dup=3（无延迟），node3 正常链路对照。",
        "node2 忽略 24 份重复，说明 op_id 去重生效。",
        "补发到齐后三副本 12/12/12；分区强一致违反是预期内，幂等与最终一致性成立。",
    ], size=11.5, gap=8, line_spacing=1.18)
    codebox(s, Inches(7.95), Inches(4.95), Inches(4.85), Inches(1.55),
            "12 个 op × 每条 3 份 = 36 次到达\n"
            "首份应用 12 次，其余 24 份被忽略\n"
            "分区中 0 → 恢复后 12\n"
            "旧读允许；重复不改变求和",
            title="实测要点（结果页原文）", size=9)
    notes(s, "60 秒：这一页只讲双向分区与重复三份，不再混入延迟乱序。双向断链，12 次写全在 node1；"
             "node2 读 0、node1 读 12，短时旧读允许。恢复后 dup=3：node2 忽略 24 份重复，最终 12/12/12。"
             "追问为什么允许分区写：可用性优先；若不能接受旧读，应像安全路径拒绝少数派写。")


def s10_delayed_reorder(prs):
    s = slide(prs)
    header(s, 10, "05 · 实验三", "消息延迟 10 秒后乱序到达：顺序无关，最终收敛")
    image(s, shot("09_delayed_reorder.png"), Inches(0.55), Inches(1.42),
          Inches(7.15), Inches(4.55),
          caption="真实截图：results/delayed_reorder.json（到达版本序列与总分）")
    bullet_list(s, Inches(7.95), Inches(1.5), Inches(4.85), Inches(3.3), [
        "无分区、无重复：只给 node1→node2 注入 delay=10s、jitter=3s。",
        "1.2s 时 node1=12、node2=0、node3=12：node2 读到旧值，node3 对照链路已到。",
        "13s 后 node2=12；12 条首应用中 7 条乱序到达（版本序列可见）。",
        "incr 可交换、set 用 (version,writer) 拒旧值：乱序不影响最终结果。",
    ], size=11.5, gap=8, line_spacing=1.18)
    codebox(s, Inches(7.95), Inches(4.95), Inches(4.85), Inches(1.55),
            "注入：delay_ms=10000, jitter_ms=3000\n"
            "1.2s：12 / 0 / 12（node2 旧读）\n"
            "13s ：12 / 12 / 12（收敛）\n"
            "首应用乱序 7 条",
            title="实测要点（results/delayed_reorder.json）", size=9)
    notes(s, "60 秒：这是课程单列的 topic，和实验二分开。只加 10s 延迟与 3s 抖动，不分区不重复；"
             "1.2s 时 node2 还是 0，node3 已 12；13s 后 node2 收敛，7 条首应用乱序。"
             "追问 set 会不会被乱序覆盖：不会，set 比较 (version,writer)，旧版本被拒；incr 本身可交换。")


def s11_restart_memory(prs):
    s = slide(prs)
    header(s, 11, "05 · 实验四", "节点重启后丢失内存状态：WAL 重建持久态，内存计数清零")
    image(s, shot("10_restart_memory_loss.png"), Inches(0.55), Inches(1.42),
          Inches(7.15), Inches(4.55),
          caption="真实截图：results/restart_memory_loss.json（重启前后字段对比）")
    bullet_list(s, Inches(7.95), Inches(1.5), Inches(4.85), Inches(3.5), [
        "注入：node2 写入 5 次、node1 写入 12 次并制造重复后，SIGKILL node2。",
        "内存态：writes_received 5→0、recv_arrivals 12→0、wal_ops 17→0。",
        "持久态：keys 8→8、p7 总分 17→17、lamport 17→17、checksum 不变。",
        "applied 去重表由 WAL 回放重建：同 op_id 重试返回 duplicate，不再 +1。",
    ], size=11.2, gap=8, line_spacing=1.16)
    rect(s, Inches(7.95), Inches(5.15), Inches(4.85), Inches(1.35), fill=PANEL, line=AMBER)
    text(s, Inches(8.12), Inches(5.27), Inches(4.5), Inches(1.12),
         "结论：内存里的计数/故障配置/到达日志会丢，这是预期的；"
         "已落 WAL 的 key/值/版本与去重表不会丢。",
         size=10.5, color=TEXT, spacing=1.35)
    notes(s, "60 秒：这是补上的课程 topic。kill node2 后进程内计数、故障配置、到达日志全部清零；"
             "但 WAL 回放 restore key/value/version 与 applied 表，checksum 与 p7 总分不变，"
             "同 op_id 重试仍 duplicate。追问 WAL 回放会不会重复：同一 op_id 命中 applied 直接跳过。")


def s12_migration(prs):
    s = slide(prs)
    header(s, 12, "05 · 实验五", "新节点迁移一半时宕机：按批提交 + 断点续传")
    bullet_list(s, Inches(0.6), Inches(1.55), Inches(5.3), Inches(4.2), [
        "node4 每批 10 个 key 从 node1 拉快照，写 WAL 并把 offset fsync 到 migration.json。",
        "80 个 key 迁到 offset=40 时 kill；断点文件就是 {offset:40}。",
        "重启 resumed_from=40，续传到 80/80；node1 与 node4 md5 一致，verified=true。",
        "关键在“按批提交 + 断点持久化”：重试不重头、不跳批，mig-op_id 幂等。",
        "局限：演练假设源数据静态；源端持续写需要快照版本 + 增量追赶（未覆盖）。",
    ], size=11.5, gap=8, line_spacing=1.18)
    tag(s, Inches(0.6), Inches(5.65), Inches(2.3), Inches(0.45), "40/80 处 kill", color=AMBER)
    tag(s, Inches(3.1), Inches(5.65), Inches(2.55), Inches(0.45), "断点续传 80/80", color=GREEN)
    image(s, shot("08_migration_crash.png"), Inches(6.15), Inches(1.42), Inches(6.6), Inches(5.1),
          caption="真实截图：results/migration_crash.json（含磁盘断点与校验和）")
    notes(s, "60 秒：node4 每批 10 key，fsync offset；迁到 40/80 时 kill，断点 40；重启续传 80/80，"
             "校验和一致。追问源端持续写：未覆盖，需要快照版本+增量追赶。"
             "追问重复应用：offset 续传 + mig-op_id + 版本 LWW。")


def s13_hot(prs):
    s = slide(prs)
    header(s, 13, "05 · 实验六", "单 key 占 50% 请求：分片摊平负载，吞吐受单机磁盘限制")
    image(s, shot("04_hot_key.png"), Inches(0.55), Inches(1.42), Inches(7.05), Inches(4.6),
          caption="真实截图：results/hot_key.json（负载占比与总分均可核对）")
    bullet_list(s, Inches(7.85), Inches(1.5), Inches(4.95), Inches(3.2), [
        "1200 次写：600 次 p7，600 次打散 p1-p12 且排除 p7（热点精确 50%）。",
        "单分片：node1 承担 68.8%；8 分片：最大 37.5%，分布为 3/3/2。",
        "两种模式 p7 总分都精确 600，三副本校验和一致。",
        "吞吐 256.1 → 257.6 ops/s（1.01×）：本次共享磁盘下基本持平。",
    ], size=11.5, gap=9, line_spacing=1.2)
    rect(s, Inches(7.85), Inches(4.5), Inches(4.95), Inches(1.95), fill=PANEL, line=AMBER)
    text(s, Inches(8.05), Inches(4.63), Inches(4.6), Inches(1.7),
         "为什么仍判 PASS：\n"
         "预测的是“负载分布改善 + 计数正确”，不是“单机吞吐必升”。\n"
         "历史一次实测 0.95×，本次 1.01×，都如实写进报告局限，不包装结论。",
         size=10.2, color=TEXT, spacing=1.35)
    notes(s, "60 秒：1200 ops、50% p7、其他玩家排除 p7；单分片 68.8%，8 分片 37.5/37.5/25；p7 总分都 600；"
             "本次吞吐 256.1→257.6（1.01×）。之前一轮 0.95×，说明单机共享磁盘下吞吐随 I/O 波动，"
             "分片解决的是热点分布，不是单机 I/O 上限。追问 node3 25%：8 对 3 取模是 3/3/2，不是 bug。")


def s14_cas(prs):
    s = slide(prs)
    header(s, 14, "05 · 实验七", "两个客户端同时 CAS：提交点决定“一胜一负”还是“双双丢失”")
    table(s, [["阶段", "结果", "最终值 / 版本"],
              ["正常：锁内二次比较", "1 成功 + 1 冲突", "重试后 12 / v3"],
              ["对照：删除版本比较", "2 个都报成功", "11 / v3（丢失更新）"]],
          Inches(0.6), Inches(1.55), Inches(5.3), [2.2, 1.8, 1.5],
          row_h=Inches(0.46), font_size=11)
    bullet_list(s, Inches(0.6), Inches(3.12), Inches(5.3), Inches(3.4), [
        "两客户端都读到 v1、值 10，各自准备写 11；handler 内 50-150ms 模拟读改写窗口。",
        "正常路径只允许一个提交；失败者按最新版本（v2）重试，终值 12。",
        "删除比较后两个写都覆盖，终值仍 11，两次 +1 只生效一次——丢失更新。",
        "对应代码 node.py:431；这也是课程问题“删掉版本比较会怎样”的直接实验答案。",
    ], size=11, gap=8, line_spacing=1.18)
    image(s, shot("05_cas_race.png"), Inches(6.15), Inches(1.42), Inches(6.6), Inches(4.9),
          caption="真实截图：results/cas_race.json（含两组请求的真实响应）")
    notes(s, "60 秒：两客户端读 v1 都写 11；正常 1 成功 1 冲突、重试 12；删除比较后两个都成功、"
             "终值 11，丢失更新。追问 happens-before：两请求窗口内并发、无 HB；失败者重试读到 v2，"
             "发生在获胜提交之后，是 happens-after。")


def s15_clock_ack(prs):
    s = slide(prs)
    header(s, 15, "05 · 实验八 / 九", "时钟倒退与响应丢失：排序靠逻辑版本，重试靠幂等键")
    image(s, shot("06_clock_rollback.png"), Inches(0.55), Inches(1.4), Inches(6.05), Inches(3.55),
          caption="真实截图：results/clock_rollback.json")
    image(s, shot("07_lost_ack.png"), Inches(6.75), Inches(1.4), Inches(6.05), Inches(3.55),
          caption="真实截图：results/lost_ack.json")
    rect(s, Inches(0.55), Inches(5.35), Inches(6.05), Inches(1.45), fill=PANEL, line=AMBER)
    text(s, Inches(0.75), Inches(5.47), Inches(5.7), Inches(1.25),
         "时钟：node2 -60s。逻辑模式收敛；纯物理 LWW 把新写 D 判旧拒绝，出现 C/D 分歧；"
         "切回逻辑 + 重推后收敛。对应 node.py:104。",
         size=10.5, color=TEXT, spacing=1.35)
    rect(s, Inches(6.75), Inches(5.35), Inches(6.05), Inches(1.45), fill=PANEL, line=GREEN)
    text(s, Inches(6.95), Inches(5.47), Inches(5.7), Inches(1.25),
         "响应丢失：WAL 已 fsync 1 条但客户端报错；同 op_id 重试 2 次均 duplicate，"
         "计数只 +5 一次，三副本均 5。幂等缓存见 node.py:112。",
         size=10.5, color=TEXT, spacing=1.35)
    notes(s, "75 秒：左边时钟：-60s 后逻辑模式收敛；物理 LWW 拒绝新写 D，C/D 分歧；切回逻辑版本、node2 重推修复。"
             "右边响应丢失：WAL 1 条但客户端报错；同 op_id 重试两次 duplicate，计数只 +5。"
             "追问 D 更旧为何赢：D 在观察到 C 之后写，逻辑版本 4>3，因果更新；墙钟回拨不改变因果。")


def s16_qa(prs):
    s = slide(prs)
    header(s, 16, "06 · 典型问题", "课程六问：每条都能落到代码行与实测证据")
    table(s, [
        ["问题", "回答要点", "证据 / 代码"],
        ["删掉版本比较？", "两个并发 CAS 都成功，终值 11 而非 12，丢失更新", "cas_race · node.py:431"],
        ["写成功=几个节点？", "快路径 1 个（本地 fsync）；安全路径 2 个（2/3 quorum），响应含 acked_nodes", "/write · /safe_write"],
        ["哪里会读到旧值？", "副本本地读；分区时 node2 读 0 而 node1 读 12，属允许的短时旧读", "partition_dup"],
        ["quorum 2 改 1？", "确认写只存一份：leader 崩可能丢；跨副本读己之写失败", "/safe_write 语义"],
        ["为什么不用物理时钟？", "回拨 60s 让新写被判旧拒绝；同毫秒并发也无法排序", "clock_rollback · node.py:104"],
        ["失败请求的 HB？", "两 CAS 窗口内重叠=并发、无 HB；失败者重试读到 v2，happens-after", "cas_race · 响应版本"],
    ], Inches(0.6), Inches(1.5), Inches(12.15), [2.4, 7.2, 2.6],
        row_h=Inches(0.64), font_size=9.5, header_size=10)
    text(s, Inches(0.6), Inches(6.15), Inches(12.1), Inches(0.35),
         "完整回答与追问见 docs/典型问题回答.md；六问均可用 results/*.json 与截图复核。",
         size=10, color=MUTED)
    notes(s, "75 秒：六问按“结论→证据→代码”回答：删比较丢更新；写成功 1/2 节点取决于路径；"
             "旧值来自副本本地读；W=1 失去持久交叠与 RYW；物理时钟回拨/同毫秒不可靠；"
             "失败 CAS 与获胜并发无 HB，重试 happens-after。可现场打开结果 JSON。")


def s17_summary(prs):
    s = slide(prs)
    header(s, 17, "07 · 总结", "三句话总结，以及一个不好看但真实的局限")
    cards = [
        ("可用性优先", "快路径本地 WAL 落盘即确认，异步复制；\n安全 key 走 2/3 quorum + CAS。", ACCENT),
        ("故障可收敛", "9 个真实注入场景：宕机、分区、重复、\n乱序、重启丢内存、迁移中断、热点、CAS、\n回拨、丢响应均 PASS。", GREEN),
        ("幂等是底线", "op_id 去重 + 逻辑版本，让重试与\n重复/乱序不改变最终结果。", PURPLE),
    ]
    for i, (t, body, c) in enumerate(cards):
        x = Inches(0.6 + i * 4.1)
        rect(s, x, Inches(1.55), Inches(3.85), Inches(2.15), fill=PANEL, line=c)
        text(s, x + Inches(0.22), Inches(1.72), Inches(3.4), Inches(0.35), t, size=15,
             color=c, bold=True)
        text(s, x + Inches(0.22), Inches(2.22), Inches(3.45), Inches(1.35), body, size=10.5,
             color=TEXT, spacing=1.3)
    rect(s, Inches(0.6), Inches(4.0), Inches(7.6), Inches(2.15), fill=PANEL, line=AMBER)
    text(s, Inches(0.85), Inches(4.15), Inches(7.1), Inches(0.35), "局限与下一步", size=14,
         color=AMBER, bold=True)
    text(s, Inches(0.85), Inches(4.6), Inches(7.1), Inches(1.45),
         "单机共享磁盘：分片改善负载分布，但吞吐在 0.95×~1.01× 间波动，需多机验证；\n"
         "迁移只覆盖静态源数据，源端持续写需增量追赶；\n"
         "快慢路径尚未做自动降级，op_id 表还没有 GC。", size=10.5, color=TEXT, spacing=1.4)
    text(s, Inches(8.6), Inches(4.0), Inches(4.15), Inches(0.5), "谢谢，欢迎提问", size=24,
         color=ACCENT, bold=True)
    text(s, Inches(8.6), Inches(4.75), Inches(4.15), Inches(1.6),
         "代码 / README / 9 份结果 JSON /\n原始截图：\nhttps://github.com/dapanng/\nleaderboard-kv",
         size=10.5, color=MUTED, spacing=1.4)
    notes(s, "45 秒：三句话——可用性优先+最终收敛；9 个真实场景可复现；幂等与逻辑版本是底线。"
             "最大局限是单机共享磁盘导致分片吞吐未稳定提升，迁移未覆盖源端持续写，快慢路径未自动降级。"
             "结束语：代码、README、结果 JSON、截图都在 GitHub 与报告，欢迎提问。")
