// Small SVG charts with hover tooltips and a table view; no libraries, so the
// dashboard works offline. Colors are categorical CSS slots (--s1..--s8),
// assigned per entity (a player or run name), never by rank: human and scripted
// keep 1 and 2, the fighters selected in the picker (fighters.js) take the rest.
// Anyone else is grey, so a slot never goes to whichever name is drawn first.
import { esc } from "./md.js";

const NS = "http://www.w3.org/2000/svg";
const slots = new Map();
export function setColorOrder(names) {
  // Fixed slots: human 1, scripted 2, then the given names in order.
  slots.clear();
  ["human", "scripted", ...names].forEach(n => { if (!slots.has(n) && slots.size < 8) slots.set(n, slots.size + 1); });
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
export function lineChart(host, { title, series, xLabel = "", yFormat, height = 220, yMin }) {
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
  let y0 = yMin ?? Math.min(...ys), y1 = Math.max(...ys);
  if (y0 === y1) { y0 -= 0.5; y1 += 0.5; }
  const yt = niceTicks(y0, y1); y0 = Math.min(y0, yt[0]); y1 = Math.max(y1, yt[yt.length - 1]);
  const X = x => m.l + (x1 === x0 ? 0.5 : (x - x0) / (x1 - x0)) * (W - m.l - m.r);
  const Y = y => m.t + (1 - (y - y0) / (y1 - y0)) * (H - m.t - m.b);
  const svg = el("svg", { width: W, height: H, class: "svg" }, body);
  yt.forEach(v => {
    el("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), class: "grid" }, svg);
    el("text", { x: m.l - 6, y: Y(v) + 4, class: "tick", "text-anchor": "end" }, svg).textContent = fmt(v, yFormat);
  });
  niceTicks(x0, x1, 6).filter(v => v >= x0 && v <= x1).forEach(v => {
    el("text", { x: X(v), y: H - m.b + 16, class: "tick", "text-anchor": "middle" }, svg).textContent = v;
  });
  if (xLabel) el("text", { x: (m.l + W - m.r) / 2, y: H - 4, class: "tick", "text-anchor": "middle" }, svg).textContent = xLabel;
  series.forEach(s => {
    const c = s.color || colorFor(s.name);
    const pts = s.points.filter(p => p[1] != null);
    el("path", { d: pts.map((p, i) => `${i ? "L" : "M"}${X(p[0])},${Y(p[1])}`).join(""), fill: "none", stroke: c, "stroke-width": 2, "stroke-linejoin": "round" }, svg);
    if (pts.length === 1) el("circle", { cx: X(pts[0][0]), cy: Y(pts[0][1]), r: 4, fill: c }, svg);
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
      return p ? `<div><i style="background:${s.color || colorFor(s.name)}"></i>${esc(s.name)} <b>${fmt(p[1], yFormat)}</b></div>` : "";
    }).join("");
    showTip(`<div class="tip-h">${esc(xLabel)} ${best}</div>${lines}`, ev);
  });
  hit.addEventListener("mouseleave", () => { hideTip(); cross.setAttribute("visibility", "hidden"); dots.forEach(d => d.setAttribute("visibility", "hidden")); });
}

// Grouped vertical bars. groups: [{name, values: [..per category]}]
export function groupedBars(host, { title, categories, groups, yFormat = v => (v * 100).toFixed(0) + "%", height = 220, note = (g, i) => "" }) {
  const legend = groups.map(g => [g.name, g.color || colorFor(g.name)]);
  const rows = [["", ...groups.map(g => g.name)], ...categories.map((c, i) => [c, ...groups.map(g => yFormat(g.values[i]))])];
  const body = frame(host, title, legend, rows);
  if (!groups.length) { body.innerHTML = `<div class="empty">no data</div>`; return; }
  const W = Math.max(host.clientWidth - 24, 280), H = height, m = { l: 44, r: 8, t: 10, b: 24 };
  const vmax = Math.max(...groups.flatMap(g => g.values), 1e-9);
  const yt = niceTicks(0, vmax, 4), ymax = yt[yt.length - 1];
  const Y = v => m.t + (1 - v / ymax) * (H - m.t - m.b);
  const svg = el("svg", { width: W, height: H, class: "svg" }, body);
  yt.forEach(v => {
    el("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), class: "grid" }, svg);
    el("text", { x: m.l - 6, y: Y(v) + 4, class: "tick", "text-anchor": "end" }, svg).textContent = yFormat(v);
  });
  const cw = (W - m.l - m.r) / categories.length, gap = 2;
  const bw = Math.max(Math.min((cw - 10) / groups.length - gap, 28), 3);
  categories.forEach((c, i) => {
    const cx = m.l + cw * i + cw / 2, x0 = cx - (groups.length * (bw + gap) - gap) / 2;
    el("text", { x: cx, y: H - 6, class: "tick", "text-anchor": "middle" }, svg).textContent = c;
    groups.forEach((g, j) => {
      const v = g.values[i] || 0, x = x0 + j * (bw + gap), y = Y(v), h = Math.max(H - m.b - y, 0);
      const r = Math.min(4, bw / 2, h);
      const path = h > 0 ? `M${x},${H - m.b}V${y + r}Q${x},${y} ${x + r},${y}H${x + bw - r}Q${x + bw},${y} ${x + bw},${y + r}V${H - m.b}Z` : "";
      const bar = el("path", { d: path, fill: g.color || colorFor(g.name) }, svg);
      const hit = el("rect", { x: x - gap / 2, y: m.t, width: bw + gap, height: H - m.t - m.b, fill: "transparent" }, svg);
      hit.addEventListener("mousemove", ev => showTip(`<div class="tip-h">${esc(c)}</div><div><i style="background:${g.color || colorFor(g.name)}"></i>${esc(g.name)} <b>${yFormat(v)}</b></div>${note(g, i)}`, ev));
      hit.addEventListener("mouseleave", hideTip);
      void bar;
    });
  });
  el("line", { x1: m.l, x2: W - m.r, y1: H - m.b, y2: H - m.b, class: "axis" }, svg);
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
