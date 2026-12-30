// The Queue page: who has the game, what's being measured, what comes next, and the verdicts.
// Everything comes from GET /api/queue (eval/evalq.py `overview`), the numbers of unfinished jobs
// from GET /api/queue/live (ui/groups.py `live`); the runner is its own process.
import { esc } from "./md.js";
import { num, pct, q, tile } from "./util.js";

const HOW = { better: ["good", "better"], worse: ["bad", "worse"], unclear: ["", "no clear difference"], none: ["warn", "no verdict"] };
// The trial and the sim comparison only decide whether a candidate goes on.
const GATE = { trial: { worse: "found a problem", unclear: "passed" }, sim: { worse: "worse in the sim", unclear: "good enough to go on" } };
const span = m => m < 1 ? "under a minute" : m < 90 ? `${Math.round(m)} min` : `${(m / 60).toFixed(1)} h`;
const clock = t => {
  const d = new Date(t * 1000), days = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 864e5);
  const hm = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  return days === 0 ? hm : days === 1 ? `tomorrow ${hm}` : `${d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })} ${hm}`;
};
const signed = (v, n) => v == null ? "–" : (v > 0 ? "+" : "") + v.toFixed(n);

export function createQueue(el, { api, post, toast, policies }) {
  let data = null, live = {}, active = false, picked = "candidate", warned = "";
  const open = new Set();                    // verdicts unfolded by hand
  el.innerHTML = `
    <div id="q-news" class="card" style="margin-bottom:14px" hidden></div>
    <div id="q-now" class="card"></div>
    <div class="row" style="margin-top:14px">
      <div class="grow stack">
        <div class="card"><h2>Waiting</h2><div id="q-wait"></div></div>
        <div class="card"><h2>Verdicts</h2><div id="q-done"></div></div>
      </div>
      <div class="card" style="width:340px;flex:0 0 340px">
        <h2>Add an eval</h2>
        <label class="q-field">What<select id="q-what"></select></label>
        <div id="q-about" class="small"></div>
        <label class="q-field">Policy<input id="q-policy" list="q-policies" placeholder="runs/<run>/best.npz" autocomplete="off"></label>
        <datalist id="q-policies"></datalist>
        <label class="q-check"><input type="checkbox" id="q-beams"> step off charging beams (--beams)</label>
        <button class="primary" id="q-add">Add to the queue</button>
        <p class="muted small" style="margin:10px 0 0">It plays the latest release of the bot (the last commit if there is none), not edits made since. Sizes and rules are in eval/protocols.toml.</p>
      </div>
    </div>`;
  const $ = s => el.querySelector(s);

  async function act(path, body, said) {
    try { const r = await post("/api/queue/" + path, body || {}); if (said) toast(typeof said === "function" ? said(r) : said); }
    catch (e) { toast(e.message, true); }
    await refresh();
  }

  function now() {
    const off = !data.runner.alive;
    // Games 2 to 4 only show once they're open. A line says how to open the second.
    const shown = off ? data.games.slice(0, 1) : data.games.filter(g => g.game === 1 || (g.runner.alive && g.runner.state !== "closed"));
    const needs = off ? [] : shown.map(g => g.runner.needs_you).filter(Boolean);
    $("#q-now").classList.toggle("q-need", needs.length > 0);
    $("#q-now").innerHTML = shown.map(g => one(g, shown.length > 1)).join('<hr class="q-line">')
      + (off || shown.length > 1 ? "" : `<p class="muted small" style="margin:12px 0 0">Two evals at once: run "Open the game" on the Run page while game 1 is open, choose save slot ${data.games[1].slot} and start a run. It takes the next job by itself (docs/several-games.md).</p>`);
    document.title = (needs.length ? "(!) " : "") + "Isaac Agent dashboard";
    const need = needs.join(" ");
    if (need && need !== warned && window.Notification?.permission === "granted") new Notification("The eval queue needs you", { body: need });
    warned = need;
  }

  // What the queue did by itself or leaves to the user, the default fighter and the bot's release.
  function news() {
    const n = data.news || [], r = data.release || {}, g = data.gpu || {}, box = $("#q-news");
    const line = x => `<div class="${x.decide ? "q-alert" : "small"}"><span class="muted small">${clock(x.time)}</span> ${x.decide ? "<b>Yours to decide.</b> " : ""}${esc(x.text)}</div>`;
    const train = g.alive && g.state && g.state !== "idle" ? `<div><b>GPU:</b> ${esc([g.job, g.status].filter(Boolean).join(", "))}</div>` : "";
    const late = n.slice(0, -3).reverse();
    box.hidden = false;
    box.innerHTML = `<div>Default fighter <b>${esc(data.against?.[0] ?? "–")}</b>${data.against?.length > 1 ? `, compared with ${esc(data.against.slice(1).join(" and "))}` : ""}.
      ${r.last ? `Bot release <span class="mono">${esc(r.last)}</span>` : "No bot release yet"}, ${r.changes ?? 0} change${r.changes === 1 ? "" : "s"} since.
      ${r.due ? `<span class="badge warn">release due</span> <span class="muted small">python -m eval.evalq cut</span>` : ""}</div>${train}
      ${n.slice(-3).reverse().map(line).join("")}
      ${late.length ? `<details class="small" data-open="news" ${open.has("news") ? "open" : ""}><summary>Earlier</summary>${late.map(line).join("")}</details>` : ""}`;
  }

  const range = d => d.ci ? `95% interval ${num(d.ci[0])} to ${num(d.ci[1])}` : "";
  const ended = r => r.outcome === "success" ? "cleared" : r.outcome;

  // A job's numbers so far; `now` is the run in progress, which isn't counted in them.
  function stats(job) {
    const d = live[job.id];
    if (!d) return "";
    const full = d.kind === "floors", n = d.now || {}, key = "latest" + job.id;
    const playing = [n.what && `${full ? "Seed" : n.boss ? "Boss room" : "Room"} <span class="mono">${esc(n.what)}</span>`, n.stage != null && `stage ${n.stage}`,
      n.health != null && `${n.health / 2} heart${n.health === 2 ? "" : "s"}`, n.hits != null && `${n.hits} hit${n.hits === 1 ? "" : "s"} taken`, n.doing && esc(n.doing), n.fps != null && `${n.fps.toFixed(0)} fps`].filter(Boolean).join(", ");
    const tiles = !d.n ? "" : (full ? [tile("mean stage", num(d.main), range(d)), tile("furthest", d.best), tile("reached stage 4", pct((d.reached[4] || 0) / d.n)), tile("reached stage 6", pct((d.reached[6] || 0) / d.n)),
      ...(d.wins != null ? [tile("won", d.wins)] : []), tile("stuck", d.stuck), tile("rooms per run", num(d.rooms_per_run, 0)), tile("lost per 10 rooms", num(d.lost_per_10, 1), "half hearts")]
      : d.kind === "gauntlet" ? [tile("rooms cleared of 8", num(d.main), range(d)), tile("finished", pct(d.finished)), tile("lost per room", num(d.lost_per_room), "half hearts")]
        : [tile("hits per room", num(d.main), range(d)), tile("cleared", pct(d.cleared / d.n)), tile("bosses", d.boss_n ? `${d.boss_cleared}/${d.boss_n}` : "–")]).join("");
    const rows = d.latest.map(r => `<tr><td class="mono">${esc(r.seed)}${r.boss ? " boss" : ""}</td><td>${esc(full && r.outcome === "success" ? "won" : ended(r))}</td>${full ? `<td class="num">${r.stage_reached}</td><td class="num">${r.rooms_entered ?? "–"}</td>` : ""}
      <td class="num">${r.hits_total ?? "–"}</td><td class="num">${num(r.half_hearts_lost, 0)}</td><td class="num">${num(r.wall_s / 60, 1)}</td></tr>`).join("");
    return `<div class="q-stats">${playing ? `<div><b>Now:</b> ${playing}</div>` : ""}
      ${tiles ? `<div class="tiles">${tiles}</div>` : `<div class="muted small">Numbers come with the first finished ${full ? "run" : d.kind === "gauntlet" ? "gauntlet" : "room"}.</div>`}
      <div class="small">${d.layer == null ? "" : `<span class="badge">strategy layer ${d.layer ? "on" : "off"}</span> `}${d.n ? `<span class="muted">From ${d.n} finished ${esc(d.n === 1 ? d.unit.replace(/s$/, "") : d.unit)}${d.n < 10 ? ", too few to say much" : ""}.</span> ` : ""}${d.group ? `<a href="#evals?id=${q(d.group)}">All runs and comparisons</a>` : ""}</div>
      ${rows ? `<details class="small" data-open="${esc(key)}" ${open.has(key) ? "open" : ""}><summary>Latest ${full ? "runs" : "rooms"}</summary><div class="tablewrap"><table><thead><tr><th>${full ? "seed" : "room"}</th><th>ended</th>${full ? '<th class="num">stage</th><th class="num">rooms</th>' : ""}<th class="num">hits</th><th class="num">half hearts lost</th><th class="num">minutes</th></tr></thead><tbody>${rows}</tbody></table></div></details>` : ""}</div>`;
  }

  function one({ game, runner: r, settings: s, slot }, many) {
    const jobs = data.jobs, job = jobs.find(j => j.status === "running" && !j.lane && (j.game || 1) === game);
    const off = !data.runner.alive, at = many ? ` data-game="${game}"` : "", tail = "tail" + game;
    let head, sub = "", buttons = "";
    if (off) {
      head = "The queue is off";
      sub = "Nothing plays until its runner starts. It keeps going when you close this page.";
      buttons = `<button class="primary" data-do="start">Start the queue</button>`;
    } else if (r.state === "playing" && job) {
      const share = Math.min(100, 100 * job.done / job.units);
      head = `${esc(job.title)}: ${esc(job.name)}`;
      sub = `<div class="q-bar" role="progressbar" aria-valuenow="${job.done}" aria-valuemax="${job.units}"><i style="width:${share}%"></i></div>
        ${job.done} of ${job.units} ${esc(job.unit)}. About ${span(job.minutes_left)} left, done around ${clock(job.eta)}.`;
      buttons = s.paused
        ? `<span class="muted">${s.give === "now" ? "Stopping…" : "Stopping after this run…"}</span>${s.give === "now" ? "" : `<button data-do="now"${at}>Stop now</button>`}<button data-do="resume"${at}>Keep going</button>`
        : `<button data-do="give"${at}>Give me ${many ? `game ${game}` : "the game"} after this run</button><button data-do="now"${at} title="What it has finished is kept; the run in progress is not">Now</button>`;
    } else if (s.paused) {
      head = "The game is yours";
      sub = "Evals go on where they stopped once you hand it back. Leave the game open, in a run.";
      buttons = `<button class="primary" data-do="resume"${at}>Hand ${many ? `game ${game}` : "the game"} back</button>`;
    } else if (r.state === "waiting") {
      head = "Open, but not in a run";
      sub = `Choose save slot ${slot} and start a run. It then takes the next job by itself.`;
    } else if (r.state === "busy") {
      head = "Waiting for the game";
      sub = "Another program is using it. The next eval starts when that ends.";
    } else if (r.state === "judging") {
      head = "Working out the verdict";
      sub = "Reading the logs of the runs takes a minute or two.";
    } else {
      head = "Nothing to play";
      sub = jobs.some(j => j.status === "queued") ? "The jobs below can't start yet." : "Add an eval on the right.";
    }
    const need = !off && r.needs_you;
    return `${need ? `<div class="q-alert"><b>Needs you.</b> ${esc(r.needs_you)}</div>` : ""}
      <div class="q-head"><div class="grow">${many ? `<div class="muted small">Game ${game}, save slot ${slot}</div>` : ""}<h2 style="margin:0 0 4px;font-size:18px">${head}</h2><div>${sub}</div></div><div class="q-buttons">${buttons}</div></div>
      ${r.state === "playing" && job && !off ? stats(job) : ""}
      ${r.state === "playing" && r.tail?.length ? `<details class="small" ${open.has(tail) ? "open" : ""} data-open="${tail}"><summary>Last lines</summary><pre>${esc([...r.tail, r.status].filter(Boolean).join("\n"))}</pre></details>` : ""}`;
  }

  function waiting() {
    const js = data.jobs.filter(j => j.status === "queued");
    $("#q-wait").innerHTML = js.map((j, i) => `
      <div class="q-job"><div class="grow"><b>${esc(j.title)}</b> ${esc(j.name)}
          ${j.hold ? '<span class="badge warn">on hold</span>' : ""}${j.done ? `<span class="badge accent">${j.done} of ${j.units} played</span>` : ""}
          <div class="muted small">${j.blocked ? esc(j.blocked[0].toUpperCase() + j.blocked.slice(1)) + ". " : ""}${span(j.minutes_left)}${j.eta && !j.hold ? `, done around ${clock(j.eta)}` : ""}${j.against.length ? `, against ${esc(j.against.join(" and "))}` : ""}</div>${j.done ? stats(j) : ""}</div>
        <button data-job="${esc(j.id)}" data-do="up" ${i ? "" : "disabled"} aria-label="Play earlier">↑</button>
        <button data-job="${esc(j.id)}" data-do="down" ${i < js.length - 1 ? "" : "disabled"} aria-label="Play later">↓</button>
        <button data-job="${esc(j.id)}" data-do="${j.hold ? "release" : "hold"}">${j.hold ? "Release" : "Hold"}</button>
        <button class="danger" data-job="${esc(j.id)}" data-do="remove">Remove</button></div>`).join("")
      || `<div class="muted">Nothing is waiting.</div>`;
  }

  const lineRow = (l, call) => `<tr><td style="white-space:normal">${esc(l.name)}</td><td>${esc(l.owner || "")}</td>
    <td class="num">${l.base?.toFixed(l.digits) ?? "–"}</td><td class="num">${l.cand?.toFixed(l.digits) ?? "–"}</td>
    <td class="num">${signed(l.diff, l.digits)}</td><td class="num muted">${signed(l.lo, l.digits)} to ${signed(l.hi, l.digits)}</td>
    <td>${call ? `<span class="badge ${HOW[call][0]}">${call}</span>` : ""}</td></tr>`;
  const callOf = l => l.p == null || !l.better || l.p >= 0.05 || !l.diff ? "" : (l.diff > 0) === (l.better > 0) ? "better" : "worse";

  function verdicts() {
    const js = data.jobs.filter(j => ["done", "failed", "skipped"].includes(j.status)).sort((a, b) => (b.ended || 0) - (a.ended || 0));
    $("#q-done").innerHTML = js.map(j => {
      const vs = Object.entries(j.verdicts || {});
      const top = j.status === "done" ? "" : `<span class="badge ${j.status === "failed" ? "bad" : ""}">${j.status}</span>`;
      return `<div class="q-verdict"><div class="q-head"><div class="grow"><b>${esc(j.title)}</b> ${esc(j.name)} ${top}
          <span class="muted small">${j.done} ${esc(j.unit)}${j.ended ? ", " + clock(j.ended) : ""}${j.reason ? ". " + esc(j.reason[0].toUpperCase() + j.reason.slice(1)) : ""}</span></div>
          ${j.status === "done" && j.against.length ? `<button class="link" data-job="${esc(j.id)}" data-do="judge" title="After another baseline has been played">Judge again</button>` : ""}
          <button class="link" data-job="${esc(j.id)}" data-do="remove" title="Its results stay in eval/results">Clear</button></div>
        ${vs.map(([name, v]) => { const k = j.id + name; if (GATE[name]) return `<div class="q-vs"><span class="badge ${v.call === "worse" ? "bad" : "good"}">${GATE[name][v.call] ?? "no verdict"}</span><div>${esc(v.text)}</div></div>`;
          return `<div class="q-vs"><span class="badge ${HOW[v.call][0]}">${HOW[v.call][1]}</span> than ${esc(name)}`.replace(/(no clear difference|no verdict)<\/span> than/, "$1</span> with") + `
          <div>${esc(v.text)}</div>
          ${v.lines.length ? `<details data-open="${esc(k)}" ${open.has(k) ? "open" : ""}><summary class="small">All measures (${esc(v.note)})</summary><div class="tablewrap"><table>
            <thead><tr><th>measure</th><th>whose</th><th class="num">${esc(name)}</th><th class="num">new</th><th class="num">difference</th><th class="num">95% interval</th><th></th></tr></thead>
            <tbody>${v.lines.map(l => lineRow(l, callOf(l))).join("")}</tbody></table></div></details>` : ""}</div>`; }).join("")
          || (j.status === "done" ? `<div class="muted small">${j.against.length ? "No baseline has played this yet." : "Played as the baseline for others."}</div>` : "")}</div>`;
    }).join("") || `<div class="muted">No eval has finished yet.</div>`;
  }

  function form() {
    const sel = $("#q-what");
    if (!sel.options.length) {
      sel.innerHTML = [...data.plans.filter(p => p.id !== "check-release"), ...data.protocols.filter(p => !p.same_as)].map(p => `<option value="${esc(p.id)}">${esc(p.title)}</option>`).join("");
      sel.value = picked;
    }
    const by = Object.fromEntries(data.protocols.map(p => [p.id, p]));
    const plan = data.plans.find(p => p.id === picked);
    const steps = (plan ? plan.steps : [picked]).map(id => by[id]);
    $("#q-about").innerHTML = steps.map(p => `<p><b>${esc(p.title)}</b>, ${p.units} ${esc(p.unit)}, up to ${span(p.minutes)}.<br>${esc(p.question)} <span class="muted">${esc(p.decides)}</span></p>`).join("")
      + (plan ? `<p class="muted">Each step is skipped if the one before came out worse.</p>` : "");
    $("#q-policies").innerHTML = policies().map(p => `<option value="${esc(p)}">`).join("");
  }

  function render() { news(); now(); waiting(); verdicts(); form(); }

  async function refresh() {
    try { data = await api("/api/queue"); } catch { return; }
    if (active) try { live = await api("/api/queue/live"); } catch { live = {}; }     // the page works without
    if (active) render(); else if (data.runner.alive) now();
  }

  el.addEventListener("toggle", e => { const k = e.target.dataset?.open; if (k) e.target.open ? open.add(k) : open.delete(k); }, true);
  $("#q-what").onchange = e => { picked = e.target.value; form(); };
  $("#q-add").onclick = () => {
    if (window.Notification?.permission === "default") Notification.requestPermission();
    act("add", { what: picked, policy: $("#q-policy").value.trim(), options: $("#q-beams").checked ? ["beams"] : [] },
      r => `added ${r.added.length} job${r.added.length === 1 ? "" : "s"}` + (r.uncommitted.length ? `; edits in ${r.uncommitted.length} file(s) aren't committed, so they aren't in it` : ""));
  };
  el.addEventListener("click", e => {
    const b = e.target.closest("button[data-do]");
    if (!b) return;
    const what = b.dataset.do;
    if (b.dataset.job) {
      b.disabled = true;
      act("job", { id: b.dataset.job, do: what });
    } else act("game", { do: what, ...(b.dataset.game ? { game: +b.dataset.game } : {}) });
  });
  setInterval(refresh, 2000);
  return { show() { active = true; refresh(); }, hide() { active = false; }, state: () => data };
}
