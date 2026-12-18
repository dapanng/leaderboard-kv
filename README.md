# Leaderboard-KV

**游戏排行榜分布式 KV Store** —— 华南师范大学分布式系统课程实验（选题 3）。  
GitHub：<https://github.com/dapanng/leaderboard-kv>

3 个对等副本、异步复制、8 分片热 key、WAL(fsync)、幂等重试、2/3 quorum 安全路径、CAS、迁移断点续传；  
配套真实故障注入平台与 **9 个**可复现场景，严格按课程图片列出的 9 个 topic 顺序排列。

> 本仓库只托管代码（节点、编排、场景脚本、前端、实验运行脚本）；实验报告、PPT、截图、视频等交付物保存在本地，不随仓库上传。
> 运行任一场景后，真实结果写入 `results/<scenario>.json`，浏览器首页原地刷新即可看到，无 mock、无手工填值。

## 快速开始

环境：Windows / macOS / Linux，Python 3.10+；**核心实验只依赖标准库**（无需 Docker/数据库）。

```bash
# 终端 1：仪表盘 + 3 个节点进程（7001-7003，仪表盘 9000）
python dashboard.py
#   启动时会自动打开一次浏览器首页 http://127.0.0.1:9000
#   这一个页面会一直开着：排行榜、实验状态条和实验观测都在页面内原地刷新

# 终端 2：之后每次运行一个场景文件即可，页面自动跟随，不新开标签、不重启 dashboard
python scen_cas_race.py        # 任选：scen_*.py
# 或一次跑全部 9 个：
python experiments/run_all.py
```

每个场景都跑在**同一个持续运行的集群**上：不会重置，也不会清空排行榜。场景先记录一份基线快照，再在已经在承载真实业务数据的活跃集群上叠加故障注入，因此每个场景报告的都是它**实际带来的增量**（相对基线），而不是某个固定数字。结果写入 `results/<scenario>.json`，可直接打开 JSON。  
终端输出统一为英文日志格式，例如 `[16:43:25] PASS  scenario done name=replica_crash verdict=PASS elapsed=10.8s`。  
排行榜页面在 dashboard 启动以及每个场景结束后自动恢复一组 12 名玩家的真实分布底数（p7 为热点玩家、稳居第一），仅为展示，不写入实验结果。

> 集群不重置带来两个直接后果，实验结果因此是**增量口径**：
>
> 1. 每个场景用独立的 key 前缀（`s1:`~`s9:`、`hk:single:`/`hk:shard:`、`cas:normal:`/`cas:ablate:`、`clock:<token>`）隔离，互不污染；
> 2. 排行榜总分在整个会话中持续累积，可以在网页上直接看到分数一轮轮往上涨。

只运行某一个场景（推荐：单文件即可，页面原地刷新）：

```bash
python dashboard.py                 # 终端 1：保持运行，浏览器只开这一次
python scen_hot_key.py              # 终端 2：直接运行场景文件
```

浏览器首页是**唯一的观察入口**：启动时打开一次，之后每 2 秒轮询 `/api/status`，
只替换排行榜、状态条和"实验观测"三个区域的内容；**不 reload、不新开标签或窗口、
不要求重启 dashboard.py**。实验观测区显示关键观测值、保证、执行步骤、结论和节点日志。

场景写在隔离前缀上以保证增量可测，首页看到的榜单跳动是同一批写入的实时投影，
不影响任何实验结果。若未启动 dashboard，脚本会自建临时集群并在终端提示"无网页"。

一次完整演示只需两个终端：终端 1 保持 `python dashboard.py` 运行，终端 2 依次运行 `scen_*.py`；浏览器首页会原地刷新，不需要重开页面。

核心实验与结果页只依赖 Python 标准库；`requirements.txt` 里列出的 `python-docx` / `python-pptx` / `Pillow` 仅用于本地生成报告、PPT 与截图，不参与实验运行。

## 目录

```
node.py                  单节点 KV（WAL/异步复制/去重/CAS/分片/迁移）
cluster.py               集群进程编排（启动/停止/后台流量/种子数据）
dashboard.py             仪表盘、进程编排、故障注入与场景 API（9000）
scenario_lib.py          实验公共工具（基线快照、增量对比、收敛等待）
scen_replica_crash.py    场景一：副本突然宕机
scen_partition_dup.py    场景二：双向分区 + 消息重复三次
scen_delayed_reorder.py  场景三：消息延迟 10 秒后乱序到达
scen_restart_memory_loss.py 场景四：节点重启后丢失内存状态
scen_migration_crash.py  场景五：新节点迁移到一半时宕机（断点续传）
scen_hot_key.py          场景六：热点分片压测
scen_cas_race.py         场景七：两个客户端同时执行 CAS
scen_clock_rollback.py   场景八：系统时间突然倒退一分钟
scen_lost_ack.py         场景九：磁盘写成功但响应在途中丢失
experiments/run_all.py   一键跑全部场景
experiments/run_one.py   单独跑一个场景（dashboard 不可用时自动拉临时集群）
experiments/logutil.py   终端日志格式
experiments/transcript.py 把结果 JSON 转成终端文字
web/                     排行榜展示页（纯前端，只展示排行榜）
tools/show_result.py     在终端打印某个场景的结果（ASCII 摘要）
tools/show_summary.py    在终端打印九个场景的总览
results/                 运行时生成：每个场景的结果 JSON（不在仓库内，运行后自动创建）
```

> `data/`、`logs/`、`results/` 都在 `.gitignore` 中，由程序运行时自动创建。

## 设计概要

### 两条一致性路径

| 路径                      | 客户端确认语义                                    | 适用        | 代价                     |
| ----------------------- | ------------------------------------------ | --------- | ---------------------- |
| `POST /write` 快路径       | 本地 WAL `fsync` 后确认，`acked_nodes=[自己]`      | 排行榜分数     | 副本读可能滞后；该节点复制前宕机可能丢最近写 |
| `POST /safe_write` 安全路径 | 同步第二个副本，`2/3 quorum`，`acked_nodes=[自己,对端]` | 配额等关键 key | 写延迟增加；少数派不可用时拒绝写       |

### 版本与去重

- 每个写带 `(version, writer)`；version 为节点本地 Lamport 风格自增，logical 模式比 `(version, writer)`、physical 模式比 `(ts, writer)`，同版本用 writer 破平（`node.py:122`）；
- `set` 只接受更新版本；`incr` 可交换，配合 `op_id` 去重，重复/乱序不改变求和结果（`node.py:127` `_apply_op`，去重查表在 `node.py:130`）；
- 本地写与副本收到的复制 op 都写各自 WAL，重启可回放并重建 `applied` 去重表；
- 分区/时钟修复用 `POST /admin/resend` 对比对端 oplog，只重推缺失 op。

### 热点分片与 CAS

- `lb:p7` 拆成 `lb:p7:0..7` 八个分片，写按 `shard % 3` 分摊到 3 个副本；读排行对 8 个分片求和；
- 安全 key 的 CAS 在锁内二次比较版本后提交（`node.py:614`）；删除该比较可复现丢失更新。

### 故障注入原语

`POST /admin/fault` 支持按目标 peer 配置：`drop`、`dup`、`delay_ms`、`jitter_ms`；以及

|                                         |                                                     |
| --------------------------------------- | --------------------------------------------------- |
| `clock_offset`、\`conflict_mode=logical  | physical`、`ablate_cas_check`、`drop_response_next\`。 |
| 进程 kill/restart 由 dashboard 真实操作操作系统进程。 |                                                     |

## 实验场景与真实结果（按课程图片顺序）

下表所有数字都是**相对基线的增量**（场景开始前先拍基线快照，之后只报告它带来的变化）。集群全程不重置，排行榜分数在整个会话中持续累积。

| # | 课程 topic          | 场景名                   | 关键实测（增量口径）                                         | 结论   |
| - | ----------------- | --------------------- | -------------------------------------------------- | ---- |
| 1 | 一个副本突然宕机          | `replica_crash`       | 基线之上三副本各 +2000；md5 一致                                | PASS |
| 2 | 双向分区 + 消息重复三次     | `partition_dup`       | 分区期间 node1 独涨 +600；node2 忽略 230 份重复；最终三副本各 +600       | PASS |
| 3 | 消息延迟 10 秒后乱序到达    | `delayed_reorder`     | 延迟期内只有部分副本到齐；到齐后三副本各 +600                           | PASS |
| 4 | 节点重启后丢失内存状态       | `restart_memory_loss` | 内存计数归零后重新计数；keys / p7 增量 / checksum 不变；applied 表重建 | PASS |
| 5 | 新节点在数据迁移到一半时宕机    | `migration_crash`     | 迁到 170/336 时被杀；重启从 `resumed_from=170` 续传；md5 一致      | PASS |
| 6 | 某个 key 占据 50% 的请求 | `hot_key`             | 写占比 81.9%→52.4%；p7 增量两种模式都 = 1800；吞吐 1.14×          | PASS |
| 7 | 两个客户端同时执行 CAS     | `cas_race`            | 正常 1 成功 1 冲突→12；删比较后双双成功→11（丢失更新）                  | PASS |
| 8 | 系统时间突然倒退一分钟       | `clock_rollback`      | 物理 LWW 拒绝新写 D；切回逻辑 + 重推后收敛                         | PASS |
| 9 | 磁盘写成功，但响应在途中丢失    | `lost_ack`            | 该 op_id 只落 1 条 WAL；计数只 +250；重试 `duplicate=true`      | PASS |

说明：**PASS ≠ 没有违反保证**。场景 2/3 的强一致是预期内违反；PASS 表示预测与观测一致、允许的降级被正确解释、修复路径成立。

### 一个如实保留的负面结果

热点分片把单节点写占比从 81.9% 降到 52.4%，但单机三进程共用同一块磁盘，`fsync` 串行成为瓶颈。  
本次吞吐 178.4 → 203.7 ops/s（1.14×）；说明分片解决的是负载分布，  
不是单机 I/O 上限；独立磁盘的真实集群才可能转化为吞吐。

## API（节点，7001-7003）

| 方法   | 路径                         | 说明                                   |
| ---- | -------------------------- | ------------------------------------ |
| POST | `/write`                   | 快路径写；`{key,type,delta/value,op_id?}` |
| POST | `/safe_write`              | 2/3 quorum 安全写                       |
| POST | `/cas`                     | CAS；`{key,expected,value,op_id?}`    |
| GET  | `/read?key=`               | 本地读                                  |
| GET  | `/sum?player=&shards=8`    | 分片计数求和                               |
| GET  | `/admin/status`            | 状态、WAL、去重、故障配置、迁移进度                  |
| POST | `/admin/fault`             | 注入故障/时钟/消融开关                         |
| POST | `/admin/resend`            | 对比 oplog 重推缺失 op                     |
| GET  | `/snapshot?offset=&limit=` | 迁移快照分页                               |
| POST | `/admin/migrate`           | 新节点启动迁移（`source` URL）                |

## 仓库范围与本地交付物

- **本仓库只包含代码**：`node.py`、`cluster.py`、`dashboard.py`、`scenario_lib.py`、`scenarios.py`、`scen_*.py`、`experiments/`、`web/`、`tools/show_result.py`、`tools/show_summary.py`、`README.md`、`requirements.txt`、`.gitignore`。
- 提交用报告（DOCX/PDF、含 11 张分列时空图）、PPT、演示视频、截图、讲解讲义等**非代码交付物保存在本地，不上传到 GitHub**。
- 本仓库的 `results/` 目录由脚本运行时自动创建；本地生成报告用的数字来自本地 `results/*.json`（未入库）。

## 说明与限制

- 模拟方式：单机 3 进程（题目允许 Docker/虚拟机或“任何你觉得可以的方式”）；未使用 Docker，避免未验证的容器脚本。
- 故障模型：crash-stop + 消息层故障；未覆盖磁盘损坏、脑裂双主。
- 迁移演练假设源数据静态；源端持续写需要快照版本 + 增量追赶。
- 快慢路径未做自动降级；`op_id` 表未做 TTL/GC。
- AI 用于代码调试与文档整理；设计取舍、踩坑修正、数据核对由本人完成，失败记录可复现。
