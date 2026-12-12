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
