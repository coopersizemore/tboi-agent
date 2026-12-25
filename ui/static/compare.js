// The Compare page: two bots in the same eval. Which is better, how sure is that, and why.
import { forest, reachChart } from "./charts.js";
import { esc } from "./md.js";
import { api, evalTitle, go, groupName, MAIN, num, pct, pval, q, signed } from "./util.js";
import { whyPanel } from "./why.js";

const COLORS = ["var(--s1)", "var(--s2)"];
const HEAD = { better: ["good", "B is better"], worse: ["bad", "B is worse"], unclear: ["", "No clear difference"] };

export function createCompare(el) {
  el.innerHTML = `
    <div class="page-head"><h1>Compare</h1><p>Two bots in the same eval: which one is better, how sure that is, and which part of the bot made the difference.</p></div>
    <div class="card pickers">
      <label>Eval<select id="c-eval"></select></label>
      <label><span><i class="key" style="background:${COLORS[0]}"></i>A, the one to beat</span><select id="c-a"></select></label>
      <button id="c-swap" title="Swap A and B" aria-label="Swap A and B">⇄</button>
      <label><span><i class="key" style="background:${COLORS[1]}"></i>B, the new one</span><select id="c-b"></select></label>
    </div>
    <div id="c-out"></div>`;
  const $ = s => el.querySelector(s), out = $("#c-out");
  let G = [], seen = 0;

  const of = ev => G.filter(g => g.eval === ev && g.n);
  const text = (g, all) => `${groupName(g, all)} · ${g.n} ${g.unit} · ${num(g.main)} ${MAIN[g.kind]} · ${g.last.slice(0, 10)}`;

  // Without a choice: the newest full-size eval against the biggest baseline of another bot.
  function defaults(ev) {
    const all = of(ev), big = Math.max(...all.map(g => g.n)), full = all.filter(g => g.n >= big / 3);
    const b = full[0], a = full.filter(g => g !== b).sort((x, y) => (y.baseline - x.baseline) || y.last.localeCompare(x.last))[0];
    return [a?.id, b?.id];
  }

  async function show(params) {
    const me = ++seen;
    if (!G.length) out.innerHTML = '<p class="muted">Loading…</p>';
    G = (await api("/api/groups")).groups;
    if (me !== seen) return;
    const byId = id => G.find(g => g.id === id);
    let [a, b] = [byId(params.get("a")), byId(params.get("b"))];
    const evs = [...new Set(G.filter(g => g.n).map(g => g.eval))].filter(e => of(e).length > 1);
    if (!evs.length) { out.innerHTML = '<p class="muted">There is nothing to compare yet: it takes two bots with results of the same eval.</p>'; return; }
    const order = ["endless", "gauntlet", "rooms-wide"];
    evs.sort((x, y) => (order.indexOf(x) + 1 || 9) - (order.indexOf(y) + 1 || 9));
    const ev = (a || b)?.eval || (evs.includes(params.get("eval")) ? params.get("eval") : evs[0]);
    const [da, db] = defaults(ev), all = of(ev);
    a ||= byId(da === b?.id ? db : da); b ||= byId(db === a?.id ? da : db);
    $("#c-eval").innerHTML = evs.map(e => `<option value="${esc(e)}" ${e === ev ? "selected" : ""}>${esc(evalTitle(e))}</option>`).join("");
    for (const [id, g] of [["#c-a", a], ["#c-b", b]]) $(id).innerHTML = all.map(x => `<option value="${esc(x.id)}" ${x.id === g?.id ? "selected" : ""}>${esc(text(x, all))}</option>`).join("");
    if (!a || !b || a.id === b.id) { out.innerHTML = '<p class="muted">Choose two different bots.</p>'; return; }
    out.innerHTML = '<p class="muted">Comparing…</p>';
    let d;
    try { d = await api(`/api/compare?a=${q(a.id)}&b=${q(b.id)}`); }
    catch (e) { if (me === seen) out.innerHTML = `<div class="card"><b>These two can't be compared.</b> ${esc(e.message)}</div>`; return; }
    if (me === seen) render(d, [groupName(a, all), groupName(b, all)]);
  }

  function render(d, names) {
    const v = d.verdict, open = d.a.job || d.b.job, [cls, sure] = HEAD[v.call], full = d.kind === "floors", gaunt = d.kind === "gauntlet";
    const head = !open ? sure : { better: "B is ahead so far", worse: "B is behind so far", unclear: "No clear difference so far" }[v.call];
    const up = d.pairs.filter(p => p.b > p.a).length, down = d.pairs.filter(p => p.b < p.a).length;
    out.innerHTML = `
      <div class="card verdict ${cls}"><h2>${head}</h2><p>${esc(v.text)}</p><p class="muted small">${esc(v.note)}.</p>
        ${d.notes.length ? `<ul class="notes">${d.notes.map(n => `<li>${esc(n).replace(/`([^`]+)`/g, "<code>$1</code>")}</li>`).join("")}</ul>` : ""}</div>
      <div class="grid2">${full || gaunt ? '<div id="c-reach"></div>' : ""}
        ${full ? `<div class="chart"><div class="chart-head"><span class="chart-title">Milestones, all runs</span></div><div class="tablewrap"><table><thead><tr><th>reached</th><th class="num">A: ${esc(names[0])}</th><th class="num">B: ${esc(names[1])}</th><th class="num">p</th></tr></thead><tbody>
          ${d.reach.map(r => `<tr><td>stage ${r.stage}</td><td class="num">${pct(r.a / r.na)} <span class="muted">${r.a}/${r.na}</span></td><td class="num">${pct(r.b / r.nb)} <span class="muted">${r.b}/${r.nb}</span></td><td class="num">${pval(r.p)}</td></tr>`).join("")}
          <tr><td>runs won</td><td class="num">${d.a.wins ?? "–"}</td><td class="num">${d.b.wins ?? "–"}</td><td></td></tr><tr><td>stuck or timed out</td><td class="num">${d.a.stuck}</td><td class="num">${d.b.stuck}</td><td></td></tr>
          <tr><td>rooms per run</td><td class="num">${num(d.a.rooms_per_run, 0)}</td><td class="num">${num(d.b.rooms_per_run, 0)}</td><td></td></tr></tbody></table></div></div>` : ""}</div>
      ${full ? "" : `<div class="card"><h2>${gaunt ? "Measures" : "By kind of room"}</h2>${forest(v.lines, names)}<p class="muted small">Better is always to the right. Every row has its own scale.</p></div>`}
      ${full ? '<div class="card" id="c-why"></div>' : ""}
      ${d.pairs.length ? `<details class="card"><summary><b>Seed by seed:</b> B got further on ${up}, A on ${down}, the same on ${d.pairs.length - up - down}</summary><div class="tablewrap tall"><table><thead><tr><th>seed</th><th class="num">A's stage</th><th class="num">B's stage</th><th class="num">difference</th></tr></thead><tbody>
        ${d.pairs.slice().sort((x, y) => (y.b - y.a) - (x.b - x.a)).map(p => `<tr><td class="mono">${esc(p.seed)}</td><td class="num">${p.a}</td><td class="num">${p.b}</td><td class="num">${signed(p.b - p.a, 0)}</td></tr>`).join("")}</tbody></table></div></details>` : ""}
      ${d.rooms.length ? `<div class="card"><h2>Rooms that changed most</h2><div class="tablewrap tall"><table><thead><tr><th>room</th><th></th><th class="num">hits, A</th><th class="num">hits, B</th><th class="num">difference</th><th class="num">cleared, A</th><th class="num">cleared, B</th></tr></thead><tbody>
        ${d.rooms.map(r => `<tr><td class="mono">${esc(r.id)} <span class="muted">${esc(r.goto)}</span></td><td>${r.boss ? "boss" : ""}</td><td class="num">${num(r.a, 1)}</td><td class="num">${num(r.b, 1)}</td><td class="num">${signed(r.b - r.a, 1)}</td><td class="num">${r.ca}</td><td class="num">${r.cb}</td></tr>`).join("")}</tbody></table></div></div>` : ""}
      <p class="small"><a href="#evals?id=${q(d.a.id)}">All of A: ${esc(names[0])}</a> · <a href="#evals?id=${q(d.b.id)}">All of B: ${esc(names[1])}</a></p>`;
    const side = (x, i) => ({ name: `${"AB"[i]}: ${names[i]}`, color: COLORS[i], n: x.n, reached: x.reached });
    if (full || gaunt) reachChart($("#c-reach"), { title: full ? "Share of runs that reached each stage" : "Share of gauntlets that cleared this many rooms", xLabel: full ? "stage" : "rooms cleared", groups: [side(d.a, 0), side(d.b, 1)], last: gaunt ? 8 : undefined });
    if (full) whyPanel($("#c-why"), { a: d.a.id, b: d.b.id, names, colors: COLORS, unreadMb: d.unread_mb });
  }

  $("#c-eval").onchange = e => go("compare", { eval: e.target.value });
  const picked = () => go("compare", { a: $("#c-a").value, b: $("#c-b").value });
  $("#c-a").onchange = picked; $("#c-b").onchange = picked;
  $("#c-swap").onclick = () => go("compare", { a: $("#c-b").value, b: $("#c-a").value });
  return { show };
}
