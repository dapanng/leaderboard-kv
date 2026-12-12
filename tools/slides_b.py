#!/usr/bin/env python3
"""PPT slides 8-17: detailed text and real terminal screenshots."""
import os

from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches

from ppt_helpers import (ACCENT, AMBER, GREEN, LINE, MUTED, PANEL, PANEL2, PURPLE, RED,
                         SHOT, TEXT, bullet_list, codebox, header, image, notes,
                         rect, slide, table, tag, text)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERM = os.path.join(ROOT, "screenshots", "terminal")


def shot(name):
    return os.path.join(SHOT, name)


def term(name):
    return os.path.join(TERM, name)


def s8_crash(prs):
    s = slide(prs)
    header(s, 8, "05 · 实验一", "一个副本突然宕机：写不中断，重启回放 + 补拉")
    bullet_list(s, Inches(0.6), Inches(1.5), Inches(5.8), Inches(4.6), [
        "先说口径：这个集群全程不重置。场景开始前先拍一张基线快照，后面报的都是它实际造成的增量，而不是某个固定数字。",
        "我先写下预测：一个副本被杀掉以后，客户端仍然应该能写；宕机副本不可读；它重启以后先回放本地 WAL，再从对端补拉宕机窗口的写。",
        "注入的方法是真实杀进程：健康期写 30 次，然后 kill node3，接着向存活副本写 10 次。不是代码里的 if 分支打印，而是操作系统层面的进程终止。",
        "宕机期间 node1 和 node2 相对基线各 +40，node3 显示 down；这说明快路径的写没有因为一个副本消失而中断。",
        "node3 重启后三副本增量齐平，都是 +40，md5 校验和一致；它回放本地 WAL，再补拉宕机窗口漏掉的写。",
        "因此可用性成立，已确认写的持久性也成立；降级的是宕机副本的读，而恢复是自动完成的，不需要人工拷数据。",
    ], size=10.6, gap=8, line_spacing=1.16)
    tag(s, Inches(0.6), Inches(6.15), Inches(2.2), Inches(0.42), "宕机副本读降级", color=AMBER)
    tag(s, Inches(3.0), Inches(6.15), Inches(2.6), Inches(0.42), "确认写仍在 2 副本", color=GREEN)
    image(s, term("replica_crash.png"), Inches(6.65), Inches(1.5), Inches(6.1), Inches(5.1),
          caption="真实截图：终端运行 tools/show_result.py replica_crash")
    notes(s, "60 秒：先强调口径——集群不重置，所有数字是相对基线的增量。30 次健康写后 kill node3，再写 10 次；"
             "宕机中两副本各 +40、node3 down，重启后三副本各 +40，校验和一致；"
             "node3 回放本地 WAL 后补拉宕机窗口。追问两副本同时宕机：快路径仍确认，只剩一份，"
             "持久性降级，应切安全路径；当前未自动降级，是局限。")


def s9_partition_dup(prs):
    s = slide(prs)
    header(s, 9, "05 · 实验二", "双向分区 + 消息重复三次：幂等去重与最终收敛")
    bullet_list(s, Inches(0.6), Inches(1.5), Inches(5.8), Inches(4.6), [
        "这是课程第二个 topic。我的预测是：双向分区期间两端各说各话，node1 还能写，node2/node3 读到旧值；恢复后重复的消息只能生效一次。",
        "注入时先让 node1 与 node2、node3 双向 drop，期间 12 次写全部落在 node1，于是只有 node1 相对基线 +12，node2/node3 保持基线。客户端从 node2 读到的就是旧值，这是场景允许的短时旧读。",
        "恢复链路后我只加一个故障：node1 到 node2 的每条复制 dup=3，不加延迟。补发之后 node2 累计忽略 58 份重复消息，只有 12 次是首应用。",
        "最终三副本的增量齐平，都是 +12。这里验证的是幂等去重和最终一致性；分区期间强一致被违反是预期内的，因为场景明确允许短时旧读。",
        "如果业务不能接受旧读，正确做法不是假装强一致，而是像安全路径那样在少数派拒绝写。当前实现选择可用性优先，代价就是分区期间的读分歧。",
    ], size=10.6, gap=8, line_spacing=1.16)
    image(s, term("partition_dup.png"), Inches(6.65), Inches(1.5), Inches(6.1), Inches(5.1),
          caption="真实截图：终端运行 tools/show_result.py partition_dup")
    notes(s, "60 秒：这一页只讲双向分区与重复三份，不再混入延迟乱序。双向断链，12 次写全在 node1；"
             "node2 读基线值、node1 读 +12，短时旧读允许。恢复后 dup=3：node2 忽略 58 份重复，最终三副本各 +12。"
             "追问为什么允许分区写：可用性优先；若不能接受旧读，应像安全路径拒绝少数派写。")


def s10_delayed_reorder(prs):
    s = slide(prs)
    header(s, 10, "05 · 实验三", "消息延迟 10 秒后乱序到达：顺序无关，最终收敛")
    bullet_list(s, Inches(0.6), Inches(1.5), Inches(5.8), Inches(4.6), [
        "这是从原 merged 场景里拆出来的独立 topic：不分区、不重复，只给 node1 到 node2 的链路注入 delay=10s 和 jitter=3s。node1 到 node3 保持正常链路作为对照。",
        "写完 12 次后 1.2 秒观测：node1 已经 +12，node2 还停在基线，node3 也是 +12。这说明变慢的是目标链路，不是集群整体卡住；node2 的旧读是延迟窗口内的预期现象。",
        "等 13 秒再读，三副本的增量都是 +12。node2 的 recv_arrivals 显示 12 条首应用中有 7 条是乱序到达的，说明抖动确实打乱了消息顺序。",
        "为什么乱序仍然正确？因为计数器 incr 可交换，先加谁后加都一样；set 类型则用 (version, writer) 拒绝旧版本，晚写但版本新的值最终生效。",
        "结论是：顺序无关的设计让最终一致性成立。墙钟时间不参与排序，这与后面的时钟回拨实验互相印证。",
    ], size=10.6, gap=8, line_spacing=1.16)
    image(s, term("delayed_reorder.png"), Inches(6.65), Inches(1.5), Inches(6.1), Inches(5.1),
          caption="真实截图：终端运行 tools/show_result.py delayed_reorder")
    notes(s, "60 秒：这是课程单列的 topic，和实验二分开。只加 10s 延迟与 3s 抖动，不分区不重复；"
             "1.2s 时 node2 还在基线，node3 已 +12；13s 后 node2 收敛，7 条首应用乱序。"
             "追问 set 会不会被乱序覆盖：不会，set 比较 (version,writer)，旧版本被拒；incr 本身可交换。")


def s11_restart_memory(prs):
    s = slide(prs)
    header(s, 11, "05 · 实验四", "节点重启后丢失内存状态：WAL 重建，计数清零")
    bullet_list(s, Inches(0.6), Inches(1.5), Inches(5.8), Inches(4.6), [
        "这个 topic 原来是缺失的，我单独补做。预测是：进程被杀后，内存里的计数、故障配置、到达日志一定会丢；但已落 WAL 的 key、值、版本和 applied 去重表应该能重建。",
        "注入前我先让 node2 写 5 次、node1 写 12 次，并人为制造重复。此时 node2 的 writes_received 是 25，recv_arrivals 有 60 条，wal_ops 计数是 416。",
        "然后 SIGKILL node2，再用原来的 data 目录重启。重启后内存态全部归零：writes_received=0、replicated=0、dropped=0，wal_ops 计数也回到个位数。",
        "但持久态完全不变：keys 数量不变，p7 的增量仍是 +17，checksum 与重启前完全一致。这说明已确认写没有丢。",
        "最后我用重启前的 op_id 重试一次，返回 duplicate=true，计数没有再加。applied 表由 WAL 记录重建，这就是 WAL fsync 的实际意义。",
    ], size=10.6, gap=8, line_spacing=1.16)
    image(s, term("restart_memory_loss.png"), Inches(6.65), Inches(1.5), Inches(6.1), Inches(5.1),
          caption="真实截图：终端运行 tools/show_result.py restart_memory_loss")
    notes(s, "60 秒：这是补上的课程 topic。kill node2 后进程内计数、故障配置、到达日志全部清零；"
             "但 WAL 回放 restore key/value/version 与 applied 表，checksum 与 p7 总分不变，"
             "同 op_id 重试仍 duplicate。追问 WAL 回放会不会重复：同一 op_id 命中 applied 直接跳过。")


def s12_migration(prs):
    s = slide(prs)
    header(s, 12, "05 · 实验五", "新节点迁移一半时宕机：按批提交 + 断点续传")
    bullet_list(s, Inches(0.6), Inches(1.5), Inches(5.8), Inches(4.6), [
        "预测是：新节点按 10 个 key 一批拉快照，每批写 WAL 并把 offset fsync 到 migration.json；中途被杀后应该从断点继续，而不是重头或跳批。",
        "源集群此时已经积累了 144 个 key，我直接启动 node4 迁移。采样看到 offset 到 80 时 kill 掉 node4，磁盘上的 migration.json 就是 {offset:80}。",
        "重启 node4 后 migration 状态显示 resumed_from=80，它从断点继续拉到 144/144；node1 与 node4 的 md5 校验和一致，verified=true。",
        "关键点不是“迁移能重试”，而是“按批提交 + 断点持久化”：每批落盘后才推进 offset，所以重试不重头、不跳批；mig-op_id 保证同一批不会重复应用。",
        "局限是这次演练假设源数据静态。如果源端在迁移期间持续写，需要快照版本加增量 op 追赶，这部分我没有覆盖，答辩时会明确说明。",
    ], size=10.6, gap=8, line_spacing=1.16)
    image(s, term("migration_crash.png"), Inches(6.65), Inches(1.5), Inches(6.1), Inches(5.1),
          caption="真实截图：终端运行 tools/show_result.py migration_crash")
    notes(s, "60 秒：node4 每批 10 key，fsync offset；迁到 80/144 时 kill，断点 80；重启续传 144/144，"
             "校验和一致。追问源端持续写：未覆盖，需要快照版本+增量追赶。"
             "追问重复应用：offset 续传 + mig-op_id + 版本 LWW。")


def s13_hot(prs):
    s = slide(prs)
    header(s, 13, "05 · 实验六", "单 key 占 50% 请求：分片摊平负载")
    bullet_list(s, Inches(0.6), Inches(1.5), Inches(5.8), Inches(4.6), [
        "工作负载是 1200 次写，其中 600 次打热点玩家 p7，另外 600 次打散到 p1-p12 并且刻意排除 p7，保证热点比例精确等于 50%。",
        "基线是 p7 单分片，所有热点写落到同一个 key。实测 node1 承担 68.8% 的写，node2 是 18.8%，node3 是 12.5%，负载明显倾斜。",
        "改成 8 分片后，写按 shard%3 分摊，最大节点占比降到 37.5%，分布是 37.5/37.5/25。node3 只有 25% 是因为 8 对 3 取模得到 3/3/2，不是 bug。",
        "两种模式下 p7 相对基线的增量都精确等于 600，说明分片读聚合没有丢也没有重。吞吐本次是 234.2 到 228.9 ops/s，约 0.98 倍。",
        "我必须如实说明：分片改善的是负载分布，不是单机 I/O 上限。三个进程共用一块磁盘，fsync 串行，所以吞吐没有稳定提升；真实多机才可能兑现扩展性。",
    ], size=10.6, gap=8, line_spacing=1.16)
    image(s, term("hot_key.png"), Inches(6.65), Inches(1.5), Inches(6.1), Inches(5.1),
          caption="真实截图：终端运行 tools/show_result.py hot_key")
    notes(s, "60 秒：1200 ops、50% p7、其他玩家排除 p7；单分片 68.8%，8 分片 37.5/37.5/25；p7 增量都 600；"
             "本次吞吐 234.2→228.9（0.98×），说明单机共享磁盘下吞吐随 I/O 波动，"
             "分片解决的是热点分布，不是单机 I/O 上限。追问 node3 25%：8 对 3 取模是 3/3/2，不是 bug。")


def s14_cas(prs):
    s = slide(prs)
    header(s, 14, "05 · 实验七", "两个客户端同时 CAS：提交点决定谁赢")
    bullet_list(s, Inches(0.6), Inches(1.5), Inches(5.8), Inches(4.6), [
        "两个客户端先都读到 v1、值 10，各自准备写 11。服务端在 handler 里 sleep 50-150ms 模拟真实读-改-写窗口，让并发可复现。",
        "正常路径下，服务端在锁内二次比较版本才提交。结果是一个成功、一个冲突；失败者按最新版本重试，最终值 12，版本 v3。",
        "对照组把 ablate_cas_check 打开，也就是删除应用前的版本比较。两个请求都报告成功，但最终值仍是 11——两次 +1 只生效一次，这就是丢失更新。",
        "这行代码在 node.py:531，是课程问题“删掉版本比较会怎样”的直接答案。没有二次检查，读改写窗口里的并发写会互相覆盖。",
        "从 happens-before 看，两个请求在窗口内重叠，彼此并发、没有 HB 关系；失败者的重试发生在获胜提交之后，是 happens-after。",
    ], size=10.6, gap=8, line_spacing=1.16)
    image(s, term("cas_race.png"), Inches(6.65), Inches(1.5), Inches(6.1), Inches(5.1),
          caption="真实截图：终端运行 tools/show_result.py cas_race")
    notes(s, "60 秒：两客户端读 v1 都写 11；正常 1 成功 1 冲突、重试 12；删除比较后两个都成功、"
             "终值 11，丢失更新。追问 happens-before：两请求窗口内并发、无 HB；失败者重试读到 v2，"
             "发生在获胜提交之后，是 happens-after。")


def s15_clock(prs):
    s = slide(prs)
    header(s, 15, "05 · 实验八", "系统时间倒退一分钟：物理时钟不可靠")
    bullet_list(s, Inches(0.6), Inches(1.5), Inches(5.8), Inches(4.6), [
        "先把 node2 的墙钟拨慢 60 秒。在默认的逻辑版本模式下写 B，node1 与 node2 都读到 B，版本 2 大于 1，正常收敛；墙钟只用于展示，不参与新旧判断。",
        "接着 node1 写 C，然后把 node1 切成纯物理时钟 LWW。此时 node2 用回拨后的时间戳写 D，node1 按时间戳判断 D 比 C 旧，于是拒绝 D。",
        "结果出现分歧：node1 是 C，node2 是 D。注意 D 在因果上更新，因为它是在观察到 C 之后写的；但墙钟回拨让物理 LWW 做出错误判断。",
        "修复方式是 node1 切回逻辑版本，然后由 node2 重新推送 D。两副本收敛到 D，版本 v4，writer=2，校验和再次一致。",
        "结论：NTP 只能减小偏差，不能消除回拨、闰秒和同毫秒并发。排序需要逻辑版本或 HLC，我选的是实现更简单的 Lamport 版本加 writer 破平。",
    ], size=10.6, gap=8, line_spacing=1.16)
    image(s, term("clock_rollback.png"), Inches(6.65), Inches(1.5), Inches(6.1), Inches(5.1),
          caption="真实截图：终端运行 tools/show_result.py clock_rollback")
    notes(s, "75 秒：左边时钟：-60s 后逻辑模式收敛；物理 LWW 拒绝新写 D，C/D 分歧；切回逻辑版本、node2 重推修复。"
             "追问 D 更旧为何赢：D 在观察到 C 之后写，逻辑版本 4>3，因果更新；墙钟回拨不改变因果。")


def s16_lost_ack(prs):
    s = slide(prs)
    header(s, 16, "05 · 实验九", "磁盘写成功但响应丢失：重试不加两次")
    bullet_list(s, Inches(0.6), Inches(1.5), Inches(5.8), Inches(4.6), [
        "最后一次注入是 drop_response_next：node1 在 WAL fsync 成功后直接断开连接，响应在返回途中丢失，客户端看到的是连接错误。",
        "此刻客户端其实不知道服务端是否成功；但服务端已经把这条写落盘。实测 node1 的 WAL 有 1 条记录，计数已经 +5。",
        "客户端用同一个 op_id 重试两次。第一次命中 applied 表返回 duplicate=true，第二次同样 duplicate；WAL 仍然只有 1 条，计数只 +5 一次。",
        "这说明幂等键把“至少一次”的重试变成了“恰好一次”的效果。第一次请求服务端成功、客户端不确定，这正是需要幂等键的原因，不能靠猜。",
        "最终三副本 p7 总分都是 5。响应丢失在客户端语义上是 DEGRADED，但持久性与幂等重试都成立。",
    ], size=10.6, gap=8, line_spacing=1.16)
    image(s, term("lost_ack.png"), Inches(6.65), Inches(1.5), Inches(6.1), Inches(5.1),
          caption="真实截图：终端运行 tools/show_result.py lost_ack")
    notes(s, "75 秒：最后响应丢失：WAL 1 条但客户端报错；同 op_id 重试两次 duplicate，计数只 +5。"
             "追问第一次请求到底成功了吗：服务端成功了，客户端不知道；这正是需要幂等键的原因。")


def s17_qa(prs):
    s = slide(prs)
    header(s, 17, "06 · 典型问题", "课程六问：结论 → 实测证据 → 代码位置")
    table(s, [
        ["问题", "详细回答（可照读）", "证据 / 代码"],
        ["删掉版本比较？", "两个并发 CAS 都会通过，终值停在 11 而不是 12，演示丢失更新；锁内二次比较才是真正的提交点。", "cas_race · node.py:531"],
        ["写成功=几个节点？", "快路径 1 个，本地 WAL fsync 后返回，acked_nodes 只有自己；安全路径 2 个，2/3 quorum，响应列出两个节点。", "/write · /safe_write"],
        ["哪里读到旧值？", "副本本地读不等待复制；分区时 node2 读 0 而 node1 读 12，延迟实验里 node2 1.2s 也读到 0，都属于允许的短时旧读。", "partition_dup / delayed_reorder"],
        ["quorum 2 改 1？", "失去确认写至少在两个节点的交叠：leader 确认后、复制前崩溃就会丢；跨副本读己之写也不再保证。", "/safe_write 语义"],
        ["为什么不用物理时钟？", "回拨 60s 后新写 D 按时间戳被判旧而拒绝，出现 C/D 分歧；同毫秒并发也无法排序。逻辑版本不依赖墙钟。", "clock_rollback · node.py:104"],
        ["失败请求的 HB？", "两个 CAS 在读改写窗口内重叠，并发、无 HB；失败者重试读到 v2 才写 v3，因此 happens-after 获胜提交。", "cas_race · 响应版本"],
    ], Inches(0.6), Inches(1.5), Inches(12.15), [2.4, 7.2, 2.6],
        row_h=Inches(0.72), font_size=9.5, header_size=10)
    text(s, Inches(0.6), Inches(6.55), Inches(12.1), Inches(0.35),
         "完整回答与逐页追问见 docs/典型问题回答.md；六问均可用 results/*.json 与真实终端截图复核。",
         size=10, color=MUTED)
    notes(s, "75 秒：六问按“结论→证据→代码”回答：删比较丢更新；写成功 1/2 节点取决于路径；"
             "旧值来自副本本地读；W=1 失去持久交叠与 RYW；物理时钟回拨/同毫秒不可靠；"
             "失败 CAS 与获胜并发无 HB，重试 happens-after。可现场打开结果 JSON。")


def s18_summary(prs):
    s = slide(prs)
    header(s, 18, "07 · 总结", "三句话总结，以及一个不好看但真实的局限")
    cards = [
        ("可用性优先", "快路径本地 WAL 落盘即确认，异步复制；安全 key 走 2/3 quorum 与 CAS。"
                   "写热点不压死单节点，读取允许短时旧值。", ACCENT),
        ("故障可收敛", "9 个真实注入场景全部 PASS：宕机、分区、重复、乱序、重启丢内存、迁移中断、"
                   "热点、CAS、时钟回拨、响应丢失。", GREEN),
        ("幂等是底线", "op_id 去重加逻辑版本，让重试与重复/乱序不改变最终结果；"
                   "WAL 回放让节点重启后数据与去重表都能恢复。", PURPLE),
    ]
    for i, (t, body, c) in enumerate(cards):
        x = Inches(0.6 + i * 4.1)
        rect(s, x, Inches(1.55), Inches(3.85), Inches(2.35), fill=PANEL, line=c)
        text(s, x + Inches(0.22), Inches(1.72), Inches(3.4), Inches(0.35), t, size=15,
             color=c, bold=True)
        text(s, x + Inches(0.22), Inches(2.2), Inches(3.45), Inches(1.5), body, size=10.5,
             color=TEXT, spacing=1.3)
    rect(s, Inches(0.6), Inches(4.15), Inches(7.6), Inches(2.0), fill=PANEL, line=AMBER)
    text(s, Inches(0.85), Inches(4.3), Inches(7.1), Inches(0.35), "局限与下一步", size=14,
         color=AMBER, bold=True)
    text(s, Inches(0.85), Inches(4.75), Inches(7.1), Inches(1.3),
         "单机共享磁盘：分片改善负载分布，但吞吐本次 0.98×，未稳定提升，需多机独立磁盘验证；\n"
         "迁移只覆盖静态源数据，源端持续写需增量追赶；快慢路径未自动降级，op_id 表还没有 GC。",
         size=10.3, color=TEXT, spacing=1.4)
    text(s, Inches(8.6), Inches(4.15), Inches(4.15), Inches(0.5), "谢谢，欢迎提问", size=24,
         color=ACCENT, bold=True)
    text(s, Inches(8.6), Inches(4.9), Inches(4.15), Inches(1.5),
         "代码 / README / 9 份结果 JSON /\n真实终端截图：\nhttps://github.com/dapanng/\nleaderboard-kv",
         size=10.5, color=MUTED, spacing=1.4)
    notes(s, "45 秒：三句话——可用性优先+最终收敛；9 个真实场景可复现；幂等与逻辑版本是底线。"
             "最大局限是单机共享磁盘导致分片吞吐未稳定提升，迁移未覆盖源端持续写，快慢路径未自动降级。"
             "结束语：代码、README、结果 JSON、真实终端截图都在 GitHub 与报告，欢迎提问。")
