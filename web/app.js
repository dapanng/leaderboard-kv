// Leaderboard-only page: render the ranking table; no fault injection or scenario controls.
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

function fmt(n) {
  if (n === undefined || n === null) return "—";
  if (typeof n === "number") return n.toLocaleString("zh-CN");
  return String(n);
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

const METRIC_LABELS = {
  delta_sums: "三副本增量", checksums_equal: "校验和一致", converged: "是否收敛",
  sums_after_recovery: "恢复后分数", sums_after_dup: "补发后分数",
  sums_after_delay: "延迟后分数", persistent_kept: "持久态保留",
  volatile_reset: "内存态清零", dedup_table_rebuilt: "去重表重建",
  node3_wal_entries: "node3 WAL 条数", duplicates_ignored_by_node2: "忽略重复份数",
  out_of_order_first_applies: "乱序首应用", resumed_from: "续传起点",
  final_offset: "最终 offset", total_keys: "总 key 数",
  max_node_share_before: "单分片最大占比", max_node_share_after: "分片后最大占比",
  speedup: "吞吐倍率", p7_delta_single: "单分片 p7 增量",
  p7_delta_sharded: "分片 p7 增量", normal_final: "正常 CAS 终值",
  ablate_final: "消融 CAS 终值", wal_entries_delta: "WAL 增量",
  counter_delta: "计数增量", retry_duplicate: "重试为重复",
  idempotent: "幂等成立", writes_before_crash: "宕机前写入",
  writes_during_crash: "宕机中写入", client_visible_errors: "客户端可见错误",
  rejected_by_physical_clock: "物理时钟拒绝", scope_prefix: "场景 key 前缀",
  checksums_node1: "node1 校验和", checksums_node4: "node4 校验和",
  keys: "key 数量", wal_ops: "WAL 操作数"
};
const METRIC_ORDER = Object.keys(METRIC_LABELS);

function fmtMetric(v) {
  if (v === undefined || v === null) return "—";
  if (typeof v === "boolean") return v ? "是" : "否";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : String(Math.round(v * 100) / 100);
  if (Array.isArray(v)) return v.length ? JSON.stringify(v).slice(0, 80) : "[]";
  if (typeof v === "object") {
    if ("value" in v) return "值 " + fmtMetric(v.value) + " · 版本 " + fmtMetric(v.version);
    const vals = Object.values(v);
    if (vals.length && vals.every(x => typeof x === "number" || typeof x === "string")) {
      return vals.join(" / ");
    }
    return JSON.stringify(v).slice(0, 80);
  }
  return String(v);
}

let obsSignature = null;

function renderObs(live) {
  const sec = document.getElementById("obsSection");
  const box = document.getElementById("obsContent");
  const meta = document.getElementById("obsMeta");
  if (!sec || !box) return;
  const state = live ? live.state : "idle";
  const result = live ? live.result : null;
  if (state !== "done" || !result) {
    sec.style.display = "none";
    obsSignature = null;
    return;
  }
  const signature = [live.name, live.started, live.verdict].join("|");
  if (signature === obsSignature) return;
  obsSignature = signature;
  sec.style.display = "";
  meta.textContent = (live.name || "") + " · 结果原地读取自 results/" + (live.name || "") + ".json";

  box.innerHTML = "";
  const head = el("div", "obsHead");
  head.appendChild(el("b", null, live.title || live.name));
  head.appendChild(el("span", "liveVerdict " + (live.verdict === "PASS" ? "pass" : "warn"), live.verdict));
  box.appendChild(head);

  const grid = el("div", "obsGrid");

  const left = el("div", "obsBlock");
  left.appendChild(el("h4", null, "关键观测值"));
  const mbox = el("div", "obsMetrics");
  const metrics = result.metrics || {};
  const chosen = [];
  METRIC_ORDER.forEach(k => { if (k in metrics && chosen.length < 8) chosen.push(k); });
  Object.keys(metrics).forEach(k => {
    if (chosen.length >= 8) return;
    if (chosen.indexOf(k) < 0) chosen.push(k);
  });
  chosen.forEach(k => {
    const cell = el("div", "obsMetric");
    cell.appendChild(el("span", null, METRIC_LABELS[k] || k));
    cell.appendChild(el("b", null, fmtMetric(metrics[k])));
    mbox.appendChild(cell);
  });
  left.appendChild(mbox);
  grid.appendChild(left);

  const right = el("div", "obsBlock");
  right.appendChild(el("h4", null, "保证与执行步骤"));
  const list = el("ul", "obsList");
  (result.guarantees || []).forEach(g => {
    const li = el("li");
    const status = el("span", g.status === "KEPT" ? "g-ok" : "g-warn", (g.status || "") + " ");
    li.appendChild(status);
    li.appendChild(document.createTextNode((g.name || "") + "：" + (g.why || "")));
    list.appendChild(li);
  });
  (result.steps || []).slice(0, 3).forEach((s, i) => {
    list.appendChild(el("li", null, "步骤 " + (i + 1) + "：" + (s.action || "")));
  });
  right.appendChild(list);
  grid.appendChild(right);
  box.appendChild(grid);

  if (result.conclusion) {
    box.appendChild(el("div", "obsNote", "结论 · " + result.conclusion));
  }
  const logs = (result.logs || []).filter(Boolean);
  if (logs.length) {
    const term = el("div", "obsLog");
    term.textContent = logs.join("\n");
    box.appendChild(term);
  }
}

function renderLive(live) {
  const bar = document.getElementById("liveBar");
  const tag = document.getElementById("liveTag");
  const text = document.getElementById("liveText");
  const verdict = document.getElementById("liveVerdict");
  if (!bar || !live) return;
  bar.className = "livebar " + (live.state || "idle");
  if (live.state === "running") {
    tag.textContent = "运行中";
    text.textContent = live.title || live.name;
    verdict.textContent = "";
  } else if (live.state === "done") {
    tag.textContent = "已完成";
    text.textContent = (live.title || live.name || "") + (live.conclusion ? " · " + live.conclusion : "");
    verdict.textContent = live.verdict || "";
    verdict.className = "liveVerdict " + (live.verdict === "PASS" ? "pass" : "warn");
  } else if (live.state === "error") {
    tag.textContent = "失败";
    text.textContent = live.conclusion || "实验执行出错，请看终端日志";
    verdict.textContent = "ERROR";
    verdict.className = "liveVerdict warn";
  } else {
    tag.textContent = "就绪";
    text.textContent = "在终端运行 python scen_xxx.py 开始实验；榜单会随写入实时跳动";
    verdict.textContent = "";
  }
  renderObs(live);
}

async function refresh() {
  try {
    const st = await jget("/api/status");
    renderBoard(st.leaderboard || []);
    renderLive(st.live);
    const up = (st.nodes || []).filter(n => n.up).length;
    const pill = document.getElementById("clusterPill");
    pill.innerHTML = '<span class="dot ' + (up === 3 ? "ok" : "bad") + '"></span>' + up + "/3 副本在线";
    const now = new Date();
    document.getElementById("clockPill").textContent = now.toLocaleTimeString("zh-CN", {hour12: false});
  } catch (e) {
    const pill = document.getElementById("clusterPill");
    pill.innerHTML = '<span class="dot bad"></span>连接失败';
  }
}

refresh();
setInterval(refresh, 2000);
