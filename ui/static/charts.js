// Small SVG charts with hover tooltips and a table view; no libraries, so the
// dashboard works offline. Colors are categorical CSS slots (--s1..--s8),
// assigned per entity (a player or run name), never by rank: human and scripted
// keep 1 and 2, the fighters selected in the picker (fighters.js) take the rest.
// Anyone else is grey, so a slot never goes to whichever name is drawn first.
import { esc } from "./md.js";

const NS = "http://www.w3.org/2000/svg";
const slots = new Map();
export function setColorOrder(names) {
  // human 1, scripted 2. The others keep the slot they had; new names take the lowest free one.
  const want = ["human", "scripted", ...names];
  [...slots.keys()].forEach(n => { if (!want.includes(n)) slots.delete(n); });
  want.forEach(n => {
    if (slots.has(n)) return;
    const used = new Set(slots.values());
    for (let k = n === "human" ? 1 : n === "scripted" ? 2 : 3; k <= 8; k++) if (!used.has(k)) { slots.set(n, k); break; }
  });
}
export function colorFor(name) {
  return slots.has(name) ? `var(--s${slots.get(name)})` : "var(--text-muted)";
}

const tip = (() => {
  const d = document.createElement("div");
  d.className = "tooltip";
  document.body.appendChild(d);
  return d;
})();
function showTip(html, ev) {
  tip.innerHTML = html;
  tip.style.display = "block";
  const r = tip.getBoundingClientRect();
  let x = ev.clientX + 14, y = ev.clientY + 14;
  if (x + r.width > innerWidth - 8) x = ev.clientX - r.width - 14;
  if (y + r.height > innerHeight - 8) y = ev.clientY - r.height - 14;
  tip.style.left = x + "px"; tip.style.top = y + "px";
}
export function hideTip() { tip.style.display = "none"; }

function el(tag, attrs = {}, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

function niceTicks(lo, hi, n = 5) {
  if (!(hi > lo)) { hi = lo + 1; }
  const span = hi - lo, step0 = span / n;
  const mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => span / s <= n) || 10 * mag;
  // From the step at or below lo to the step at or above hi, so the ticks cover the data.
  const out = [];
  const end = Math.ceil(hi / step - 1e-9) * step;
  for (let v = Math.floor(lo / step + 1e-9) * step; v <= end + step * 1e-6; v += step) out.push(+v.toFixed(10));
  return out;
}

const fmt = (v, f) => v == null || Number.isNaN(v) ? "–" : (f ? f(v) : (Math.abs(v) >= 100 ? v.toFixed(0) : +v.toFixed(3)));

// A chart card: title, legend, svg area, and a Table toggle.
function frame(host, title, legend, tableRows) {
  host.innerHTML = "";
  host.classList.add("chart");
  const head = document.createElement("div");
  head.className = "chart-head";
  head.innerHTML = `<span class="chart-title">${esc(title)}</span>`;
  if (legend && legend.length >= 2) {
    const lg = document.createElement("span");
    lg.className = "legend";
    lg.innerHTML = legend.map(([n, c]) => `<span><i style="background:${c}"></i>${esc(n)}</span>`).join("");
    head.appendChild(lg);
  }
  const btn = document.createElement("button");
  btn.className = "link small"; btn.textContent = "table";
  head.appendChild(btn);
  host.appendChild(head);
  const body = document.createElement("div");
  host.appendChild(body);
  const table = document.createElement("div");
  table.className = "tablewrap"; table.hidden = true;
  if (tableRows) {
    const [hdr, ...rows] = tableRows;
    table.innerHTML = `<table><thead><tr>${hdr.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  }
  host.appendChild(table);
  btn.onclick = () => { table.hidden = !table.hidden; body.hidden = !table.hidden; btn.textContent = table.hidden ? "table" : "chart"; };
  return body;
}

// series: [{name, color?, points: [[x, y], ...]}]
export function lineChart(host, { title, series, xLabel = "", yFormat, height = 220, yMin, yMax, xTicks, dots: markers = false, note = () => "" }) {
  series = series.filter(s => s.points.length);
  const legend = series.map(s => [s.name, s.color || colorFor(s.name)]);
  const xsAll = [...new Set(series.flatMap(s => s.points.map(p => p[0])))].sort((a, b) => a - b);
  const rows = [[xLabel || "x", ...series.map(s => s.name)],
    ...xsAll.map(x => [x, ...series.map(s => { const p = s.points.find(q => q[0] === x); return p ? fmt(p[1], yFormat) : ""; })])];
  const body = frame(host, title, legend, rows);
  if (!series.length) { body.innerHTML = `<div class="empty">no data</div>`; return; }
  const W = Math.max(host.clientWidth - 24, 280), H = height, m = { l: 48, r: 16, t: 10, b: xLabel ? 40 : 28 };
  const xs = series.flatMap(s => s.points.map(p => p[0])), ys = series.flatMap(s => s.points.map(p => p[1])).filter(v => v != null);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  let y0 = yMin ?? Math.min(...ys), y1 = yMax ?? Math.max(...ys);
  if (y0 === y1) { y0 -= 0.5; y1 += 0.5; }
  const yt = niceTicks(y0, y1); y0 = Math.min(y0, yt[0]); y1 = Math.max(y1, yt[yt.length - 1]);
  const X = x => m.l + (x1 === x0 ? 0.5 : (x - x0) / (x1 - x0)) * (W - m.l - m.r);
  const Y = y => m.t + (1 - (y - y0) / (y1 - y0)) * (H - m.t - m.b);
  const svg = el("svg", { width: W, height: H, class: "svg" }, body);
  yt.forEach(v => {
    el("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), class: "grid" }, svg);
    el("text", { x: m.l - 6, y: Y(v) + 4, class: "tick", "text-anchor": "end" }, svg).textContent = fmt(v, yFormat);
  });
  (xTicks || niceTicks(x0, x1, 6)).filter(v => v >= x0 && v <= x1).forEach(v => {
    el("text", { x: X(v), y: H - m.b + 16, class: "tick", "text-anchor": "middle" }, svg).textContent = v;
  });
  if (xLabel) el("text", { x: (m.l + W - m.r) / 2, y: H - 4, class: "tick", "text-anchor": "middle" }, svg).textContent = xLabel;
  series.forEach(s => {
    const c = s.color || colorFor(s.name);
    const pts = s.points.filter(p => p[1] != null);
    el("path", { d: pts.map((p, i) => `${i ? "L" : "M"}${X(p[0])},${Y(p[1])}`).join(""), fill: "none", stroke: c, "stroke-width": 2, "stroke-linejoin": "round" }, svg);
    if (markers || pts.length === 1) pts.forEach(p => el("circle", { cx: X(p[0]), cy: Y(p[1]), r: 4, fill: c, stroke: "var(--surface)", "stroke-width": 2 }, svg));
  });
  const cross = el("line", { y1: m.t, y2: H - m.b, class: "cross", visibility: "hidden" }, svg);
  const dots = series.map(s => el("circle", { r: 4, fill: s.color || colorFor(s.name), stroke: "var(--surface)", "stroke-width": 2, visibility: "hidden" }, svg));
  const hit = el("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent" }, svg);
  hit.addEventListener("mousemove", ev => {
    const r = svg.getBoundingClientRect(), mx = ev.clientX - r.left;
    let best = xsAll[0];
    xsAll.forEach(x => { if (Math.abs(X(x) - mx) < Math.abs(X(best) - mx)) best = x; });
    cross.setAttribute("x1", X(best)); cross.setAttribute("x2", X(best)); cross.setAttribute("visibility", "visible");
    const lines = series.map((s, i) => {
      const p = s.points.find(q => q[0] === best);
      if (p && p[1] != null) { dots[i].setAttribute("cx", X(best)); dots[i].setAttribute("cy", Y(p[1])); dots[i].setAttribute("visibility", "visible"); }
      else dots[i].setAttribute("visibility", "hidden");
      return p ? `<div><i style="background:${s.color || colorFor(s.name)}"></i>${esc(s.name)} <b>${fmt(p[1], yFormat)}</b> ${note(s, best)}</div>` : "";
    }).join("");
    showTip(`<div class="tip-h">${esc(xLabel)} ${best}</div>${lines}`, ev);
  });
  hit.addEventListener("mouseleave", () => { hideTip(); cross.setAttribute("visibility", "hidden"); dots.forEach(d => d.setAttribute("visibility", "hidden")); });
}

// Horizontal bars, one series: items [{label, value}]
export function hbars(host, { title, items, color = "var(--s1)", format = v => v }) {
  const body = frame(host, title, null, [["", "value"], ...items.map(it => [it.label, format(it.value)])]);
  if (!items.length) { body.innerHTML = `<div class="empty">none</div>`; return; }
  const vmax = Math.max(...items.map(i => i.value), 1e-9);
  body.innerHTML = `<div class="hbars">${items.map(it => `
    <div class="hbar-row" title="${esc(it.label)}: ${esc(format(it.value))}"><span class="hbar-label">${esc(it.label)}</span>
    <span class="hbar-track"><span class="hbar" style="width:${(it.value / vmax * 100).toFixed(1)}%;background:${it.color || color}"></span></span>
    <span class="hbar-val">${esc(format(it.value))}</span></div>`).join("")}</div>`;
}

// Share of runs that got at least this far. groups: [{name, color, n, reached: {stage: runs}}]
export function reachChart(host, { title, groups, xLabel, last }) {
  const top = last || Math.max(2, ...groups.map(g => Math.max(0, ...Object.keys(g.reached).map(Number))));
  const xs = Array.from({ length: top }, (_, i) => i + 1);
  lineChart(host, {
    title, xLabel, yMin: 0, yMax: 1, xTicks: xs, dots: true, height: 250, yFormat: v => (v * 100).toFixed(0) + "%",
    series: groups.filter(g => g.n).map(g => ({ name: g.name, color: g.color, n: g.n, points: xs.map(x => [x, (g.reached[x] || 0) / g.n]) })),
    note: (s, x) => { const g = groups.find(y => y.name === s.name); return `<span class="muted">${g.reached[x] || 0} of ${g.n}</span>`; },
  });
}

// A mean with its 95% interval in a table cell, on the axis [lo, hi] the column shares.
export function rangeCell(v, ci, [lo, hi], color = "var(--text-2)") {
  if (v == null) return "";
  const W = 150, X = x => 5 + (Math.min(Math.max(x, lo), hi) - lo) / (hi - lo || 1) * (W - 10);
  return `<svg width="${W}" height="16" class="svg range" role="img" aria-label="${v.toFixed(2)}${ci ? `, likely between ${ci[0].toFixed(2)} and ${ci[1].toFixed(2)}` : ""}">
    <line x1="0" x2="${W}" y1="8" y2="8" class="grid"/>${ci ? `<line x1="${X(ci[0])}" x2="${X(ci[1])}" y1="8" y2="8" stroke="${color}" stroke-width="2" stroke-linecap="round"/>` : ""}
    <circle cx="${X(v)}" cy="8" r="4.5" fill="${color}" stroke="var(--surface)" stroke-width="1.5"/>
    ${ci ? `<title>95% interval ${ci[0].toFixed(2)} to ${ci[1].toFixed(2)}</title>` : ""}</svg>`;
}

// Differences with their 95% intervals, better always to the right. Each row has its own scale:
// the measures have different units. lines: rows of eval/verdict.py, with `call`.
export function forest(lines, [nameA, nameB]) {
  const W = 260, mid = W / 2;
  const f = (v, l, sign) => v == null ? "–" : (sign && v > 0 ? "+" : "") + (+v).toFixed(l.digits);
  const bar = l => {
    if (l.diff == null || l.lo == null) return "";
    const s = l.better < 0 ? -1 : 1, m = Math.max(Math.abs(l.lo), Math.abs(l.hi), 1e-9) * 1.1;
    const X = v => mid + s * v / m * (mid - 4), c = l.call === "better" ? "var(--good)" : l.call === "worse" ? "var(--bad)" : "var(--text-muted)";
    const [x1, x2] = [X(l.lo), X(l.hi)].sort((a, b) => a - b);
    return `<svg width="${W}" height="20" class="svg" role="img" aria-label="difference ${f(l.diff, l, true)}, between ${f(l.lo, l, true)} and ${f(l.hi, l, true)}"><line x1="${mid}" x2="${mid}" y1="0" y2="20" class="axis"/>
      <line x1="${x1}" x2="${x2}" y1="10" y2="10" stroke="${c}" stroke-width="2" stroke-linecap="round"/><circle cx="${X(l.diff)}" cy="10" r="5" fill="${c}" stroke="var(--surface)" stroke-width="2"/></svg>`;
  };
  const owned = lines.some(l => l.owner);
  const CALL = { better: ["good", "better"], worse: ["bad", "worse"], unclear: ["", "not clear"] };
  return `<div class="tablewrap"><table class="forest"><thead><tr><th>measure</th>${owned ? "<th>whose</th>" : ""}<th class="num">A: ${esc(nameA)}</th><th class="num">B: ${esc(nameB)}</th>
    <th class="axis-h"><span>← B worse</span><span>B better →</span></th><th class="num">difference (95% interval)</th><th class="num">p</th><th></th></tr></thead><tbody>
    ${lines.map(l => { const [k, t] = l.better ? CALL[l.call] || CALL.unclear : ["", "neither"]; return `<tr><td class="wrap">${esc(l.name)}</td>${owned ? `<td class="muted">${esc(l.owner || "")}</td>` : ""}
      <td class="num">${f(l.base, l)}</td><td class="num">${f(l.cand, l)}</td><td>${l.better ? bar(l) : ""}</td>
      <td class="num">${f(l.diff, l, true)} <span class="muted">(${f(l.lo, l, true)} to ${f(l.hi, l, true)})</span></td><td class="num">${l.p == null ? "–" : l.p < 0.001 ? "<0.001" : l.p.toFixed(3)}</td>
      <td><span class="badge ${k}">${t}</span></td></tr>`; }).join("")}</tbody></table></div>`;
}

// Two bars per row, A over B, on one scale. rows: [{label, sub, a, b, tip}]; b null: one side.
export function pairBars(host, { title, rows, names, colors, format = v => v }) {
  const two = names.length > 1;
  const body = frame(host, title, two ? names.map((n, i) => [n, colors[i]]) : null,
    [["", ...names], ...rows.map(r => [r.label, format(r.a), ...(two ? [format(r.b)] : [])])]);
  const max = Math.max(...rows.flatMap(r => [r.a || 0, r.b || 0]), 1e-9);
  const one = (v, c) => `<span class="pb-line"><span class="hbar" style="width:${((v || 0) / max * 82).toFixed(1)}%;background:${c}"></span><span class="hbar-val">${esc(format(v))}</span></span>`;
  body.innerHTML = `<div class="pairbars">${rows.map((r, i) => `<div class="pb-row" data-i="${i}"><span class="pb-label">${esc(r.label)}${r.sub ? `<small>${esc(r.sub)}</small>` : ""}</span>
    <span class="pb-bars">${one(r.a, colors[0])}${two ? one(r.b, colors[1]) : ""}</span></div>`).join("")}</div>`;
  body.querySelectorAll(".pb-row").forEach(el => {
    el.addEventListener("mousemove", ev => showTip(`<div class="tip-h">${esc(rows[el.dataset.i].label)}</div>${rows[el.dataset.i].tip || ""}`, ev));
    el.addEventListener("mouseleave", hideTip);
  });
}
