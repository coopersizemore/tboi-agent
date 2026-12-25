import { lineChart } from "./charts.js";
import { createCompare } from "./compare.js";
import { createEvals } from "./evals.js";
import { initFighters, isFocused, setFocus } from "./fighters.js";
import { esc, markdown } from "./md.js";
import { createQueue } from "./queue.js";
import { createReplay } from "./replay.js";
import { ago, api, chip, dur, go, num, pct, post, q, runPreset, toast } from "./util.js";

const $ = sel => document.querySelector(sel);

const S = { commands: [], options: {}, jobs: [], job: null, ws: null, cmd: null, tab: null };

// ------------------------------------------------------------------ router
const loaders = {};
let queue = null;
function route() {
  let [tab, query] = (location.hash.slice(1) || "evals").split("?");
  const params = new URLSearchParams(query || "");
  if (tab === "control") tab = "run";                          // old links
  if (tab === "insights") tab = "evals";
  if (tab === "sessions") { tab = "evals"; if (params.get("path")) params.set("session", params.get("path")); params.delete("path"); }
  document.querySelectorAll("#tabs a").forEach(a => a.classList.toggle("active", a.dataset.tab === tab));
  document.querySelectorAll(".tab").forEach(s => s.classList.toggle("active", s.id === "tab-" + tab));
  S.tab = tab;
  replay?.setActive(tab === "replay");
  if (tab !== "queue") queue?.hide();
  (loaders[tab] || (() => {}))(params);
}
window.addEventListener("hashchange", route);
// ------------------------------------------------------------------ run
const control = $("#tab-run");
control.innerHTML = `
  <div class="row">
    <div class="cmdlist card" id="cmdlist"></div>
    <div class="grow stack">
      <div class="card" id="cmdform"><div class="muted">Pick a command on the left.</div></div>
      <div class="row">
        <div class="card" style="width:330px;flex:0 0 330px">
          <div class="toolbar" style="margin:0 0 6px"><b>Jobs</b><span class="muted small" style="margin-left:auto">newest first</span></div>
          <div class="joblist" id="joblist"></div>
        </div>
        <div class="card grow" id="jobview"><div class="muted">Start a command, or pick a job to see its output.</div></div>
      </div>
    </div>
  </div>`;

function renderCmdList() {
  const groups = {};
  S.commands.forEach(c => (groups[c.group] = groups[c.group] || []).push(c));
  $("#cmdlist").innerHTML = Object.entries(groups).map(([g, cs]) =>
    `<h4>${esc(g)}</h4>` + cs.map(c => `<button data-id="${c.id}" class="${S.cmd?.id === c.id ? "sel" : ""}">${esc(c.title)}${c.game ? ' <span class="badge">game</span>' : ""}${c.side === "wsl" ? ' <span class="badge">WSL</span>' : ""}</button>`).join("")).join("");
  $("#cmdlist").onclick = e => { const b = e.target.closest("button[data-id]"); if (b) selectCommand(b.dataset.id); };
}

function field(p, value) {
  const id = "f-" + p.name;
  const opts = p.source ? (S.options[p.source] || []) : (p.choices || []);
  let input;
  if (p.kind === "flag") input = `<input type="checkbox" id="${id}" ${value ? "checked" : ""}>`;
  else if (p.kind === "choice") input = `<select id="${id}">${opts.map(o => `<option ${o == value ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  else if (p.kind === "multi") {
    // Named by what was played (S.options.labels), the folder's name below; what's ticked first.
    const vals = new Set((value || []).map(String)), names = S.options.labels || {};
    const all = [...vals, ...opts.filter(o => !vals.has(o))];
    input = `<div class="pick" id="${id}"><div class="pick-top"><input type="search" placeholder="Filter: fighter, eval, date" aria-label="Filter ${esc(p.name)}"><span class="muted small"></span></div>
      <div class="pick-list">${all.map(o => `<label><input type="checkbox" value="${esc(o)}" ${vals.has(o) ? "checked" : ""}><span>${esc(names[o] || o)}${names[o] ? `<small>${esc(o)}</small>` : ""}</span></label>`).join("") || '<span class="muted small">nothing to choose from</span>'}</div></div>`;
  } else if (p.kind === "lines") input = `<textarea id="${id}" rows="3" placeholder="train.lr=3e-4">${esc(value || "")}</textarea>`;
  else if (p.source) {
    input = `<input id="${id}" list="${id}-dl" value="${esc(value ?? "")}" placeholder="${p.required ? "required" : "(none)"}" style="width:100%">
      <datalist id="${id}-dl">${opts.map(o => `<option value="${esc(o)}">${esc((S.options.labels || {})[o] || "")}</option>`).join("")}</datalist>`;
  } else {
    const t = p.kind === "int" || p.kind === "float" ? "number" : "text";
    input = `<input id="${id}" type="${t}" ${p.kind === "float" ? 'step="any"' : ""} value="${esc(value ?? "")}" placeholder="${p.required ? "required" : ""}" style="width:${t === "number" ? "120px" : "100%"}">`;
  }
  const tag = p.kind === "multi" ? "div" : "label";       // a label can't hold a list of labels
  return `<${tag} class="field"><span>${esc(p.name)}${p.flag ? ` <span class="muted mono">${esc(p.flag)}</span>` : ""}</span><span>${input}</span>${p.help ? `<span class="help">${esc(p.help)}</span>` : ""}</${tag}>`;
}

function formValues() {
  const v = {};
  (S.cmd?.params || []).forEach(p => {
    const e = document.getElementById("f-" + p.name);
    if (!e) return;
    if (p.kind === "flag") v[p.name] = e.checked;
    else if (p.kind === "multi") v[p.name] = [...e.querySelectorAll(".pick-list input:checked")].map(o => o.value);
    else v[p.name] = e.value === "" ? null : e.value;
  });
  return v;
}

function wirePicks() {
  document.querySelectorAll("#fields .pick").forEach(el => {
    const search = el.querySelector("input[type=search]"), rows = [...el.querySelectorAll(".pick-list label")];
    const count = () => { const n = rows.filter(r => r.querySelector("input").checked).length; el.querySelector(".pick-top span").textContent = `${n} of ${rows.length} chosen`; };
    search.oninput = e => {
      e.stopPropagation();
      const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
      rows.forEach(r => { const t = r.textContent.toLowerCase(); r.hidden = !words.every(w => t.includes(w)); });
    };
    el.addEventListener("change", count); count();
  });
}

let previewTimer;
async function selectCommand(id, preset = {}) {
  const c = S.commands.find(x => x.id === id);
  if (!c) return;
  S.cmd = c;
  renderCmdList();
  if (c.params.some(p => p.source)) {
    $("#cmdform").innerHTML = `<h2 style="margin:0">${esc(c.title)}</h2><p class="muted">Loading the lists…</p>`;
    try { S.options = await api("/api/options"); } catch { /* the last ones */ }
    if (S.cmd !== c) return;                      // another command was picked meanwhile
  }
  $("#cmdform").innerHTML = `
    <div class="toolbar" style="margin:0"><h2 style="margin:0">${esc(c.title)}</h2>
      ${c.game ? '<span class="badge">uses the game</span>' : ""}${c.side === "wsl" ? '<span class="badge">runs in WSL2</span>' : ""}</div>
    <p class="muted" style="margin:6px 0 10px">${esc(c.desc)}</p>
    <div id="fields">${c.params.map(p => field(p, preset[p.name] ?? p.default)).join("")}</div>
    <div class="cmdline" id="preview" style="margin-top:10px"></div>
    <div class="toolbar" style="margin:10px 0 0"><button class="primary" id="run">Run</button>
      <span class="muted small">output: ${esc(c.outputs || "–")}</span></div>`;
  const upd = () => { clearTimeout(previewTimer); previewTimer = setTimeout(async () => {
    const r = await post("/api/preview", { command: c.id, values: formValues() });
    $("#preview").innerHTML = r.error ? `<span style="color:var(--bad)">${esc(r.error)}</span>` : esc(r.display);
  }, 120); };
  $("#fields").addEventListener("input", upd);
  $("#fields").addEventListener("change", upd);
  wirePicks(); upd();
  $("#run").onclick = async () => {
    try {
      const job = await post("/api/jobs", { command: c.id, values: formValues() });
      toast(`started ${job.title}`);
      await refreshJobs();
      openJob(job.id);
    } catch (e) { toast(e.message, true); }
  };
}

async function refreshJobs() {
  try { S.jobs = await api("/api/jobs"); } catch { return; }
  $("#joblist").innerHTML = S.jobs.map(j => `
    <div class="job ${S.job === j.id ? "sel" : ""}" data-id="${esc(j.id)}" title="${esc(j.display)}">
      <span class="dot ${j.state}"></span>
      <span><div>${esc(j.title)}</div><div class="muted small mono" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:220px">${esc(j.display.replace(/^python -m /, ""))}</div></span>
      <span class="muted small">${j.state === "running" ? dur(j.started) : ago(j.started)}</span>
    </div>`).join("") || `<div class="muted small">no jobs yet</div>`;
  $("#joblist").onclick = e => { const d = e.target.closest("[data-id]"); if (d) openJob(d.dataset.id); };
  const g = S.jobs.find(j => j.game && (j.state === "running" || j.state === "stopping"));
  const b = $("#gamebadge");
  const q = queue?.state(), playing = q?.runner.alive && q.runner.state === "playing" && q.jobs.find(j => j.status === "running");
  b.hidden = !g && !playing;
  if (!g && playing) {
    b.innerHTML = `${esc(playing.title)}: ${esc(playing.name)} · <span class="badge ${q.runner.needs_you ? "warn" : "good"}">${q.runner.needs_you ? "needs you" : `${playing.done} of ${playing.units}`}</span>`;
    b.onclick = () => go("queue");
  }
  if (g) {
    const cls = { connected: "good", stalled: "warn", waiting: "", disconnected: "warn" }[g.game_state] ?? "";
    b.innerHTML = `${esc(g.title)} · <span class="badge ${cls}">${esc(g.game_state || g.state)}</span>`;
    b.onclick = () => { go("run"); openJob(g.id); };
  }
  if (S.job) {
    const j = S.jobs.find(x => x.id === S.job);
    if (j) updateJobHeader(j);
  }
}

function lineClass(l) {
  if (l.startsWith("> ")) return "in";
  if (l.startsWith("$ ")) return "cmd";
  if (/Traceback|Error|ERROR|STALLED|failed/.test(l)) return "err";
  return "";
}
function appendLines(lines) {
  const con = $("#console");
  if (!con || !lines.length) return;
  const atBottom = con.scrollHeight - con.scrollTop - con.clientHeight < 40;
  const frag = document.createDocumentFragment();
  lines.forEach(l => { const d = document.createElement("div"); const c = lineClass(l); if (c) d.className = c; d.textContent = l; frag.appendChild(d); });
  con.appendChild(frag);
  while (con.childElementCount > 6000) con.firstChild.remove();
  if (atBottom) con.scrollTop = con.scrollHeight;
}

function updateJobHeader(j) {
  const h = $("#jobhead");
  if (!h) return;
  const st = { running: "accent", stopping: "warn", done: "good", failed: "bad", stopped: "warn", lost: "bad" }[j.state] || "";
  const gs = j.game_state ? ` <span class="badge ${{ connected: "good", stalled: "warn", disconnected: "warn" }[j.game_state] || ""}">game: ${esc(j.game_state)}</span>` : "";
  h.innerHTML = `<b>${esc(j.title)}</b> <span class="badge ${st}">${esc(j.state)}${j.returncode != null ? ` (${j.returncode})` : ""}</span>${gs}
    <span class="muted small">${j.ended ? "ran " + dur(j.started, j.ended) : "running " + dur(j.started)}</span>`;
  $("#statusline").textContent = j.status_line || (j.game ? "waiting for the game's status line… (start a run in the game)" : "");
  $("#statusline").hidden = !j.game;
  const live = j.state === "running";
  $("#stdinrow").hidden = !(live && j.stdin);
  $("#stopbtn").hidden = !live;
  $("#outputs").innerHTML = (j.outputs || []).length ? "<b class='small'>Produced:</b> " + j.outputs.map(o => outputLink(o)).join(" ") : "";
}

function outputLink(o) {
  const label = esc(o.path);
  if (o.kind === "session") return `<a href="#replay?path=${q(o.path)}">${label}</a> <a class="small" href="#evals?session=${q(o.path)}">(analysis)</a>`;
  if (o.kind === "eval") return `<a href="#evals?path=${q(o.path)}">${label}</a>`;
  if (o.kind === "run") return `<a href="#training?run=${encodeURIComponent(o.path.split("/").pop())}">${label}</a>`;
  if (o.kind === "dataset") return `<a href="#training">${label}</a>`;
  return `<span class="mono small">${label}</span>`;
}

async function openJob(id) {
  S.job = id;
  if (S.ws) { S.ws.close(); S.ws = null; }
  const meta = S.jobs.find(j => j.id === id) || { id, title: id, display: "", state: "?" };
  const cmd = S.commands.find(c => c.id === meta.command);
  $("#jobview").innerHTML = `
    <div id="jobhead" class="toolbar" style="margin:0 0 6px"></div>
    <div class="cmdline" style="margin-bottom:6px">${esc(meta.display)}</div>
    <div class="statusline" id="statusline" hidden></div>
    <div class="console" id="console" style="margin-top:6px"></div>
    <div id="stdinrow" hidden style="margin-top:8px">
      <div class="quick">${(cmd?.quick || []).map(([l, line]) => `<button data-line="${esc(line)}">${esc(l)}</button>`).join("")}</div>
      <form id="stdinform" class="toolbar" style="margin:6px 0 0"><input id="stdin" placeholder="type a terminal command (mode, task, quit) or a game console command (goto s.boss.1010)" style="flex:1" autocomplete="off"><button>Send</button></form>
    </div>
    <div class="toolbar" style="margin:8px 0 0"><button class="danger" id="stopbtn" hidden>Stop</button>
      <a class="small" href="/api/jobs/${encodeURIComponent(id)}/log" target="_blank">full log</a>
      <button class="small" id="rerun">Edit &amp; re-run</button><span id="outputs" class="small"></span></div>`;
  updateJobHeader(meta);
  refreshJobs();
  const send = async line => { try { await post(`/api/jobs/${encodeURIComponent(id)}/stdin`, { line }); } catch (e) { toast(e.message, true); } };
  $("#stdinrow .quick").onclick = e => { const b = e.target.closest("[data-line]"); if (b) send(b.dataset.line); };
  $("#stdinform").onsubmit = e => { e.preventDefault(); const v = $("#stdin").value.trim(); if (v) { send(v); $("#stdin").value = ""; } };
  $("#stopbtn").onclick = async () => { await post(`/api/jobs/${encodeURIComponent(id)}/stop`, {}); toast("stopping…"); refreshJobs(); };
  $("#rerun").onclick = () => { if (cmd) selectCommand(cmd.id, meta.values || {}); window.scrollTo(0, 0); };
  if (meta.state === "running" || meta.state === "stopping") {
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/jobs/${encodeURIComponent(id)}/stream?from=0`);
    S.ws = ws;
    ws.onmessage = ev => {
      if (S.job !== id) return;
      const m = JSON.parse(ev.data);
      appendLines(m.lines);
      updateJobHeader(m.meta);
      if (m.meta.state !== "running" && m.meta.state !== "stopping") refreshJobs();
    };
    // The stream ends when the job does (or if it breaks): show the full log file
    // then, so nothing printed between messages is missed.
    ws.onclose = async () => {
      if (S.job !== id || S.ws !== ws) return;
      S.ws = null;
      const poll = async () => {
        if (S.job !== id || S.ws) return;
        try {
          const text = await api(`/api/jobs/${encodeURIComponent(id)}/log`);
          if (S.job !== id) return;
          const con = $("#console"), atBottom = con.scrollHeight - con.scrollTop - con.clientHeight < 40;
          con.innerHTML = "";
          appendLines(text.split("\n"));
          if (atBottom) con.scrollTop = con.scrollHeight;
        } catch { /* no log yet */ }
        await refreshJobs();
        const j = S.jobs.find(x => x.id === id);
        if (j && (j.state === "running" || j.state === "stopping")) setTimeout(poll, 1500);
      };
      poll();
    };
  } else {
    try { appendLines((await api(`/api/jobs/${encodeURIComponent(id)}/log`)).split("\n")); }
    catch { appendLines(["(no log)"]); }
  }
}

loaders.run = params => {
  if (params.get("cmd")) {
    const preset = JSON.parse(params.get("values") || "{}");
    selectCommand(params.get("cmd"), preset);
    history.replaceState(null, "", "#run");
  }
};
// ------------------------------------------------------------------ archived (tools.archive)
// What the current schema can't use, moved into _archive/ folders: shown in a
// collapsed section under each list, details only (their actions would fail).
let ARCH = { runs: [], datasets: [] };
const isArchived = p => /(^|\/)_archive\//.test(p || "");
function archivedSection(el, title, items, head, attrs, cells, isSel = () => false) {
  el.hidden = !items.length;
  if (!items.length) { el.innerHTML = ""; return; }
  const open = el.open;
  el.innerHTML = `<summary>${esc(title)} (${items.length})
      <span class="muted small">· moved by tools.archive: on an older schema, so details only</span></summary>
    <div class="tablewrap" style="max-height:40vh;margin-top:8px"><table><thead><tr>${head}<th>why</th><th>archived</th></tr></thead><tbody>
      ${items.map(x => `<tr class="clickable${isSel(x) ? " sel" : ""}" ${attrs(x)}>${cells(x)}<td class="small">${esc(x.reason || "")}</td><td class="small">${esc(x.archived || "")}</td></tr>`).join("")}
    </tbody></table></div>`;
  el.open = open;
}

// ------------------------------------------------------------------ evals, compare
async function reencode(path) {
  try {
    const job = await post("/api/jobs", { command: "reencode", values: { session: path } });
    toast("re-encoding; the new session shows up when the job finishes");
    go("run"); await refreshJobs(); openJob(job.id);
  } catch (e) { toast(e.message, true); }
}

const evals = createEvals($("#tab-evals"), { onReencode: reencode, archivedSection, isArchived });
loaders.evals = params => evals.show(params);
const compare = createCompare($("#tab-compare"));
loaders.compare = params => compare.show(params);

// ------------------------------------------------------------------ replay
const replay = createReplay($("#tab-replay"), { api, toast, onReencode: reencode });
loaders.replay = async params => {
  const p = params.get("path"), list = evals.sessions(true);
  if (p && (p !== replay.path || params.get("step"))) replay.open(p, params.get("step") != null ? +params.get("step") : null);
  if (!S.options.labels) try { S.options = await api("/api/options"); } catch { /* the folder names will do */ }
  replay.setSessions(await list, p || replay.path, S.options.labels || {});
};

// ------------------------------------------------------------------ training
// BC and PPO runs log different things (epochs and validation accuracy vs. env
// steps and sim clear rate), so each gets its own table and curves.
const trainEl = $("#tab-training");
trainEl.innerHTML = `
  <div class="toolbar"><h2 style="margin:0">Training runs</h2>
    <span class="seg" id="t-algo"><button data-algo="ppo">PPO</button><button data-algo="bc">BC</button></span>
    <button class="primary" id="t-train">Train BC…</button><button id="t-ppo">Train PPO…</button><button id="t-dataset">Build dataset…</button>
    <span class="muted small">Tick runs to overlay their curves and diff their configs. "Evals and checks" shows what a run has played and what it still can.</span></div>
  <div class="card"><div class="tablewrap tall"><table id="t-table"></table></div></div>
  <details class="card archived" id="t-arch" hidden></details>
  <div class="grid2" style="margin-top:14px"><div id="t-c1"></div><div id="t-c2"></div><div id="t-c3"></div><div id="t-c4"></div></div>
  <div id="t-diff" style="margin-top:14px"></div>
  <div id="t-detail" style="margin-top:14px"></div>
  <div id="t-datasets"><h2 style="margin-top:22px">BC datasets</h2>
  <div class="card tablewrap"><table id="t-data"></table></div>
  <details class="card archived" id="t-data-arch" hidden></details>
  <div id="t-datadetail" style="margin-top:10px"></div></div>`;
let RUNS = [], DATASETS = [], ALGO = null;
const runCache = {};
async function runDetail(name) { return runCache[name] ||= api(`/api/run?name=${encodeURIComponent(name)}`); }
const millions = v => v == null ? "–" : v >= 1e6 ? (v / 1e6).toFixed(v >= 1e8 ? 0 : 1) + "M" : String(v);
// The policy a run plays with: PPO's best sim checkpoint when there is one.
const playPolicy = r => r.ppo?.best || r.policy;
function renderRuns(selected, keep = false) {
  document.querySelectorAll("#t-algo button").forEach(b => b.classList.toggle("on", b.dataset.algo === ALGO));
  $("#t-datasets").hidden = ALGO !== "bc";
  $("#t-train").classList.toggle("primary", ALGO === "bc");
  $("#t-ppo").classList.toggle("primary", ALGO === "ppo");
  const rows = RUNS.filter(r => r.algo === ALGO);
  const ticked = new Set(rows.filter(r => isFocused(r.name)).map(r => r.name));
  if (!keep) {
    if (!ticked.size) rows.slice(0, 3).forEach(r => ticked.add(r.name));
    if (selected) ticked.add(selected);
    setFocus([...ticked]);
  }
  const box = r => `<td><input type="checkbox" class="tsel" value="${esc(r.name)}" ${ticked.has(r.name) ? "checked" : ""}></td>`;
  const acts = r => `<td>${r.policy ? `<button class="small" data-act="evals">Evals and checks</button> <button class="small" data-act="agent">Fight</button>` : ""}</td>`;
  const npz = r => r.policy ? `<span class="badge good">${r.ppo?.best ? "best.npz" : "npz"}</span>` : r.finished || r.algo === "ppo" ? "" : '<span class="badge accent">training</span>';
  if (ALGO === "ppo") {
    $("#t-table").innerHTML = `<thead><tr><th></th><th>run</th><th>init</th><th class="num">steps</th><th class="num">clear (last)</th><th class="num">hits/ep</th><th class="num">deaths</th><th class="num">best sim clear</th><th class="num">best hits/room</th><th>policy</th><th></th></tr></thead><tbody>` +
      rows.map(r => { const q = r.ppo || {}; return `<tr class="clickable ${selected === r.name ? "sel" : ""}" data-run="${esc(r.name)}">${box(r)}<td>${chip(r.name)}</td>
        <td class="mono small">${esc((q.init || "").replace(/^runs\//, "").replace(/\/(policy|best)\.npz$/, "") || "scratch")}</td>
        <td class="num" title="${q.steps ?? ""} of ${q.target_steps ?? "?"}">${millions(q.steps)}${q.target_steps && q.steps < q.target_steps * 0.99 ? ` <span class="muted">/ ${millions(q.target_steps)}</span>` : ""}</td>
        <td class="num">${pct(q.clear_rate)}</td><td class="num">${num(q.hits_per_ep)}</td><td class="num">${pct(q.death_rate)}</td>
        <td class="num">${pct(q.best_clear)}</td><td class="num">${num(q.best_hpr)}</td><td>${npz(r)}</td>${acts(r)}</tr>`; }).join("") + "</tbody>";
  } else {
    $("#t-table").innerHTML = `<thead><tr><th></th><th>run</th><th>data</th><th class="num">epochs</th><th class="num">best</th><th class="num">val loss</th><th class="num">move bal acc</th><th class="num">shoot bal acc</th><th class="num">start recall</th><th>policy</th><th></th></tr></thead><tbody>` +
      rows.map(r => `<tr class="clickable ${selected === r.name ? "sel" : ""}" data-run="${esc(r.name)}">${box(r)}<td>${chip(r.name)}</td><td class="mono small">${esc(r.data || "")}</td>
        <td class="num">${r.epochs}</td><td class="num">${r.best_epoch ?? "–"}</td><td class="num">${num(r.val_loss, 3)}</td>
        <td class="num">${pct(r.move_bal)}</td><td class="num">${pct(r.shoot_bal)}</td><td class="num">${pct(r.start_recall)}</td>
        <td>${npz(r)}</td>${acts(r)}</tr>`).join("") + "</tbody>";
  }
  if (!rows.length) $("#t-table").innerHTML += `<tbody><tr><td class="muted" colspan="11">no ${ALGO.toUpperCase()} runs</td></tr></tbody>`;
}
// PPO logs every update (thousands of rows): average into at most ~300 bins of
// env steps shared by all ticked runs, so their points line up in the tooltip.
function binned(ds, key) {
  const maxSteps = Math.max(1, ...ds.flatMap(d => d.metrics.map(m => m.steps || 0)));
  const bin = Math.max(1e6, Math.ceil(maxSteps / 300 / 1e6) * 1e6);
  return ds.map(d => {
    const acc = new Map();
    d.metrics.forEach(m => { if (m[key] == null) return; const b = Math.round(m.steps / bin) * bin / 1e6; const a = acc.get(b) || [0, 0]; a[0] += +m[key]; a[1]++; acc.set(b, a); });
    return { name: d.name, points: [...acc].sort((a, b) => a[0] - b[0]).map(([x, [sum, n]]) => [x, +(sum / n).toFixed(4)]) };
  });
}
async function renderRunCharts() {
  const names = [...document.querySelectorAll(".tsel:checked")].map(x => x.value);
  const ds = await Promise.all(names.map(runDetail));
  const p100 = v => (v * 100).toFixed(0) + "%";
  if (ALGO === "ppo") {
    lineChart($("#t-c1"), { title: "Sim eval clear rate (greedy, fixed rooms)", xLabel: "env steps (M)", series: binned(ds, "eval_clear_rate"), yFormat: p100 });
    lineChart($("#t-c2"), { title: "Sim eval hits per room", xLabel: "env steps (M)", series: binned(ds, "eval_hits_per_room"), yMin: 0 });
    lineChart($("#t-c3"), { title: "Rollout clear rate (sampled actions)", xLabel: "env steps (M)", series: binned(ds, "clear_rate"), yFormat: p100 });
    lineChart($("#t-c4"), { title: "Policy entropy", xLabel: "env steps (M)", series: binned(ds, "entropy") });
  } else {
    const series = key => ds.map(d => ({ name: d.name, points: d.metrics.filter(m => m[key] != null).map(m => [m.epoch, +(+m[key]).toFixed(4)]) }));
    lineChart($("#t-c1"), { title: "Validation loss", xLabel: "epoch", series: series("val_loss") });
    lineChart($("#t-c2"), { title: "Train loss", xLabel: "epoch", series: series("train_loss") });
    lineChart($("#t-c3"), { title: "Move balanced accuracy (val)", xLabel: "epoch", series: series("val_move_bal"), yFormat: p100 });
    lineChart($("#t-c4"), { title: "Shoot balanced accuracy (val)", xLabel: "epoch", series: series("val_shoot_bal"), yFormat: p100 });
  }
  // config diff
  const flat = (o, pre = "") => Object.entries(o || {}).flatMap(([k, v]) => v && typeof v === "object" && !Array.isArray(v) ? flat(v, pre + k + ".") : [[pre + k, JSON.stringify(v)]]);
  const cfgs = ds.map(d => Object.fromEntries(flat(d.config).filter(([k]) => k !== "name")));
  const keys = [...new Set(cfgs.flatMap(c => Object.keys(c)))].filter(k => new Set(cfgs.map(c => c[k])).size > 1).sort();
  $("#t-diff").innerHTML = ds.length < 2 ? "" : `<div class="card"><h3 style="margin-top:0">Config differences between the ticked runs</h3>${keys.length ? `<div class="tablewrap"><table><thead><tr><th>key</th>${ds.map(d => `<th>${chip(d.name)}</th>`).join("")}</tr></thead><tbody>${keys.map(k => `<tr><td class="mono">${esc(k)}</td>${cfgs.map(c => `<td class="mono">${esc(c[k] ?? "–")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : '<div class="muted">identical configs</div>'}</div>`;
}
$("#t-algo").onclick = e => {
  const b = e.target.closest("[data-algo]"); if (!b || b.dataset.algo === ALGO) return;
  ALGO = b.dataset.algo; localStorage.setItem("tboi.trainAlgo", ALGO);
  $("#t-detail").innerHTML = ""; renderRuns(); renderRunCharts();
};
$("#t-table").onclick = e => {
  if (e.target.matches("input")) {
    setFocus([...document.querySelectorAll(".tsel:checked")].map(x => x.value));
    renderRuns(new URLSearchParams(location.hash.split("?")[1] || "").get("run"), true); renderRunCharts(); return;
  }
  const tr = e.target.closest("tr[data-run]"); if (!tr) return;
  const r = RUNS.find(x => x.name === tr.dataset.run), act = e.target.closest("[data-act]")?.dataset.act;
  if (act === "evals") go("evals", { fighter: r.name });
  else if (act === "agent") runPreset("agent", { task: "fight", policy: playPolicy(r) });
  else go("training", { run: r.name });
};
function renderArchivedRuns(selected) {
  archivedSection($("#t-arch"), "Archived runs", ARCH.runs,
    "<th>run</th><th>data</th><th class=\"num\">epochs</th>",
    r => `data-run="${esc(r.name)}"`,
    r => `<td>${chip(r.label)}</td><td class="mono small">${esc(r.data || "")}</td><td class="num">${r.epochs}</td>`,
    r => r.name === selected);
  archivedSection($("#t-data-arch"), "Archived datasets", ARCH.datasets,
    "<th>dataset</th><th>built</th><th>schema</th><th class=\"num\">sessions</th><th class=\"num\">train</th><th class=\"num\">val</th>",
    d => `data-ds="${esc(d.path)}"`,
    d => `<td class="mono">${esc(d.name)}</td><td>${esc(d.built || "")}</td><td><span class="badge warn">v${d.schema ?? "?"}</span></td>
      <td class="num">${d.sessions.length}</td><td class="num">${d.samples.train}</td><td class="num">${d.samples.val}</td>`);
}
$("#t-arch").onclick = e => { const tr = e.target.closest("tr[data-run]"); if (tr) go("training", { run: tr.dataset.run }); };
$("#t-data-arch").onclick = e => {
  const tr = e.target.closest("tr[data-ds]"); if (!tr) return;
  const d = ARCH.datasets.find(x => x.path === tr.dataset.ds);
  $("#t-datadetail").innerHTML = `<div class="card"><span class="badge warn">archived: ${esc(d.reason || "older schema")}</span>${markdown(d.summary)}</div>`;
};
async function showRun(name) {
  const d = await runDetail(name);
  const arch = isArchived(name) ? ARCH.runs.find(r => r.name === name) || {} : null;
  const pol = arch ? null : playPolicy(d);      // an archived policy won't load: no game actions
  $("#t-detail").innerHTML = `<div class="card">
    <div class="toolbar" style="margin:0">${chip(d.name)}${arch ? `<span class="badge warn">archived: ${esc(arch.reason || "older schema")}</span>` : ""}${pol ? `<button class="primary" id="tr-evals">Evals and checks</button><button id="tr-agent">Fight in game</button><span class="muted small mono">${esc(pol)}</span>` : ""}</div>
    ${markdown(d.summary)}</div>`;
  if (pol) {
    $("#tr-evals").onclick = () => go("evals", { fighter: d.name });
    $("#tr-agent").onclick = () => runPreset("agent", { task: "fight", policy: pol });
  }
}
function renderDatasets() {
  $("#t-data").innerHTML = `<thead><tr><th>dataset</th><th>built</th><th>schema</th><th class="num">sessions</th><th class="num">train</th><th class="num">val</th><th></th></tr></thead><tbody>` +
    DATASETS.map(d => `<tr class="clickable" data-ds="${esc(d.name)}"><td class="mono">${esc(d.name)}</td><td>${esc(d.built || "")}</td><td>v${d.schema ?? "?"}</td>
      <td class="num">${d.sessions.length}</td><td class="num">${d.samples.train}</td><td class="num">${d.samples.val}</td>
      <td><button class="small" data-act="train">Train on this</button></td></tr>`).join("") + "</tbody>";
}
$("#t-data").onclick = e => {
  const tr = e.target.closest("tr[data-ds]"); if (!tr) return;
  const d = DATASETS.find(x => x.name === tr.dataset.ds);
  if (e.target.closest("[data-act]")) runPreset("bc", { data: d.path });
  else $("#t-datadetail").innerHTML = `<div class="card">${markdown(d.summary)}</div>`;
};
$("#t-train").onclick = () => runPreset("bc", {});
$("#t-ppo").onclick = () => runPreset("ppo", {});
$("#t-dataset").onclick = () => runPreset("dataset", {});
loaders.training = async params => {
  [RUNS, DATASETS, ARCH] = await Promise.all([api("/api/runs"), api("/api/datasets"), api("/api/archived")]);
  Object.keys(runCache).forEach(k => delete runCache[k]);
  const sel = params.get("run"), selRun = RUNS.find(r => r.name === sel);
  ALGO = selRun?.algo || ALGO || localStorage.getItem("tboi.trainAlgo") || RUNS[0]?.algo || "ppo";
  renderRuns(sel); renderDatasets(); renderArchivedRuns(sel);
  if (sel) showRun(sel);
  renderRunCharts();
};

// ------------------------------------------------------------------ queue
queue = createQueue($("#tab-queue"), { api, post, toast, policies: () => S.options.policies || [] });
loaders.queue = () => queue.show();

// ------------------------------------------------------------------ boot
(async () => {
  const [c] = await Promise.all([api("/api/commands"), initFighters(api)]);
  S.commands = c.commands;
  renderCmdList();
  api("/api/options").then(o => { S.options = o; }).catch(() => {});
  await refreshJobs();
  setInterval(async () => {
    await refreshJobs();
  }, 2000);
  const live = S.jobs.find(j => j.state === "running");
  if (live) openJob(live.id);
  route();
})();
