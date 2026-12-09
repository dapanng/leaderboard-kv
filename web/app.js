const EXP = [
  ["replica_crash", "场景一 · 一个副本突然宕机", "kill node3 后写继续，重启回放 WAL 并补拉，三副本校验和一致。"],
  ["partition_dup", "场景二 · 双向分区 + 消息重复三次", "双向 drop，恢复后每条复制 dup=3；node2 忽略 24 份重复并最终收敛。"],
  ["delayed_reorder", "场景三 · 消息延迟 10 秒后乱序到达", "delay=10s + jitter=3s；1.2s 时 node2 旧读，13s 后乱序消息到齐并收敛。"],
  ["restart_memory_loss", "场景四 · 节点重启后丢失内存状态", "kill node2 后计数/日志清零，WAL 回放恢复数据与去重表，checksum 不变。"],
  ["migration_crash", "场景五 · 新节点迁移一半时宕机", "80 key 迁到 40 时 kill，断点续传到 80/80，校验和一致。"],
  ["hot_key", "场景六 · 单 key 占 50% 请求", "p7 单分片 vs 8 分片：负载占比与读聚合正确性。"],
  ["cas_race", "场景七 · 两个客户端同时 CAS", "1 成功 1 冲突；删除版本比较后双双成功，演示丢失更新。"],
  ["clock_rollback", "场景八 · 系统时间突然倒退一分钟", "逻辑版本收敛；纯物理时钟 LWW 会把新写判旧并拒绝。"],
  ["lost_ack", "场景九 · 磁盘写成功但响应丢失", "同 op_id 重试返回 duplicate，计数只生效一次。"]
];

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = String(text);
  return e;
}

async function jget(path) {
  const r = await fetch(path, {cache: "no-store"});
  return await r.json();
}

async function jpost(path, body) {
  const r = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"},
                               body: JSON.stringify(body || {})});
  return await r.json();
}

function fmt(n) {
  if (n === undefined || n === null) return "—";
  if (typeof n === "number") return n.toLocaleString("zh-CN");
  return String(n);
}

function faultText(f) {
  const keys = Object.keys(f || {});
  if (!keys.length) return "链路正常 · 无注入";
  return keys.map(k => "→node" + k + " " + JSON.stringify(f[k])).join("  ");
}

function renderNodes(nodes) {
  const box = document.getElementById("nodes");
  box.innerHTML = "";
  nodes.forEach(n => {
    const card = el("div", "node-card");
    const head = el("div", "node-head");
    const left = el("div");
    left.appendChild(el("div", "node-name", "node" + n.id + (n.id === 1 ? " · 快路径协调者" : " · 副本")));
    left.appendChild(el("div", "node-sub", "127.0.0.1:" + n.port + " · " + (n.up ? "up" : "down")));
    head.appendChild(left);
    const badge = el("span", "badge " + (n.up ? "ok" : "bad"));
    badge.innerHTML = '<span class="dot ' + (n.up ? 'ok' : 'bad') + '"></span>' + (n.up ? "运行中" : "已宕机");
    head.appendChild(badge);
    card.appendChild(head);
    const kv = el("div", "kv");
    [["keys", fmt(n.keys)], ["WAL ops", fmt(n.wal_ops)], ["lamport", fmt(n.lamport)],
     ["已写请求", fmt(n.writes_received)], ["去重忽略", fmt(n.dupes_ignored)], ["冲突", fmt(n.cas_conflicts)]]
      .forEach(([k, v]) => {
        const d = el("div");
        d.appendChild(el("label", null, k));
        const b = el("b", null, v);
        d.appendChild(b);
        kv.appendChild(d);
      });
    card.appendChild(kv);
    const fl = el("div", "faultline", n.up ?
      ("故障: " + faultText(n.faults) + " · 时钟偏移 " + (n.clock_offset || 0) + "s · " + (n.conflict_mode || "logical")) :
      "进程未运行（可点击重启 node3 或运行场景）");
    card.appendChild(fl);
    if (n.migration && (n.migration.active || n.migration.done || n.migration.total)) {
      const m = n.migration;
      card.appendChild(el("div", "mig", "迁移: offset " + (m.offset || 0) + "/" + (m.total || 0) +
        (m.resumed_from ? " · resumed_from=" + m.resumed_from : "") + (m.done ? " · 已完成" : " · 进行中")));
    }
    box.appendChild(card);
  });
}

function renderBoard(rows) {
  const tb = document.getElementById("board");
  tb.innerHTML = "";
  const max = Math.max(1, ...rows.map(r => Number(r.sum) || 0));
  rows.slice().sort((a, b) => (Number(b.sum) || 0) - (Number(a.sum) || 0)).forEach((r, i) => {
    const tr = el("tr");
    tr.appendChild(el("td", null, "#" + (i + 1)));
    tr.appendChild(el("td", null, r.player + (r.player === "p7" ? "  (热点)" : "")));
    tr.appendChild(el("td", null, fmt(r.sum)));
    const td = el("td");
    const bar = el("div", "bar");
    const fill = el("i");
    fill.style.width = ((Number(r.sum) || 0) * 100 / max).toFixed(1) + "%";
    bar.appendChild(fill);
    td.appendChild(bar);
    tr.appendChild(td);
    tb.appendChild(tr);
  });
}

function renderHot(hot) {
  const box = document.getElementById("hotline");
  box.innerHTML = "";
  ["node1", "node2", "node3"].forEach(k => {
    const c = el("div", "hotcell");
    c.appendChild(el("label", null, k + " 本地 p7 总分"));
    c.appendChild(el("b", null, fmt(hot[k])));
    box.appendChild(c);
  });
  const vals = ["node1", "node2", "node3"].map(k => hot[k]).filter(v => typeof v === "number");
  const hint = document.getElementById("convHint");
  if (vals.length === 3 && hot.node1 === hot.node2 && hot.node2 === hot.node3) {
    hint.textContent = "三副本已收敛：p7 = " + fmt(hot.node1);
    hint.style.color = "#34d399";
  } else {
    hint.textContent = "副本视图暂未一致（异步复制在途或存在故障注入）";
    hint.style.color = "#fbbf24";
  }
}

function renderFaults(nodes) {
  const up = nodes.filter(n => n.up);
  const parts = up.map(n => "node" + n.id + " " + faultText(n.faults));
  document.getElementById("faultState").textContent = "当前注入规则: " + (parts.join(" | ") || "无");
}

function renderLogs(logs) {
  const box = document.getElementById("logs");
  box.innerHTML = "";
  logs.slice(-14).forEach(l => {
    const line = el("div", "ln");
    const t = new Date((l.ts || 0) * 1000);
    const hh = String(t.getHours()).padStart(2, "0") + ":" + String(t.getMinutes()).padStart(2, "0") +
               ":" + String(t.getSeconds()).padStart(2, "0");
    const span = el("span", "node" + l.node, "[node" + l.node + "]");
    line.appendChild(span);
    line.appendChild(el("span", "muted", " " + hh + " "));
    line.appendChild(el("span", null, (l.msg || "").slice(0, 150)));
    box.appendChild(line);
  });
}

function renderExps() {
  const box = document.getElementById("experiments");
  box.innerHTML = "";
  EXP.forEach(([name, title, desc]) => {
    const card = el("div", "exp-card");
    card.appendChild(el("h3", null, title));
    card.appendChild(el("p", null, desc));
    const acts = el("div", "actions");
    const run = el("button", "primary", "运行实验");
    run.onclick = () => runScenario(name, run);
    const view = el("a", null, "查看结果");
    view.href = "/results.html?name=" + name;
    view.className = "tag";
    view.style.alignSelf = "center";
    acts.appendChild(run);
    acts.appendChild(view);
    card.appendChild(acts);
    box.appendChild(card);
  });
}

async function runScenario(name, btn) {
  btn.disabled = true;
  btn.textContent = "运行中…";
  try {
    const res = await jpost("/api/scenario/" + name, {});
    window.location.href = "/results.html?name=" + name;
  } catch (e) {
    btn.textContent = "失败，查看日志";
    btn.disabled = false;
  }
}

async function seed() {
  await jpost("/api/seed", {});
  refresh();
}

async function act(action, node) {
  await jpost("/api/action", {action: action, node: node});
  refresh();
}

async function clearFaults() {
  await jpost("/api/action", {action: "clear_faults"});
  refresh();
}

async function resetCluster() {
  await jpost("/api/reset", {});
  refresh();
}

async function refresh() {
  try {
    const st = await jget("/api/status");
    renderNodes(st.nodes);
    renderBoard(st.leaderboard || []);
    renderHot(st.hot_player_sums || {});
    renderFaults(st.nodes || []);
    const up = st.nodes.filter(n => n.up).length;
    const pill = document.getElementById("clusterPill");
    pill.innerHTML = '<span class="dot ' + (up === 3 ? "ok" : "bad") + '"></span>' + up + "/3 副本在线";
    const now = new Date();
    document.getElementById("clockPill").textContent = now.toLocaleTimeString("zh-CN", {hour12: false});
  } catch (e) {}
  try {
    const lg = await jget("/api/logs");
    renderLogs(lg.logs || []);
  } catch (e) {}
}

renderExps();
refresh();
setInterval(refresh, 2000);
