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

async function refresh() {
  try {
    const st = await jget("/api/status");
    renderBoard(st.leaderboard || []);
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
