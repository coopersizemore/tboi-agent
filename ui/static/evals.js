// The Evals page: every bot in every eval, full runs first; one eval with its runs, sessions and
// checks; and the recordings that belong to no eval. Data: ui/groups.py.
import { hbars, lineChart, rangeCell, reachChart } from "./charts.js";
import { esc } from "./md.js";
import { api, evalTitle, go, groupName, num, pct, playerChips, post, q, runPreset, tile, toast } from "./util.js";
import { whyPanel } from "./why.js";

const FEW = 10, MAX_LINES = 5;             // smaller groups are try-outs; lines in one chart

export function createEvals(el, { onReencode, archivedSection, isArchived }) {
  let G = [], ANALYSES = {}, SESS = null, seen = 0, ev = localStorage.getItem("tboi.fullEval") || "endless", small = false;
  const lines = new Map();                 // group id -> color slot, in the chart of the list
  const cmp = { a: null, b: null };

  const slot = id => lines.has(id) ? `var(--s${lines.get(id)})` : null;
  function draw(id) {
    if (lines.has(id)) { lines.delete(id); return true; }
    if (lines.size >= MAX_LINES) { toast(`${MAX_LINES} lines are the most this chart can tell apart: untick one first`, true); return false; }
    const used = new Set(lines.values());
    for (let k = 1; k <= MAX_LINES; k++) if (!used.has(k)) { lines.set(id, k); break; }
    return true;
  }

  // ---------------------------------------------------------------- the list
  const playing = g => g.job ? ` <span class="badge accent">${g.job.status === "running" ? "playing" : "to be continued"}, ${g.job.done} of ${g.job.units}</span>` : "";
  const ab = g => `<td class="ab">${["a", "b"].map(k => `<button class="small ${cmp[k] === g.id ? "on" : ""}" data-cmp="${k}" aria-pressed="${cmp[k] === g.id}" title="Compare this as ${k.toUpperCase()}">${k.toUpperCase()}</button>`).join("")}</td>`;
  const code = g => `<td class="mono small muted" title="the commit it was played on">${esc(g.commit || "not recorded")}</td>`;

  function table(all, kind) {
    const full = kind === "floors";
    const vals = all.flatMap(g => [g.main, ...(g.ci || [])]).filter(v => v != null), axis = [Math.min(...vals), Math.max(...vals)];
    const h = full ? ["reached 4", "reached 6", "won", "rooms per run", "lost per 10 rooms"] : ["finished", "lost per room"];
    return `<table><thead><tr>${full ? "<th>chart</th>" : ""}<th>bot</th><th class="num">${full ? "runs" : "played"}</th><th class="num">${full ? "mean stage" : "rooms of 8"}</th><th>95% interval</th>${h.map(x => `<th class="num">${x}</th>`).join("")}<th>last played</th><th>code</th><th>compare</th></tr></thead><tbody>
      ${all.map(g => `<tr class="clickable" data-id="${esc(g.id)}">${full ? `<td><label class="tick"><input type="checkbox" data-line ${lines.has(g.id) ? "checked" : ""} aria-label="Show ${esc(g.fighter)} in the chart"><i class="key" style="background:${slot(g.id) || "transparent"}"></i></label></td>` : ""}
        <td><a href="#evals?id=${q(g.id)}">${esc(g.fighter)}</a>${g.layer ? ' <span class="badge">strategy layer</span>' : ""}${playing(g)}</td><td class="num">${g.n}</td><td class="num"><b>${num(g.main)}</b></td><td>${rangeCell(g.main, g.ci, axis, slot(g.id) || undefined)}</td>
        ${full ? `<td class="num">${pct((g.reached[4] || 0) / g.n)}</td><td class="num">${pct((g.reached[6] || 0) / g.n)}</td><td class="num">${g.wins ?? "–"}</td><td class="num">${num(g.rooms_per_run, 0)}</td><td class="num">${num(g.lost_per_10, 1)}</td>`
          : `<td class="num">${pct(g.finished)}</td><td class="num">${num(g.lost_per_room)}</td>`}
        <td>${esc(g.last)}</td>${code(g)}${ab(g)}</tr>`).join("")}</tbody></table>`;
  }

  function list() {
    const fulls = G.filter(g => g.kind === "floors" && g.n), evs = [...new Set(fulls.map(g => g.eval))].filter(e => e !== "unknown");
    evs.sort((a, b) => (b === "endless") - (a === "endless"));
    if (!evs.includes(ev)) ev = evs[0];
    const mine = fulls.filter(g => g.eval === ev), few = mine.filter(g => g.n < FEW).length;
    const shown = mine.filter(g => small || g.n >= FEW).sort((a, b) => b.main - a.main);
    if (![...lines.keys()].some(id => shown.some(g => g.id === id))) { lines.clear(); mine.filter(g => g.n >= FEW).slice(0, 4).forEach(g => draw(g.id)); }
    const gs = G.filter(g => g.kind === "gauntlet" && g.n >= 5), now = gs.filter(g => !g.old_suite), old = gs.filter(g => g.old_suite);
    const best = (x, up = true) => x.slice().sort((a, b) => up ? b.main - a.main : a.main - b.main);
    el.innerHTML = `
      <div class="page-head"><h1>Evals</h1><p>How far each bot gets in real runs. Pick an A and a B to compare them; click a bot for its runs, logs and checks.</p></div>
      <section class="card"><div class="sec-head"><h2>Full runs</h2><span class="seg">${evs.map(e => `<button data-ev="${esc(e)}" class="${e === ev ? "on" : ""}">${esc(evalTitle(e))}</button>`).join("")}</span></div>
        <div id="e-reach"></div>
        <div class="tablewrap">${shown.length ? table(shown, "floors") : '<p class="muted">No full runs yet. Add an endless eval on the Queue page.</p>'}</div>
        ${few ? `<button class="link" id="e-small">${small ? "Hide" : "Show"} ${few} try-out${few === 1 ? "" : "s"} of fewer than ${FEW} runs</button>` : ""}</section>
      ${gs.length ? `<section class="card"><div class="sec-head"><h2>Gauntlet</h2><span class="muted">8 rooms on one health bar</span></div><div class="tablewrap">${now.length ? table(best(now), "gauntlet") : '<p class="muted">Nobody has played the current version of the suite.</p>'}</div>
        ${old.length ? `<details><summary>${old.length} on the earlier version of the suite, which doesn't compare</summary><div class="tablewrap">${table(best(old), "gauntlet")}</div></details>` : ""}</section>` : ""}
      <details class="card" id="e-rooms"><summary><b>Room suites</b> <span class="muted">single rooms at full health: a regression check, not a measure of progress</span></summary><div class="body"></div></details>
      <details class="card" id="e-rec"><summary><b>Other recordings</b> <span class="muted">demos, takeovers, agent sessions and logs without results</span></summary><div class="body"></div></details>
      <details class="card archived" id="e-arch" hidden></details>
      <div class="cmpbar" id="e-cmp" hidden></div>`;
    chart(); bar();
    el.querySelector("#e-rooms").addEventListener("toggle", rooms, { once: true });
    el.querySelector("#e-rec").addEventListener("toggle", recordings, { once: true });
  }

  function chart() {
    const all = G.filter(g => g.eval === ev), on = [...lines.keys()].map(id => all.find(g => g.id === id)).filter(Boolean);
    reachChart(el.querySelector("#e-reach"), { title: "Share of runs that reached each stage", xLabel: "stage", groups: on.map(g => ({ name: groupName(g, all), color: slot(g.id), n: g.n, reached: g.reached })) });
  }
  function bar() {
    const host = el.querySelector("#e-cmp"), [a, b] = ["a", "b"].map(k => G.find(g => g.id === cmp[k]));
    if (!host) return;
    host.hidden = !a && !b;
    const mixed = a && b && a.eval !== b.eval;
    host.innerHTML = `<span><b>A</b> ${a ? esc(groupName(a, G)) : '<span class="muted">pick one</span>'}</span><span><b>B</b> ${b ? esc(groupName(b, G)) : '<span class="muted">pick one</span>'}</span>
      ${mixed ? '<span class="badge warn">different evals</span>' : ""}<button class="primary" id="e-go" ${a && b && !mixed ? "" : "disabled"}>Compare</button><button class="link" id="e-clear">Clear</button>`;
    el.querySelectorAll("[data-cmp]").forEach(x => { const on = cmp[x.dataset.cmp] === x.closest("[data-id]")?.dataset.id; x.classList.toggle("on", on); x.setAttribute("aria-pressed", on); });
  }

  async function rooms() {
    const host = el.querySelector("#e-rooms .body"), gs = G.filter(g => g.kind === "rooms" && g.n);
    const suites = [...new Set(gs.map(g => g.eval))].sort((a, b) => (b === "rooms-wide") - (a === "rooms-wide") || a.localeCompare(b));
    host.innerHTML = suites.map(s => { const xs = gs.filter(g => g.eval === s), vals = xs.flatMap(g => [g.main, ...(g.ci || [])]); return `<h3>${esc(s)}</h3><div class="tablewrap tall"><table><thead><tr><th>bot</th><th class="num">rooms</th><th class="num">cleared</th><th class="num">bosses</th><th class="num">hits per room</th><th>95% interval</th><th>last played</th><th>code</th><th>compare</th></tr></thead><tbody>
      ${xs.map(g => `<tr class="clickable" data-id="${esc(g.id)}"><td><a href="#evals?id=${q(g.id)}">${esc(g.fighter)}</a>${playing(g)}</td><td class="num">${g.n}</td><td class="num">${pct(g.cleared / g.n)}</td><td class="num">${g.boss_n ? `${g.boss_cleared}/${g.boss_n}` : "–"}</td><td class="num"><b>${num(g.main)}</b></td><td>${rangeCell(g.main, g.ci, [0, Math.max(...vals)])}</td><td>${esc(g.last)}</td>${code(g)}${ab(g)}</tr>`).join("")}</tbody></table></div>`; }).join("")
      + `<details id="e-matrix"><summary>Challenge by challenge</summary><div class="body"></div></details>`;
    host.querySelector("#e-matrix").addEventListener("toggle", matrix, { once: true });
  }

  async function matrix() {
    const host = el.querySelector("#e-matrix .body");
    host.innerHTML = '<p class="muted">Loading…</p>';
    const d = await api("/api/rooms"), seq = r => `var(--seq-${Math.min(4, Math.round(r * 4))})`;
    const suites = Object.keys(d).sort((a, b) => (b === "rooms-wide") - (a === "rooms-wide"));
    const one = s => {
      const fs = d[s].fighters.slice(-6);          // the newest; a wider table can't be read
      return `<p class="muted small">Cleared of played, the ${fs.length} newest bots. Darker blue: cleared more often. Hover for hits.</p><div class="tablewrap tall"><table><thead><tr><th>challenge</th><th>room</th><th></th>${fs.map(f => `<th class="num">${esc(f)}</th>`).join("")}</tr></thead><tbody>
        ${d[s].rows.map(r => `<tr><td class="mono">${esc(r.id)}</td><td class="mono small">${esc(r.room || "")}</td><td>${r.boss ? "boss" : ""}</td>${fs.map(f => { const c = r.cells[f]; if (!c) return "<td></td>"; const k = c.k / c.n; return `<td class="heat" style="background:${seq(k)};color:${k >= 0.6 ? "var(--seq-ink)" : "inherit"}" title="${esc(f)}: ${(c.hits / c.n).toFixed(1)} hits per attempt">${c.k}/${c.n}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
    };
    host.innerHTML = `<select aria-label="Suite">${suites.map(s => `<option>${esc(s)}</option>`).join("")}</select><div></div>`;
    const sel = host.querySelector("select"), out = host.querySelector("div");
    sel.onchange = () => { out.innerHTML = one(sel.value); };
    if (suites.length) sel.onchange();
  }

  // ---------------------------------------------------------------- one eval
  const callText = { smoke: "hits per room", gauntlet: "rooms of 8", endless: "mean stage", strategy: "mean stage" };

  async function group(id, me) {
    el.innerHTML = '<p class="muted">Loading…</p>';
    let d;
    try { d = await api(`/api/group?id=${q(id)}`); }
    catch (e) { if (me === seen) el.innerHTML = `<p>${esc(e.message)}. <a href="#evals">All evals</a></p>`; return; }
    if (me !== seen) return;
    const full = d.kind === "floors", gaunt = d.kind === "gauntlet";
    const rivals = G.filter(g => g.eval === d.eval && g.id !== d.id && g.n && !g.old_suite === !d.old_suite);
    const head = full ? [tile("runs", d.n), tile("mean stage", num(d.main), d.ci ? `95% interval ${num(d.ci[0])} to ${num(d.ci[1])}` : ""), tile("reached stage 4", pct((d.reached[4] || 0) / d.n)), tile("reached stage 6", pct((d.reached[6] || 0) / d.n)), tile("furthest", d.best), ...(d.wins != null ? [tile("won", d.wins)] : []), tile("stuck", d.stuck), tile("rooms per run", num(d.rooms_per_run, 0))]
      : gaunt ? [tile("gauntlets", d.n), tile("rooms cleared of 8", num(d.main)), tile("finished", pct(d.finished)), tile("half hearts lost per room", num(d.lost_per_room))]
        : [tile("rooms", d.n), tile("cleared", pct(d.cleared / d.n)), tile("hits per room", num(d.main)), tile("bosses", d.boss_n ? `${d.boss_cleared}/${d.boss_n}` : "–")];
    el.innerHTML = `
      <p class="crumb"><a href="#evals">Evals</a> / ${esc(evalTitle(d.eval))}</p>
      <div class="page-head"><h1>${esc(d.fighter)}${d.layer ? " with the strategy layer" : ""}</h1>
        <p>${esc(evalTitle(d.eval))}, ${esc(d.first)}${d.last !== d.first ? ` to ${esc(d.last)}` : ""}, ${d.hours} h of play on code <code>${esc(d.commit || "not recorded")}</code>.${playing(d)}</p></div>
      <div class="tiles">${head.join("")}</div>
      ${rivals.length ? `<div class="toolbar"><label for="g-rival">Compare with</label><select id="g-rival">${rivals.map(g => `<option value="${esc(g.id)}">${esc(groupName(g, G))} · ${g.n} ${g.unit} · ${num(g.main)}</option>`).join("")}</select><button class="primary" id="g-cmp">Compare</button></div>` : ""}
      <div class="${full || gaunt ? "grid2" : ""}">${full || gaunt ? '<div id="g-reach"></div>' : ""}<div class="card" id="g-checks"><h2>Checks for ${esc(d.fighter)}</h2><p class="muted">Loading…</p></div></div>
      ${full ? '<div class="card" id="g-why"></div>' : ""}
      <div class="card"><h2>Look closer at this eval</h2><p class="muted">Each opens as a command with these results filled in.</p><div class="tools">${(ANALYSES[d.kind] || []).map(a => `<button data-tool="${a.id}"><b>${esc(a.title)}</b><span>${esc(a.desc)}</span></button>`).join("")}</div></div>
      <div class="card"><h2>${full ? "Runs" : "Rooms"}</h2>${runs(d)}</div>
      <div class="card"><h2>Logged sessions</h2>${d.sessions.length ? `<ul class="plain">${d.sessions.map(s => `<li><a href="#evals?session=${q(s)}"><code>${esc(s)}</code></a> <a class="small" href="#replay?path=${q(s)}">replay</a></li>`).join("")}</ul><p class="muted small">Results: ${d.paths.map(p => `<code>${esc(p)}</code>`).join(", ")}</p>` : '<p class="muted">This eval was played without a log.</p>'}</div>`;
    if (full || gaunt) reachChart(el.querySelector("#g-reach"), { title: full ? "Share of runs that reached each stage" : "Share of gauntlets that cleared this many rooms", xLabel: full ? "stage" : "rooms cleared", groups: [{ name: d.fighter, color: "var(--s1)", n: d.n, reached: d.reached }], last: gaunt ? 8 : undefined });
    if (full) whyPanel(el.querySelector("#g-why"), { a: d.id, names: [groupName(d, G)], colors: ["var(--s1)"], unreadMb: d.unread_mb });
    if (rivals.length) el.querySelector("#g-cmp").onclick = () => go("compare", { a: el.querySelector("#g-rival").value, b: d.id });
    el.querySelectorAll("[data-tool]").forEach(b => { b.onclick = () => {
      const about = ANALYSES[d.kind].find(a => a.id === b.dataset.tool).about;
      const have = about.takes === "evals" ? d.paths : d.sessions;
      if (!have.length) { toast("this eval has no log", true); return; }
      runPreset(b.dataset.tool, { [about.param]: about.takes === "session" ? have[have.length - 1] : have });
    }; });
    checks(el.querySelector("#g-checks"), d.fighter);
  }

  function runs(d) {
    const full = d.kind === "floors", watch = r => r.session ? `<button class="link" data-watch="${esc(r.path)}" data-row="${r.row}">Watch</button>` : "";
    const rows = full ? d.rows.slice().sort((a, b) => b.stage_reached - a.stage_reached) : d.rows;
    return `<div class="tablewrap tall"><table><thead><tr>${full ? '<th>seed</th><th>ended</th><th class="num">stage</th><th class="num">rooms</th><th class="num">hits</th><th class="num">half hearts lost</th><th class="num">minutes</th>' : '<th>room</th><th></th><th>ended</th><th class="num">hits</th><th class="num">half hearts lost</th>'}<th></th></tr></thead><tbody>
      ${rows.map(r => `<tr>${full ? `<td class="mono">${esc(r.seed)}</td><td>${esc(r.outcome === "success" ? "won" : r.outcome)}</td><td class="num"><b>${r.stage_reached}</b></td><td class="num">${r.rooms_entered ?? "–"}</td><td class="num">${r.hits_total ?? "–"}</td><td class="num">${num(r.half_hearts_lost, 0)}</td><td class="num">${num((r.wall_s || 0) / 60, 0)}</td>`
        : `<td class="mono">${esc(r.challenge)} <span class="muted">${esc(r.goto || "")}</span></td><td>${r.boss ? "boss" : ""}</td><td>${esc(r.outcome === "success" ? "cleared" : r.outcome)}</td><td class="num">${r.hits_total ?? "–"}</td><td class="num">${num(r.half_hearts_lost, 0)}</td>`}<td>${watch(r)}</td></tr>`).join("")}</tbody></table></div>`;
  }

  // What this bot has been through, and a button for what it hasn't.
  async function checks(host, fighter) {
    let c;
    try { c = await api(`/api/checks?fighter=${q(fighter)}`); } catch (e) { host.innerHTML = `<h2>Checks</h2><p>${esc(e.message)}</p>`; return; }
    const span = m => m < 90 ? `${Math.round(m)} min` : `${(m / 60).toFixed(0)} h`;
    const row = p => {
      const job = p.jobs[0], cur = p.done.filter(x => x.current), old = p.done.filter(x => !x.current);
      const res = x => `<a href="#evals?id=${q(x.id)}">${num(x.main)}</a> <span class="muted">${callText[p.id] || ""}, ${x.n} ${esc(x.unit)}${x.current ? "" : ", older code"}</span>`;
      const state = [...cur, ...old].slice(0, 2).map(res).join("<br>") || '<span class="muted">not played</span>';
      const act = job ? `<span class="badge accent">${job.status === "running" ? "playing" : "queued"}, ${job.done} of ${job.units}</span>`
        : c.policy ? `<button class="small" data-queue="${esc(p.id)}">${p.done.length ? "Play again" : "Add to queue"} <span class="muted">${span(p.minutes)}</span></button>` : "";
      return `<tr><td class="wrap" title="${esc(p.question)}"><b>${esc(p.title)}</b></td><td class="wrap">${state}</td><td>${act}</td></tr>`;
    };
    const r = c.sim.rooms, s = c.sim.sequences;
    const sim = (title, x, t, seq) => `<tr><td class="wrap"><b>${title}</b></td><td class="wrap">${x ? `${t} <span class="muted">${esc(x.when)}</span>` : '<span class="muted">not played</span>'}</td><td>${c.policy ? `<button class="small" data-sim="${seq}">Open command</button>` : ""}</td></tr>`;
    host.innerHTML = `<h2>Checks for ${esc(fighter)}</h2>${c.policy ? "" : '<p class="muted">No policy file for this bot, so nothing more can be played with it.</p>'}
      <table><tbody>${c.protocols.map(row).join("")}
        ${c.policy || r || s ? sim("Sim, single rooms", r, r && `${pct(r.clear_rate)} cleared, ${num(r.hits_per_room)} hits per room`, 0) + sim("Sim, 8 rooms on one health bar", s, s && `${num(s.rooms_cleared)} rooms cleared`, 8) : ""}</tbody></table>
      ${c.policy ? '<p class="muted small">The queue plays the latest release of the bot and judges the result itself. "Older code": the bot changed too much since for the numbers to compare.</p>' : ""}`;
    host.querySelectorAll("[data-queue]").forEach(b => { b.onclick = async () => {
      b.disabled = true;
      try { const x = await post("/api/queue/add", { what: b.dataset.queue, policy: c.policy, options: c.options }); toast(`added ${x.added.length} job${x.added.length === 1 ? "" : "s"} to the queue`); checks(host, fighter); }
      catch (e) { toast(e.message, true); b.disabled = false; }
    }; });
    host.querySelectorAll("[data-sim]").forEach(b => { b.onclick = () => runPreset("sim_eval", { policies: c.policy, ...(+b.dataset.sim ? { sequence: +b.dataset.sim } : {}) }); });
  }

  // A bot by name (from its training run): its newest full eval, or only its checks.
  function fighterPage(name) {
    const mine = G.filter(g => g.fighter === name && g.n);
    el.innerHTML = `<p class="crumb"><a href="#evals">Evals</a></p><div class="page-head"><h1>${esc(name)}</h1><p><a href="#training?run=${q(name)}">Its training run</a></p></div>
      <div class="grid2"><div class="card"><h2>Results</h2>${mine.length ? `<table><tbody>${mine.map(g => `<tr><td><a href="#evals?id=${q(g.id)}">${esc(evalTitle(g.eval))}</a>${g.layer ? ' <span class="badge">strategy layer</span>' : ""}${playing(g)}</td><td class="num">${num(g.main)}</td><td class="muted">${g.n} ${g.unit}</td><td class="muted">${esc(g.last)}</td></tr>`).join("")}</tbody></table>` : '<p class="muted">Not played in the game yet.</p>'}</div><div class="card" id="g-checks"></div></div>`;
    checks(el.querySelector("#g-checks"), name);
  }

  // ---------------------------------------------------------------- recordings
  async function sessions(fresh = false) {
    if (!SESS || fresh) {
      const r = await api("/api/sessions");
      SESS = r.sessions.map(s => ({ ...s, stale: s.schema != null && s.schema !== r.schema_version }));
    }
    return SESS;
  }

  async function recordings() {
    const host = el.querySelector("#e-rec .body");
    host.innerHTML = '<p class="muted">Loading…</p>';
    const [all, arch] = await Promise.all([sessions(true), api("/api/archived")]);
    const rows = all.filter(s => !s.has_results), missing = rows.filter(s => !s.summary);
    host.innerHTML = `${missing.length ? `<div class="toolbar"><button id="r-analyze">Analyze ${missing.length} unread</button><span class="muted small" id="r-note"></span></div>` : ""}
      <div class="tablewrap tall"><table><thead><tr><th>when</th><th>kind</th><th>session</th><th>played by</th><th class="num">minutes</th><th class="num">rooms</th><th class="num">hits per room</th><th class="num">fps</th><th class="num">MB</th><th></th></tr></thead><tbody>
      ${rows.map(s => { const m = s.summary; return `<tr class="clickable" data-session="${esc(s.path)}"><td>${esc(s.when)}</td><td>${esc(s.kind)}</td><td class="mono">${esc(s.name)}</td><td>${m ? playerChips(m.players) : '<span class="muted">not analyzed</span>'}</td><td class="num">${m ? m.minutes : "–"}</td><td class="num">${m ? m.rooms : "–"}</td><td class="num">${m ? num(m.hits_per_room) : "–"}</td>
        <td class="num">${m?.fps != null ? (m.fps < 27 ? `<span class="badge bad">${m.fps}</span>` : m.fps) : "–"}</td><td class="num">${s.size_mb}</td><td>${s.stale ? `<button class="small" data-re="${esc(s.path)}">Re-encode (v${s.schema})</button>` : `<a href="#replay?path=${q(s.path)}">replay</a>`}</td></tr>`; }).join("")}</tbody></table></div>`;
    archivedSection(el.querySelector("#e-arch"), "Archived sessions", arch.sessions, '<th>when</th><th>kind</th><th>session</th><th class="num">MB</th>',
      s => `data-session="${esc(s.path)}"`, s => `<td>${esc(s.when)}</td><td>${esc(s.kind)}</td><td class="mono">${esc(s.name)}</td><td class="num">${s.size_mb}</td>`);
    if (missing.length) host.querySelector("#r-analyze").onclick = async e => {
      e.target.disabled = true;
      for (const [k, s] of missing.entries()) {
        const note = host.querySelector("#r-note");
        if (!note) return;                        // the page has moved on
        note.textContent = `reading ${k + 1} of ${missing.length}: ${s.name}`;
        try { await api(`/api/session/analysis?path=${q(s.path)}`); } catch (x) { toast(`${s.name}: ${x.message}`, true); }
      }
      if (host.isConnected) recordings();
    };
  }

  async function session(path, me) {
    el.innerHTML = `<p class="crumb"><a href="#evals">Evals</a> / session</p><p class="muted">Reading ${esc(path)}: one pass over its log, kept for next time.</p>`;
    let a;
    try { a = await api(`/api/session/analysis?path=${q(path)}`); }
    catch (e) { if (me === seen) el.innerHTML = `<p class="crumb"><a href="#evals">Evals</a> / session</p><p>${esc(e.message)}</p>`; return; }
    if (me !== seen) return;
    const played = a.episodes.filter(e => e.stage > 0);     // the rest are restarts between runs
    const s = a.summary, old = isArchived(path), at = (i, t) => old ? "" : `<a href="#replay?path=${q(path)}&step=${i}">${t}</a>`;
    el.innerHTML = `<p class="crumb"><a href="#evals">Evals</a> / session</p>
      <div class="page-head"><h1 class="path">${esc(path)}</h1><p>${playerChips(s.players)}${s.setup_steps ? ` <span class="muted" title="steps the eval drove itself: restart, seed, between runs">+ ${s.setup_steps} setup steps</span>` : ""}${old ? ' <span class="badge warn">archived: older schema, so no replay</span>' : ""}</p></div>
      <div class="toolbar">${old ? "" : `<a class="btn primary" href="#replay?path=${q(path)}">Open replay</a>`}<button id="sd-refresh">Read it again</button></div>
      <div class="tiles">${tile("minutes", s.minutes)}${tile("runs", played.length)}${tile("deaths", s.deaths)}${tile("rooms", s.rooms)}${tile("hits", s.hits)}${tile("hits per room", num(s.hits_per_room))}${tile("furthest stage", s.max_stage)}${tile("mean fps", s.fps ?? "–")}${tile("mod", s.mod)}</div>
      <div class="grid3"><div id="sd-mode"></div><div id="sd-src"></div><div id="sd-room"></div></div>
      <div class="grid2"><div id="sd-fps"></div><div id="sd-lua"></div></div>
      <div class="grid2"><div class="card"><h2>Hits</h2><div class="tablewrap tall"><table><thead><tr><th>run</th><th>room</th><th>doing</th><th>class</th><th>source</th><th class="num">hearts</th><th></th></tr></thead><tbody>
          ${a.hits.map(h => `<tr><td>${h.ep}</td><td>${esc(h.room)}</td><td>${esc(h.mode)}</td><td>${esc(h.class)}</td><td class="mono">${esc(h.src)}</td><td class="num">${h.hearts ?? ""}</td><td>${at(h.i, "watch")}</td></tr>`).join("") || '<tr><td class="muted" colspan="7">no hits</td></tr>'}</tbody></table></div></div>
        <div class="card"><h2>Runs</h2><div class="tablewrap tall"><table><thead><tr><th>#</th><th>seed</th><th>ended</th><th class="num">stage</th><th></th></tr></thead><tbody>
          ${played.map(e => `<tr><td>${e.ep}</td><td class="mono">${esc(e.seed)}</td><td>${esc(e.end)}</td><td class="num">${e.stage}</td><td>${at(e.start, "watch")}</td></tr>`).join("")}</tbody></table></div>
          <h3>Longest stays in a room</h3><div class="tablewrap"><table><thead><tr><th>run</th><th>room</th><th>type</th><th class="num">steps</th><th class="num">hits</th><th></th></tr></thead><tbody>
          ${a.visits.map(v => `<tr><td>${v.ep}</td><td>${v.room}</td><td>${esc(v.type)}</td><td class="num">${v.steps}</td><td class="num">${v.hits}</td><td>${at(v.start, "watch")}</td></tr>`).join("")}</tbody></table></div></div></div>`;
    const items = o => Object.entries(o).map(([label, value]) => ({ label, value })), $ = x => el.querySelector(x);
    hbars($("#sd-mode"), { title: "Hits by what he was doing", items: items(a.hits_by.mode) });
    hbars($("#sd-src"), { title: "Hits by source", items: items(a.hits_by.source) });
    hbars($("#sd-room"), { title: "Hits by room type", items: items(a.hits_by.room) });
    lineChart($("#sd-fps"), { title: "Game speed (fps; 30 is full speed)", xLabel: "minute", series: [{ name: "fps", color: "var(--s1)", points: a.perf.map(r => [r.t, r.fps == null ? null : +r.fps.toFixed(1)]) }] });
    lineChart($("#sd-lua"), { title: "Mod's Lua cost per step (ms)", xLabel: "minute", yMin: 0, series: [{ name: "lua ms", color: "var(--s1)", points: a.perf.filter(r => r.lua_ms != null).map(r => [r.t, +r.lua_ms.toFixed(2)]) }] });
    $("#sd-refresh").onclick = async () => { await api(`/api/session/analysis?path=${q(path)}&refresh=true`); go("evals", { session: path }); };
  }

  // ---------------------------------------------------------------- events, routing
  el.addEventListener("click", async e => {
    const t = e.target, row = t.closest("tr[data-id]");
    if (t.closest("[data-cmp]")) { const k = t.closest("[data-cmp]").dataset.cmp; cmp[k] = cmp[k] === row.dataset.id ? null : row.dataset.id; bar(); return; }
    if (t.closest(".tick")) { if (t.matches("[data-line]")) { if (draw(row.dataset.id)) list(); else t.checked = false; } return; }
    if (t.id === "e-go") return go("compare", { a: cmp.a, b: cmp.b });
    if (t.id === "e-clear") { cmp.a = cmp.b = null; return bar(); }
    if (t.id === "e-small") { small = !small; return list(); }
    if (t.closest("[data-ev]")) { ev = t.closest("[data-ev]").dataset.ev; localStorage.setItem("tboi.fullEval", ev); lines.clear(); return list(); }
    if (t.closest("[data-re]")) return onReencode(t.closest("[data-re]").dataset.re);
    const w = t.closest("[data-watch]");
    if (w) {
      w.textContent = "Finding it…"; w.disabled = true;
      try { const m = await api(`/api/group/moment?path=${q(w.dataset.watch)}&row=${w.dataset.row}`); go("replay", { path: m.session, step: m.step }); }
      catch (x) { toast(x.message, true); }
      w.textContent = "Watch"; w.disabled = false; return;
    }
    if (t.closest("a, button, input, summary")) return;
    if (row) return go("evals", { id: row.dataset.id });
    const s = t.closest("tr[data-session]");
    if (s) go("evals", { session: s.dataset.session });
  });

  async function show(params) {
    const me = ++seen;
    if (params.get("session")) return session(params.get("session"), me);
    if (!G.length) el.innerHTML = '<p class="muted">Loading…</p>';
    const r = await api("/api/groups");
    if (me !== seen) return;
    G = r.groups; ANALYSES = r.analyses;
    let id = params.get("id");
    const path = params.get("path");             // a results folder: links from jobs
    if (path) id = G.find(g => g.paths.some(p => p === path || p.startsWith(path)))?.id;
    if (id) return group(id, me);
    if (params.get("fighter")) return fighterPage(params.get("fighter"));
    list();
  }
  return { show, sessions };
}
