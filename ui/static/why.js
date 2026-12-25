// "Where the health goes": the part of a full-run comparison (or of one eval) that needs the
// logs. The first pass over a long log takes a while, so it isn't started unasked for those.
import { forest, pairBars } from "./charts.js";
import { esc } from "./md.js";
import { api, num, pval, q } from "./util.js";

const OWNER = { fighter: "the fighter's part: fights", controller: "the controller's part: outside fights", planner: "the planner's part: what he finds" };

// One sentence per part of the bot: what clearly changed, and that nothing else did.
function reading(lines) {
  const real = lines.filter(l => l.better && l.owner !== "all");
  const say = l => `<b>${l.call === "better" ? "Better" : "Worse"}:</b> ${esc(l.name)}, ${num(l.cand, l.digits)} against ${num(l.base, l.digits)} (${esc(OWNER[l.owner] || l.owner)}).`;
  const clear = real.filter(l => l.call !== "unclear");
  return clear.length ? clear.map(say).join("<br>") : "No single part of the bot changed clearly. Where the bars below differ most is a place to look, not a finding.";
}

export function whyPanel(host, { a, b = null, names, colors, unreadMb }) {
  host.innerHTML = `<h2>${b ? "Why" : "Where the health goes"}</h2><div class="body"></div>`;
  const body = host.querySelector(".body");
  const load = async () => {
    body.innerHTML = `<p class="muted">Reading the logs… ${unreadMb > 1 ? "About a minute per 100 MB the first time." : ""}</p>`;
    try { draw(await api(`/api/why?a=${q(a)}${b ? `&b=${q(b)}` : ""}`)); }
    catch (e) { body.innerHTML = `<p class="muted">Can't say: ${esc(e.message)}</p>`; }
  };
  function draw(d) {
    const fmt = v => num(v, 2), two = !!d.b;
    const src = s => s.sources.length ? `<div class="muted">mostly ${s.sources.map(([n, c]) => `${esc(n)} ${c}`).join(", ")}</div>` : "";
    const most = x => Math.max(d.a.areas[x.key].per_10, two ? d.b.areas[x.key].per_10 : 0);
    const tip = (s, n) => `<div>${esc(n)}: <b>${num(s.lost, 0)}</b> half hearts, last hit of <b>${s.deaths}</b> runs</div>${src(s)}`;
    body.innerHTML = `${two ? `<p>${reading(d.lines)}</p>${forest(d.lines, names)}
        <p class="muted small">Better is always to the right. Every row has its own scale. ${d.pairs ? `${d.pairs} seeds both played, compared pair by pair.` : "Different seeds, so chance plays a larger part."} With this many rows, one in twenty looks clear by luck.</p>` : ""}
      <div class="grid2"><div class="w-areas"></div><div><div class="chart"><div class="chart-head"><span class="chart-title">Stage by stage</span></div><div class="tablewrap w-stages"></div></div></div></div>
      <details><summary>Every measure from the logs</summary><div class="tablewrap"><table><thead><tr><th>measure</th><th>task</th>${names.map(n => `<th class="num">${esc(n)}</th>`).join("")}${two ? '<th class="num">p</th>' : ""}</tr></thead><tbody>
        ${d.measures.map(m => `<tr><td class="wrap">${esc(m.name)}</td><td class="muted">${esc(m.task)}</td><td class="num">${esc(m.a)}</td>${two ? `<td class="num">${esc(m.b)}</td><td class="num">${pval(m.p)}</td>` : ""}</tr>`).join("")}</tbody></table></div></details>`;
    pairBars(body.querySelector(".w-areas"), {
      title: "Half hearts lost per 10 rooms, by where", names, colors, format: fmt,
      rows: d.areas.slice().sort((x, y) => most(y) - most(x)).map(x => ({ label: x.text, sub: x.owner, a: d.a.areas[x.key].per_10, b: two ? d.b.areas[x.key].per_10 : null,
        tip: tip(d.a.areas[x.key], names[0]) + (two ? tip(d.b.areas[x.key], names[1]) : "") })) });
    const sides = two ? [d.a, d.b] : [d.a], top = Math.max(...sides.map(s => s.stages.length));
    const cols = [["got there", s => s.got], ["died there", s => s.died], ["health on arrival", s => num(s.hp, 1)], ["lost per fight", s => num(s.per_fight)], ["bosses won", s => s.bosses ? `${s.won}/${s.bosses}` : "–"]];
    const key = i => two ? `<i class="key" style="background:${colors[i]}"></i>` : "";
    body.querySelector(".w-stages").innerHTML = `<table><thead><tr><th>stage</th>${two ? "<th></th>" : ""}${cols.map(([n]) => `<th class="num">${n}</th>`).join("")}</tr></thead><tbody>
      ${Array.from({ length: top }, (_, i) => sides.map((s, k) => { const x = s.stages[i]; return `<tr class="${two && !k ? "first" : ""}"><td>${k ? "" : i + 1}</td>${two ? `<td>${key(k)}${"AB"[k]}</td>` : ""}${x ? cols.map(([, f]) => `<td class="num">${f(x)}</td>`).join("") : `<td class="muted" colspan="${cols.length}">nobody got here</td>`}</tr>`; }).join("")).join("")}</tbody></table>`;
  }
  if (unreadMb > 20) {
    body.innerHTML = `<p>${unreadMb.toFixed(0)} MB of logs haven't been read since they last changed. Reading them runs at low priority next to the games and is kept for next time.</p><button class="primary">Read the logs</button>`;
    body.querySelector("button").onclick = load;
  } else load();
}
