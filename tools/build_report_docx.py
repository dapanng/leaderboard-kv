#!/usr/bin/env python3
"""Build the Word lab report with real screenshots for all 9 scenarios."""
import os

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOT = os.path.join(ROOT, "screenshots", "crops")
OUT = os.path.join(ROOT, "docs", "Leaderboard-KV-实验报告.docx")

NAVY = RGBColor(0x0B, 0x2A, 0x4A)
BLUE = RGBColor(0x0F, 0x5A, 0x8C)
GREY = RGBColor(0x55, 0x64, 0x78)


def style_base(doc):
    normal = doc.styles["Normal"]
    normal.font.name = "微软雅黑"
    normal.font.size = Pt(10.5)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal.paragraph_format.line_spacing = 1.45
    normal.paragraph_format.space_after = Pt(4)
    for name, size, color in (("Heading 1", 15, NAVY), ("Heading 2", 12, BLUE),
                              ("Heading 3", 11, BLUE)):
        st = doc.styles[name]
        st.font.name = "微软雅黑"
        st._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        st.font.size = Pt(size)
        st.font.color.rgb = color
        st.font.bold = True


def h(doc, text, level=1):
    doc.add_heading(text, level=level)


def p(doc, text, size=10.5, color=None, bold=False, align=None, space=4):
    par = doc.add_paragraph()
    par.paragraph_format.space_after = Pt(space)
    if align:
        par.alignment = align
    run = par.add_run(text)
    run.font.size = Pt(size)
    run.font.name = "微软雅黑"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    run.bold = bold
    if color:
        run.font.color.rgb = color
    return par


def bullet(doc, text, size=10):
    par = doc.add_paragraph(style="List Bullet")
    par.paragraph_format.space_after = Pt(2)
    run = par.add_run(text)
    run.font.size = Pt(size)
    run.font.name = "微软雅黑"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")


def shade(cell, hex_color):
    from docx.oxml import OxmlElement
    tcPr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def table(doc, data, widths, header=True, size=9):
    t = doc.add_table(rows=len(data), cols=len(data[0]))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(data):
        for j, val in enumerate(row):
            cell = t.cell(i, j)
            cell.width = Cm(widths[j])
            cell.text = ""
            par = cell.paragraphs[0]
            run = par.add_run(str(val))
            run.font.size = Pt(size)
            run.font.name = "微软雅黑"
            run._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
            if i == 0 and header:
                run.bold = True
                run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                shade(cell, "0F5A8C")
            elif i % 2 == 0:
                shade(cell, "EFF5FA")
    return t


def fig(doc, filename, caption, width=16.2):
    path = os.path.join(SHOT, filename)
    doc.add_picture(path, width=Cm(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    p(doc, caption, size=8.5, color=GREY, align=WD_ALIGN_PARAGRAPH.CENTER, space=10)


def main():
    doc = Document()
    style_base(doc)
    for section in doc.sections:
        section.top_margin = Cm(2)
        section.bottom_margin = Cm(2)
        section.left_margin = Cm(2.2)
        section.right_margin = Cm(2.2)

    p(doc, "华南师范大学 · 分布式系统课程", size=12, color=GREY,
      align=WD_ALIGN_PARAGRAPH.CENTER, space=16)
    p(doc, "Leaderboard-KV", size=28, color=NAVY, bold=True,
      align=WD_ALIGN_PARAGRAPH.CENTER, space=6)
    p(doc, "面向游戏排行榜负载的分布式 KV Store", size=15, color=BLUE, bold=True,
      align=WD_ALIGN_PARAGRAPH.CENTER, space=18)
    p(doc, "课程实验报告（选题 3：游戏排行榜）", size=12,
      align=WD_ALIGN_PARAGRAPH.CENTER, space=24)
    p(doc, "GitHub：https://github.com/dapanng/leaderboard-kv", size=11,
      align=WD_ALIGN_PARAGRAPH.CENTER, space=6)
    p(doc, "姓名：________________    学号：________________", size=11,
      align=WD_ALIGN_PARAGRAPH.CENTER, space=6)
    p(doc, "2026 年 12 月 9 日", size=11, align=WD_ALIGN_PARAGRAPH.CENTER, space=24)
    p(doc, "摘要：本实验实现了一个 3 副本、异步复制、按分片打散热点的排行榜 KV Store，"
           "完成课程要求的 9 个真实故障注入场景：副本宕机、双向分区+重复 3 份、延迟 10s 乱序、"
           "重启丢内存态、迁移中断、单 key 50% 热点、并发 CAS、时钟回拨、磁盘成功但响应丢失。"
           "9 个场景实测全部 PASS；关键数字、原始日志与截图均保存在仓库 results/ 与 screenshots/。",
      size=10.5, space=8)
    p(doc, "说明：AI 参与了代码调试与文字整理；设计取舍、踩坑修正与数据核对由本人完成，"
           "报告中的失败记录均可在代码与结果中复核。", size=9.5, color=GREY)
    doc.add_page_break()

    h(doc, "1. 选题理解与目标")
    p(doc, "排行榜负载有三个特点：写多读少（一局结束大量分数变更同时到达）；短时间看到旧排名可以接受；"
           "热门玩家的单个 key 可能占 50% 的请求，形成热点。据此我确定的目标不是全局强一致，而是："
           "写路径高可用、故障后最终收敛、重复/乱序不改变结果、热点写被打散。"
           "少量关键 key 再提供一条 2/3 quorum 的安全路径，做成两档一致性。")
    p(doc, "故障模型严格对应课程图片列出的 9 个 topic：①副本 crash-stop；②双向网络分区 + 消息重复三次；"
           "③消息延迟 10 秒后乱序到达；④节点重启后丢失内存状态；⑤新节点迁移一半时宕机；"
           "⑥某 key 占 50% 请求；⑦两个客户端并发 CAS；⑧系统时钟回拨；⑨磁盘写成功但响应丢失。")
    fig(doc, "01_index.png", "图 1  真实仪表盘总览：3 副本在线（Chrome 截屏）")

    h(doc, "2. 系统设计")
    h(doc, "2.1 结构", 2)
    p(doc, "3 个对等副本（node.py，7001-7003）保存全量分片数据；任何节点可接收写，写本地 WAL 并 fsync 后确认，"
           "再异步复制给另外两个副本；读总是读本地。dashboard.py（9000）负责拉起/杀死进程、注入故障、执行场景并落盘结果。")
    h(doc, "2.2 两条一致性路径", 2)
    table(doc, [["路径", "写确认语义", "适用", "代价"],
                ["/write 快路径", "本地 WAL fsync，acked_nodes=[自己]", "排行榜分数", "副本读可能滞后；该节点复制前宕机可能丢"],
                ["/safe_write 安全路径", "同步第二个副本，2/3 quorum，acked_nodes=[自己,对端]", "配额等关键 key", "写延迟增加；少数派不可用时拒绝写"]],
          [2.6, 6.4, 2.8, 4.8], size=9)
    p(doc, "“写入成功”的语义在响应中显式给出：快路径只表示一个节点已保存，安全路径表示两个节点已保存。", size=9.5, color=GREY)
    h(doc, "2.3 版本、去重与 WAL", 2)
    for t in ["每个写带 (version, writer)；version 来自本地 Lamport 风格自增，同版本用 writer 破平（node.py:104）；",
              "set 只接受更新的版本，incr 可交换，因此重复/乱序对求和没有影响；",
              "每个写带唯一 op_id，应用前查 applied 表，命中直接返回 duplicate（node.py:112）；",
              "本地写和副本收到的复制 op 都写各自 WAL，重启可回放；applied 表由 WAL 记录重建；",
              "修复用 /admin/resend：对比对端 oplog，只重推缺失 op。"]:
        bullet(doc, t)
    h(doc, "2.4 热点分片", 2)
    p(doc, "p7 拆成 lb:p7:0 … lb:p7:7 八个分片键，写按分片轮转、按 shard%3 选节点；读排行对 8 个分片求和，"
           "多 7 次本地读换写负载均衡。")
    h(doc, "2.5 故障注入", 2)
    p(doc, "每个节点提供 POST /admin/fault，对发往某个 peer 的复制消息配置 drop / dup / delay_ms / jitter_ms；"
           "另有 clock_offset、conflict_mode（logical/physical）、ablate_cas_check、drop_response_next。"
           "进程 kill 由 dashboard 真实执行，不是代码里的 if 分支。")

    h(doc, "3. 实验方法与结果")
    p(doc, "每个场景统一记录：预测 → 注入 → 观测 → 对照（违反哪项保证 / 为何仍正确）。9 个场景全部 PASS，顺序严格按课程图片。")
    p(doc, "口径说明：集群全程不重置。每个场景先记录基线快照，再在已经承载真实业务数据的活跃集群上叠加故障注入，"
           "因此下表所有数字都是相对基线的增量；各场景用独立 key 前缀（s1:~s9: 等）隔离，互不污染。")
    table(doc, [["#", "场景", "注入", "关键实测（相对基线的增量）", "结果"],
                ["1", "副本宕机", "kill node3；宕机期间写 10 次", "三副本各 +40；md5 一致", "PASS"],
                ["2", "分区+重复", "双向 drop；恢复后 dup=3", "重复忽略 58；最终各 +12", "PASS"],
                ["3", "延迟乱序", "delay=10s, jitter=3s（无 drop）", "延迟期落后；到齐后各 +12", "PASS"],
                ["4", "重启丢内存", "kill node2 后原目录重启", "计数归零；checksum/增量不变；applied 重建", "PASS"],
                ["5", "迁移中断", "144 key 迁到 80 时 kill node4", "resumed_from=80；144/144；md5 一致", "PASS"],
                ["6", "单 key 50%", "1200 ops，p7 占 600", "写占比 68.8%→37.5%；增量均 600", "PASS"],
                ["7", "并发 CAS", "双客户端同 expected；删比较对照", "1 成功 1 冲突；删比较后 11", "PASS"],
                ["8", "时钟回拨", "node2 -60s；logical↔physical", "物理模式拒绝新写；修复后一致", "PASS"],
                ["9", "响应丢失", "fsync 后断响应；同 op_id 重试", "WAL 1 条；计数只 +5；duplicate=true", "PASS"]],
          [0.9, 2.6, 5.0, 7.2, 1.5], size=8)

    h(doc, "3.1 一个副本突然宕机", 2)
    p(doc, "相对基线，宕机期间 node1/node2 的 p7 增量各 +40，node3 不可读；重启后三副本增量齐平（+40/+40/+40），校验和一致。"
           "node3 先回放本地 WAL，再从对端补拉宕机窗口的写。"
           "快路径的可用性与持久性成立；降级的是宕机副本读。")
    fig(doc, "02_replica_crash.png", "图 2  副本宕机结果页")

    h(doc, "3.2 双向分区 + 消息重复三次", 2)
    p(doc, "分区期间只有 node1 相对基线 +12，node2/node3 停在基线，客户端从 node2 读到旧值；恢复后 node1→node2 每条消息复制 3 份（无延迟）。"
           "node2 忽略 58 份重复，最终三副本增量齐平（+12/+12/+12）。分区期间强一致被违反（预期内），幂等与最终一致性成立。")
    fig(doc, "03_partition_dup.png", "图 3  分区 + 重复结果页")

    h(doc, "3.3 消息延迟 10 秒后乱序到达", 2)
    p(doc, "不分区、不重复，只给 node1→node2 注入 delay=10s、jitter=3s。1.2s 时 node1 已 +12、node2 仍在基线、node3 已 +12："
           "node2 读到旧值，node3 正常链路作对照。13s 后 node2 追平，三副本增量齐平（+12/+12/+12），12 条首应用中 8 条乱序。"
           "incr 可交换、set 用 (version,writer) 拒旧值，乱序不影响最终结果。")
    fig(doc, "09_delayed_reorder.png", "图 4  延迟乱序结果页")

    h(doc, "3.4 节点重启后丢失内存状态", 2)
    p(doc, "node2 先写 5 次、node1 写 12 次并制造重复后，SIGKILL node2 再原目录重启。重启前 node2 "
           "writes_received=25、recv_arrivals=60、wal_ops=416；重启后前三项归零或回到个位数，"
           "但 keys、p7 增量（+17）与 checksum 完全不变。applied 去重表由 WAL 回放重建："
           "用旧 op_id 重试返回 duplicate，计数不再 +1。结论：内存运行态会丢（预期），已落 WAL 的数据不丢。")
    fig(doc, "10_restart_memory_loss.png", "图 5  重启丢内存态结果页（重启前后字段对比）")

    h(doc, "3.5 新节点迁移一半时宕机", 2)
    p(doc, "node4 每批 10 个 key 从 node1 拉快照，每批写 WAL 并把 offset fsync 到 migration.json。"
           "144 个 key 迁到 offset=80 时 kill，断点即 {offset:80}；重启 resumed_from=80，续传到 144/144，"
           "node1 与 node4 的 md5 校验和一致。局限：演练假设源数据静态；源端持续写需要快照版本 + 增量追赶。")
    fig(doc, "08_migration_crash.png", "图 6  迁移中断结果页")

    h(doc, "3.6 单 key 占 50% 请求", 2)
    p(doc, "1200 次写中 600 次打 p7，600 次打散到 p1-p12 且排除 p7。单分片时 node1 承担 68.8% 的写；"
           "8 分片后最大节点占比 37.5%（3/3/2）。两种模式下 p7 的增量都精确等于 600。"
           "本次吞吐 234.2 → 228.9 ops/s（0.98×）。共享磁盘 fsync 是瓶颈，"
           "分片改变负载分布，不增加单机磁盘同步写能力。")
    fig(doc, "04_hot_key.png", "图 7  热点分片结果页")

    h(doc, "3.7 两个客户端同时 CAS", 2)
    p(doc, "两客户端都读到 v1、准备写 11；服务端在锁内二次比较版本后提交（node.py:531）。正常路径 1 成功 1 冲突，"
           "失败者按最新版本重试后终值 12。对照组删除二次比较后两个请求都成功，终值仍是 11，即丢失更新。")
    fig(doc, "05_cas_race.png", "图 8  并发 CAS 结果页")

    h(doc, "3.8 系统时间倒退一分钟 + 3.9 响应丢失", 2)
    p(doc, "时钟：node2 拨慢 60s 后，逻辑版本模式正常收敛；node1 切成纯物理时钟 LWW 后，node2 的新写 D 因时间戳早 60s 被拒绝，"
           "出现 C/D 分歧；切回逻辑版本并由 node2 重推 D 后收敛。"
           "响应丢失：node1 已 fsync 1 条 WAL 但响应被丢弃，客户端收到连接错误；同 op_id 重试两次均返回 duplicate，"
           "WAL 仍 1 条，计数只 +5 一次，三副本均 5。")
    fig(doc, "06_clock_rollback.png", "图 9  时钟回拨结果页")
    fig(doc, "07_lost_ack.png", "图 10  响应丢失结果页")

    h(doc, "4. 踩坑记录（真实调试痕迹）")
    for t in [
        "热点实验第一次增量是 650 而非 600：另外 50% 的“非热点”流量仍随机打到 p7。修正为排除 p7 后，两种模式都精确 600。",
        "热 key 第一次校验和不一致：副本只把本地接收的写落 WAL，复制消息应用后没有持久化；在 /replicate 应用成功后补写 WAL。",
        "时钟实验的 sync_now 同步补拉曾把 dashboard 请求打超时；改为由 node2 resend 按 key 前缀重推缺失 op，语义上就是读修复。",
        "CAS 实验一度误判 WARN：重试成功后读取的仍是重试前的快照；把终值读取移到重试之后才是 12。",
        "迁移线程启动即崩：Node 初始化漏了 mig_path 属性，迁移 0 个 key；补上后才在 80/144 处真实截到宕机并续传。",
        "早期版本用 shutil.rmtree 删 data 目录触发了宿主批量删除保护。本次改造彻底去掉 reset：集群全程不重置，改用独立 key 前缀隔离 + 基线增量口径，不再删除任何目录。",
        "吞吐本次 0.98×，未稳定提升：共享磁盘 fsync 串行瓶颈，报告如实保留，不包装成“分片一定提速”。",
        "/oplog 端点误写成 self.oplog（Handler 上并无此属性）：任何拉取 oplog 的操作都抛 AttributeError，副本在 catch-up 阶段静默死掉，节点重启后起不来。修正为 n.oplog 后故障才真正消失。",
        "三个端点（/snapshot、/admin/logs、/cas）曾在持有全局锁的情况下写响应。写 socket 在对端不读时会阻塞，全局锁被长期占住，所有其他请求一起排队超时，迁移场景因此跑了 124 秒才失败。改为锁内只算数据、锁外再写响应后，迁移场景 11.5 秒通过。",
        "一次性故障被后台流量抢先消耗：drop_response_next 原对“下一次到达的写”生效，而集群一直在跑后台流量。改成按 op_id 绑定后，丢响应实验才稳定复现。",
        "/admin/resend 不带前缀时要推送整个 oplog，集群跑久了必然超时；现在所有场景都按 key 前缀精确补发。",
    ]:
        bullet(doc, t, size=9.5)

    h(doc, "5. 取舍与局限")
    for t in [
        "快路径只保本地落盘：换低延迟与分区可写，代价是副本读滞后、leader 复制前宕机可能丢最近写。",
        "异步复制 + 逻辑版本 LWW：实现简单、吞吐好；计数器用可交换 incr + op_id 去重，不做复杂 CRDT 合并。",
        "热点分片：写均衡改善，但读要聚合 8 个分片；单机共享磁盘下吞吐未稳定提升，真实多机才可能兑现扩展性。",
        "迁移只覆盖静态源数据的断点续传；源端持续写需要快照版本 + 增量追赶。",
        "故障模型未覆盖磁盘损坏、脑裂双主；快慢路径尚未自动降级，op_id 表没有 GC。",
    ]:
        bullet(doc, t, size=9.5)

    h(doc, "6. 课程六问速答")
    table(doc, [["问题", "结论", "证据 / 代码"],
                ["删掉版本比较？", "两个并发 CAS 都成功，终值 11 而非 12，丢失更新", "cas_race · node.py:531"],
                ["写成功=几个节点？", "快路径 1 个（本地 fsync）；安全路径 2 个（2/3 quorum），响应含 acked_nodes", "/write · /safe_write"],
                ["哪里读到旧值？", "副本本地读；分区时 node2 读 0、node1 读 12，属允许的短时旧读", "partition_dup"],
                ["quorum 2 改 1？", "确认写只存一份；leader 崩可能丢；跨副本读己之写失败", "/safe_write 语义"],
                ["为什么不用物理时钟？", "回拨 60s 让新写被判旧拒绝；同毫秒并发无法排序", "clock_rollback · node.py:104"],
                ["失败请求的 HB？", "两 CAS 窗口内重叠=并发、无 HB；失败者重试读到 v2，happens-after", "cas_race · 响应版本"]],
          [4.0, 8.6, 5.4], size=8.5)
    p(doc, "完整追问见 docs/典型问题回答.md。", size=9, color=GREY)

    h(doc, "7. 复现方式与任务-文件对应")
    p(doc, "终端 1：python dashboard.py；终端 2：python experiments/run_all.py；浏览器打开 http://127.0.0.1:9000。", size=9.5)
    table(doc, [["任务", "场景名", "结果文件", "实现文件"],
                ["1 副本宕机", "replica_crash", "results/replica_crash.json", "scen_replica_crash.py"],
                ["2 分区+重复", "partition_dup", "results/partition_dup.json", "scen_partition_dup.py"],
                ["3 延迟乱序", "delayed_reorder", "results/delayed_reorder.json", "scen_delayed_reorder.py"],
                ["4 重启丢内存", "restart_memory_loss", "results/restart_memory_loss.json", "scen_restart_memory_loss.py"],
                ["5 迁移中断", "migration_crash", "results/migration_crash.json", "scen_migration_crash.py"],
                ["6 单 key 50%", "hot_key", "results/hot_key.json", "scen_hot_key.py"],
                ["7 并发 CAS", "cas_race", "results/cas_race.json", "scen_cas_race.py"],
                ["8 时钟回拨", "clock_rollback", "results/clock_rollback.json", "scen_clock_rollback.py"],
                ["9 响应丢失", "lost_ack", "results/lost_ack.json", "scen_lost_ack.py"]],
          [3.0, 3.5, 6.2, 4.5], size=8.5)
    p(doc, "代码仓库：https://github.com/dapanng/leaderboard-kv", size=9.5, color=BLUE)

    doc.save(OUT)
    print("saved:", OUT)


if __name__ == "__main__":
    main()
