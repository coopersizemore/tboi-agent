import { colorFor, groupedBars, hbars, lineChart } from "./charts.js";
import { algoOf, filterOptions, focused, initFighters, isFocused, matchFilter, noteFighters, onFocusChange, picker } from "./fighters.js";
import { esc, markdown } from "./md.js";
import { createQueue } from "./queue.js";
import { createReplay } from "./replay.js";

// ------------------------------------------------------------------ helpers
async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || msg; } catch { /* not json */ }
    const e = new Error(msg); e.status = r.status; throw e;
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}
const post = (url, body) => api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
let toastTimer;
function toast(msg, error = false) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.className = "toast" + (error ? " error" : ""); t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, error ? 6000 : 2500);
}
const pct = v => v == null ? "–" : (v * 100).toFixed(0) + "%";
const num = (v, d = 2) => v == null ? "–" : (+v).toFixed(d);
const ago = t => { const s = Date.now() / 1000 - t; return s < 60 ? `${s | 0}s ago` : s < 3600 ? `${s / 60 | 0}m ago` : s < 86400 ? `${s / 3600 | 0}h ago` : new Date(t * 1000).toLocaleString(); };
const dur = (a, b) => { const s = ((b || Date.now() / 1000) - a) | 0; return s < 60 ? `${s}s` : s < 3600 ? `${s / 60 | 0}m ${s % 60}s` : `${s / 3600 | 0}h ${(s % 3600) / 60 | 0}m`; };
const tile = (k, v) => `<div class="tile"><div class="v">${esc(v)}</div><div class="k">${esc(k)}</div></div>`;
const chip = (name, share) => `<span class="chip"><i style="background:${colorFor(name)}"></i>${esc(name)}${share != null ? ` <span class="share">${share}</span>` : ""}</span>`;
// A session's players, most steps first, with each one's share when there are several.
function playerChips(players) {
  const tot = Object.values(players).reduce((a, b) => a + b, 0) || 1;
  const es = Object.entries(players).sort((a, b) => b[1] - a[1]);
  return es.map(([n, v]) => chip(n, es.length > 1 ? (v / tot < 0.01 ? "<1%" : v / tot > 0.99 ? ">99%" : pct(v / tot)) : null)).join(" ");
}
const $ = sel => document.querySelector(sel);

const S = { commands: [], options: {}, schema: 0, jobs: [], job: null, ws: null, sessions: [], cmd: null, tab: null };

// ------------------------------------------------------------------ router
const loaders = {};
let queue = null;
function route() {
  const [tab, q] = (location.hash.slice(1) || "control").split("?");
  const params = new URLSearchParams(q || "");
  document.querySelectorAll("#tabs a").forEach(a => a.classList.toggle("active", a.dataset.tab === tab));
  document.querySelectorAll(".tab").forEach(s => s.classList.toggle("active", s.id === "tab-" + tab));
  S.tab = tab;
  replay?.setActive(tab === "replay");
  if (tab !== "queue") queue?.hide();
  (loaders[tab] || (() => {}))(params);
}
window.addEventListener("hashchange", route);
function go(tab, params = {}) {
  const q = new URLSearchParams(params).toString();
  const h = "#" + tab + (q ? "?" + q : "");
  if (location.hash === h) route(); else location.hash = h;
}

// ------------------------------------------------------------------ control
const control = $("#tab-control");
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
    const vals = new Set((value || []).map(String));
    input = `<select id="${id}" multiple size="${Math.min(Math.max(opts.length, 3), 8)}">${opts.map(o => `<option ${vals.has(o) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  } else if (p.kind === "lines") input = `<textarea id="${id}" rows="3" placeholder="train.lr=3e-4">${esc(value || "")}</textarea>`;
  else if (p.source) {
    input = `<input id="${id}" list="${id}-dl" value="${esc(value ?? "")}" placeholder="${p.required ? "required" : "(none)"}" style="width:100%">
      <datalist id="${id}-dl">${opts.map(o => `<option value="${esc(o)}">`).join("")}</datalist>`;
  } else {
    const t = p.kind === "int" || p.kind === "float" ? "number" : "text";
    input = `<input id="${id}" type="${t}" ${p.kind === "float" ? 'step="any"' : ""} value="${esc(value ?? "")}" placeholder="${p.required ? "required" : ""}" style="width:${t === "number" ? "120px" : "100%"}">`;
  }
  return `<label class="field"><span>${esc(p.name)}${p.flag ? ` <span class="muted mono">${esc(p.flag)}</span>` : ""}</span><span>${input}</span>${p.help ? `<span class="help">${esc(p.help)}</span>` : ""}</label>`;
}

function formValues() {
  const v = {};
  (S.cmd?.params || []).forEach(p => {
    const e = document.getElementById("f-" + p.name);
    if (!e) return;
    if (p.kind === "flag") v[p.name] = e.checked;
    else if (p.kind === "multi") v[p.name] = [...e.selectedOptions].map(o => o.value);
    else v[p.name] = e.value === "" ? null : e.value;
  });
  return v;
}

let previewTimer;
function selectCommand(id, preset = {}) {
  const c = S.commands.find(x => x.id === id);
  if (!c) return;
  S.cmd = c;
  renderCmdList();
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
  upd();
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
    b.onclick = () => { go("control"); openJob(g.id); };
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
  if (o.kind === "session") return `<a href="#replay?path=${encodeURIComponent(o.path)}">${label}</a> <a class="small" href="#sessions?path=${encodeURIComponent(o.path)}">(analysis)</a>`;
  if (o.kind === "eval") return `<a href="#evals?path=${encodeURIComponent(o.path)}">${label}</a>`;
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

loaders.control = params => {
  if (params.get("cmd")) {
    const preset = JSON.parse(params.get("values") || "{}");
    selectCommand(params.get("cmd"), preset);
    history.replaceState(null, "", "#control");
  }
};
function runPreset(cmd, values) { go("control", { cmd, values: JSON.stringify(values) }); }

// ------------------------------------------------------------------ sessions
// ------------------------------------------------------------------ archived (tools.archive)
// What the current schema can't use, moved into _archive/ folders: shown in a
// collapsed section under each list, details only (their actions would fail).
let ARCH = { runs: [], datasets: [], sessions: [] };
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

const sessionsEl = $("#tab-sessions");
sessionsEl.innerHTML = `
  <div class="toolbar"><h2 style="margin:0">Sessions</h2>
    <select id="s-kind"><option value="">all kinds</option></select><select id="s-who" title="who played the session"></select>
    <button id="s-analyze">Analyze unanalyzed</button><button id="s-refresh">Refresh</button>
    <span class="muted small" id="s-note"></span></div>
  <div class="card tablewrap" style="max-height:44vh"><table id="s-table"></table></div>
  <details class="card archived" id="s-arch" hidden></details>
  <div id="s-detail" style="margin-top:14px"></div>`;

async function loadSessions() {
  const [r, arch] = await Promise.all([api("/api/sessions"), api("/api/archived")]);
  ARCH = arch;
  S.sessions = r.sessions.map(s => ({ ...s, stale: s.schema != null && s.schema !== r.schema_version }));
  S.schema = r.schema_version;
  noteFighters(S.sessions.flatMap(s => Object.keys(s.summary?.players || {})));
  const kinds = [...new Set(S.sessions.map(s => s.kind))], k = $("#s-kind").value;
  $("#s-kind").innerHTML = `<option value="">all kinds</option>` + kinds.map(x => `<option ${x === k ? "selected" : ""}>${esc(x)}</option>`).join("");
  replay.setSessions(S.sessions, replay.path);
  return S.sessions;
}

function renderSessionTable(selected) {
  const kind = $("#s-kind").value, who = $("#s-who").value;
  $("#s-who").innerHTML = filterOptions(new Set(S.sessions.flatMap(s => Object.keys(s.summary?.players || {}))), who);
  const rows = S.sessions.filter(s => (!kind || s.kind === kind) && (!who || matchFilter(who, Object.keys(s.summary?.players || {}))));
  $("#s-note").textContent = `${rows.length} of ${S.sessions.length} sessions · current schema v${S.schema}`;
  $("#s-table").innerHTML = `<thead><tr><th>when</th><th>kind</th><th>session</th><th>played by</th><th class="num">steps</th><th class="num">min</th>
    <th class="num">runs</th><th class="num">rooms</th><th class="num">hits/room</th><th class="num">fps</th><th>schema</th><th class="num">MB</th><th></th></tr></thead><tbody>` +
    rows.map(s => {
      const m = s.summary;
      const players = m ? playerChips(m.players) : '<span class="muted small">not analyzed</span>';
      const fpsCls = m?.fps != null && m.fps < 27 ? "bad" : "";
      return `<tr class="clickable ${selected === s.path ? "sel" : ""}" data-path="${esc(s.path)}">
        <td>${esc(s.when)}</td><td>${esc(s.kind)}</td><td class="mono">${esc(s.name)}</td><td>${players}</td>
        <td class="num">${m ? m.steps : "–"}</td><td class="num">${m ? m.minutes : "–"}</td><td class="num">${m ? m.episodes : "–"}</td>
        <td class="num">${m ? m.rooms : "–"}</td><td class="num">${m ? num(m.hits_per_room) : "–"}</td>
        <td class="num">${m?.fps != null ? `<span class="badge ${fpsCls}">${m.fps}</span>` : "–"}</td>
        <td>${s.schema == null ? "–" : s.stale ? `<span class="badge warn">v${s.schema}</span>` : `<span class="badge">v${s.schema}</span>`}</td>
        <td class="num">${s.size_mb}</td>
        <td><button class="small" data-act="replay">Replay</button>${s.stale ? ' <button class="small" data-act="reencode">Re-encode</button>' : ""}</td></tr>`;
    }).join("") + "</tbody>";
  archivedSection($("#s-arch"), "Archived sessions", ARCH.sessions.filter(s => !kind || s.kind === kind),
    "<th>when</th><th>kind</th><th>session</th><th>schema</th><th class=\"num\">MB</th>",
    s => `data-path="${esc(s.path)}"`,
    s => `<td>${esc(s.when)}</td><td>${esc(s.kind)}</td><td class="mono">${esc(s.name)}</td>
      <td>${s.schema == null ? "–" : `<span class="badge warn">v${s.schema}</span>`}</td><td class="num">${s.size_mb}</td>`,
    s => s.path === selected);
}
$("#s-arch").onclick = e => { const tr = e.target.closest("tr[data-path]"); if (tr) go("sessions", { path: tr.dataset.path }); };

$("#s-table").onclick = e => {
  const tr = e.target.closest("tr[data-path]"); if (!tr) return;
  const p = tr.dataset.path, act = e.target.closest("[data-act]")?.dataset.act;
  if (act === "replay") go("replay", { path: p });
  else if (act === "reencode") reencode(p);
  else go("sessions", { path: p });
};
$("#s-kind").onchange = () => renderSessionTable();
$("#s-who").onchange = () => renderSessionTable();
onFocusChange(() => { if (S.sessions.length) renderSessionTable(new URLSearchParams(location.hash.split("?")[1] || "").get("path")); });
$("#s-refresh").onclick = async () => { await loadSessions(); renderSessionTable(); };
$("#s-analyze").onclick = () => analyzeMissing(S.sessions.filter(s => !s.summary).map(s => s.path), $("#s-note"), async () => { await loadSessions(); renderSessionTable(); });

async function analyzeMissing(paths, noteEl, done) {
  if (!paths.length) { toast("everything is analyzed"); return; }
  for (let k = 0; k < paths.length; k++) {
    noteEl.textContent = `analyzing ${k + 1}/${paths.length}: ${paths[k]}…`;
    try { await api(`/api/session/analysis?path=${encodeURIComponent(paths[k])}`); }
    catch (e) { toast(`${paths[k]}: ${e.message}`, true); }
  }
  noteEl.textContent = "done";
  await done();
}

async function reencode(path) {
  try {
    const job = await post("/api/jobs", { command: "reencode", values: { session: path } });
    toast("re-encoding; the new session shows up when the job finishes");
    go("control"); await refreshJobs(); openJob(job.id);
  } catch (e) { toast(e.message, true); }
}

async function showSession(path) {
  const el = $("#s-detail");
  el.innerHTML = `<div class="muted">analyzing ${esc(path)}… (one pass over the raw log; cached after)</div>`;
  let a;
  try { a = await api(`/api/session/analysis?path=${encodeURIComponent(path)}`); }
  catch (e) { el.innerHTML = `<span class="badge bad">${esc(e.message)}</span>`; return; }
  const s = a.summary;
  el.innerHTML = `
    <div class="card stack">
      <div class="toolbar" style="margin:0"><h2 style="margin:0">${esc(path)}</h2>${playerChips(s.players)}${s.setup_steps ? ` <span class="muted small" title="steps the eval harness drove: restart, seed, goto, between challenges, idle after the suite">+ ${s.setup_steps} setup steps</span>` : ""}
        ${isArchived(path) ? '<span class="badge warn">archived: older schema, so no replay (the original session has the same raw log)</span>' : ""}
        ${isArchived(path) ? "" : '<button class="primary" id="sd-replay" style="margin-left:auto">Open replay</button>'}<button id="sd-refresh" class="small">Re-analyze</button></div>
      <div class="tiles">${tile("steps", s.steps)}${tile("minutes", s.minutes)}${tile("runs", s.episodes)}${tile("deaths", s.deaths)}
        ${tile("rooms", s.rooms)}${tile("hits", s.hits)}${tile("hits / room", num(s.hits_per_room))}${tile("max stage", s.max_stage)}
        ${tile("mean fps", s.fps ?? "–")}${tile("mod", s.mod)}</div>
      <div class="grid3"><div id="sd-mode"></div><div id="sd-src"></div><div id="sd-room"></div></div>
      <div class="grid2"><div id="sd-fps"></div><div id="sd-lua"></div></div>
      <div class="grid2">
        <div><h3>Longest room visits</h3><div class="tablewrap"><table><thead><tr><th>run</th><th>room</th><th>type</th><th class="num">steps</th><th class="num">hits</th><th></th></tr></thead><tbody>
          ${a.visits.map(v => `<tr><td>${v.ep}</td><td>${v.room}</td><td>${esc(v.type)}</td><td class="num">${v.steps}</td><td class="num">${v.hits}</td><td><a href="#replay?path=${encodeURIComponent(path)}&step=${v.start}">replay</a></td></tr>`).join("")}</tbody></table></div></div>
        <div><h3>Hits <span class="muted small">(click to replay the moment)</span></h3><div class="tablewrap" style="max-height:320px"><table><thead><tr><th>step</th><th>run</th><th>room</th><th>doing</th><th>class</th><th>source</th><th class="num">hearts</th></tr></thead><tbody>
          ${a.hits.map(h => `<tr class="clickable" data-step="${h.i}"><td>${h.i}</td><td>${h.ep}</td><td>${esc(h.room)}</td><td>${esc(h.mode)}</td><td>${esc(h.class)}</td><td class="mono">${esc(h.src)}</td><td class="num">${h.hearts ?? ""}</td></tr>`).join("") || '<tr><td class="muted" colspan="7">no hits</td></tr>'}</tbody></table></div></div>
      </div>
      <details><summary>Runs (${a.episodes.length})</summary><div class="tablewrap" style="max-height:300px"><table><thead><tr><th>#</th><th>seed</th><th>end</th><th class="num">max stage</th><th></th></tr></thead><tbody>
        ${a.episodes.map(e => `<tr><td>${e.ep}</td><td class="mono">${esc(e.seed)}</td><td>${esc(e.end)}</td><td class="num">${e.stage}</td><td><a href="#replay?path=${encodeURIComponent(path)}&step=${e.start}">replay</a></td></tr>`).join("")}</tbody></table></div></details>
    </div>`;
  const items = o => Object.entries(o).map(([label, value]) => ({ label, value }));
  hbars($("#sd-mode"), { title: "Hits by what the agent was doing", items: items(a.hits_by.mode) });
  hbars($("#sd-src"), { title: "Hits by source", items: items(a.hits_by.source), color: "var(--s2)" });
  hbars($("#sd-room"), { title: "Hits by room type", items: items(a.hits_by.room), color: "var(--s3)" });
  lineChart($("#sd-fps"), { title: "Game speed (fps; 30 = full speed)", xLabel: "minute", series: [{ name: "fps", color: "var(--s1)", points: a.perf.map(r => [r.t, r.fps == null ? null : +r.fps.toFixed(1)]) }] });
  lineChart($("#sd-lua"), { title: "Mod Lua cost per obs (ms)", xLabel: "minute", yMin: 0, series: [{ name: "lua ms", color: "var(--s2)", points: a.perf.filter(r => r.lua_ms != null).map(r => [r.t, +r.lua_ms.toFixed(2)]) }] });
  if ($("#sd-replay")) $("#sd-replay").onclick = () => go("replay", { path });
  $("#sd-refresh").onclick = async () => { await api(`/api/session/analysis?path=${encodeURIComponent(path)}&refresh=true`); showSession(path); };
  el.onclick = e => { const tr = e.target.closest("tr[data-step]"); if (tr) go("replay", { path, step: tr.dataset.step }); };
}

loaders.sessions = async params => {
  if (!S.sessions.length) await loadSessions();
  const p = params.get("path");
  renderSessionTable(p);
  if (p) showSession(p); else $("#s-detail").innerHTML = '<div class="muted">Click a session for its analysis: hits by mode and source, game speed, longest rooms.</div>';
};

// ------------------------------------------------------------------ replay
const replay = createReplay($("#tab-replay"), { api, toast, onReencode: reencode });
loaders.replay = async params => {
  if (!S.sessions.length) await loadSessions();
  const p = params.get("path");
  if (p && (p !== replay.path || params.get("step"))) replay.open(p, params.get("step") != null ? +params.get("step") : null);
};

// ------------------------------------------------------------------ evals
const evalsEl = $("#tab-evals");
evalsEl.innerHTML = `
  <div class="toolbar"><h2 style="margin:0">Evals</h2>
    <select id="e-kind"><option value="">all</option><option value="rooms">room evals</option><option value="floors">floor evals</option></select><select id="e-suite" title="room suite: compare runs within one suite"></select><select id="e-who"></select>
    <button id="e-compare" class="primary">Compare A vs B</button><button id="e-pool">Pool A</button>
    <span class="muted small">Tick runs into group A (e.g. a baseline's 3 runs) and B (the candidate's). One run is too noisy: use 3 per side.</span></div>
  <div class="card tablewrap" style="max-height:46vh"><table id="e-table"></table></div>
  <div id="e-detail" style="margin-top:14px"></div>`;
let EVALS = [];
function renderEvals(selected) {
  const kind = $("#e-kind").value, who = $("#e-who").value, suite = $("#e-suite").value;
  $("#e-who").innerHTML = filterOptions(new Set(EVALS.map(e => e.fighter)), who);
  const suites = [...new Set(EVALS.map(e => e.suite).filter(Boolean))].sort();
  $("#e-suite").innerHTML = `<option value="">all suites</option>` + suites.map(x => `<option ${x === suite ? "selected" : ""}>${esc(x)}</option>`).join("");
  const rows = EVALS.filter(e => (!kind || e.kind === kind) && (!suite || e.suite === suite) && matchFilter(who, [e.fighter]));
  $("#e-table").innerHTML = `<thead><tr><th>A</th><th>B</th><th>when</th><th>run</th><th>where</th><th>suite</th><th>fighter</th><th class="num">cleared</th><th class="num">rate</th><th class="num">hits/room</th><th class="num">min</th><th>commit</th></tr></thead><tbody>` +
    rows.map(e => `<tr class="clickable ${selected === e.path ? "sel" : ""}" data-path="${esc(e.path)}">
      <td><input type="checkbox" class="ga" value="${esc(e.path)}"></td><td><input type="checkbox" class="gb" value="${esc(e.path)}"></td>
      <td>${esc(e.when)}</td><td class="mono">${esc(e.name)}</td><td class="small">${esc(e.group)}</td><td>${esc(e.suite || e.kind)}</td>
      <td>${chip(e.fighter)}</td><td class="num">${e.k}/${e.n}</td><td class="num">${e.n ? pct(e.k / e.n) : "–"}</td>
      <td class="num">${num(e.hpr)}</td><td class="num">${e.wall_min}</td><td class="mono small">${esc(e.commit)}</td></tr>`).join("") + "</tbody>";
}
$("#e-kind").onchange = () => renderEvals();
$("#e-suite").onchange = () => renderEvals();
$("#e-who").onchange = () => renderEvals();
onFocusChange(() => { if (EVALS.length && S.tab === "evals") renderEvals(); });
$("#e-table").onclick = e => {
  if (e.target.matches("input")) return;
  const tr = e.target.closest("tr[data-path]"); if (tr) go("evals", { path: tr.dataset.path });
};
async function compare(withB) {
  const a = [...document.querySelectorAll(".ga:checked")].map(x => x.value);
  const b = withB ? [...document.querySelectorAll(".gb:checked")].map(x => x.value) : [];
  if (!a.length) { toast("tick at least one run in column A", true); return; }
  if (withB && !b.length) { toast("tick runs in column B too (or use Pool A)", true); return; }
  try {
    const r = await post("/api/evals/compare", { base: a, vs: b });
    $("#e-detail").innerHTML = `<div class="card"><div class="cmdline">${esc(r.command)}</div>${markdown(r.report)}</div>`;
  } catch (e) { toast(e.message, true); }
}
$("#e-compare").onclick = () => compare(true);
$("#e-pool").onclick = () => compare(false);
async function showEval(path) {
  const d = await api(`/api/eval?path=${encodeURIComponent(path)}`);
  $("#e-detail").innerHTML = `<div class="card">
    <div class="toolbar" style="margin:0">${d.session ? `<button class="primary" id="ed-replay">Replay its session</button><a href="#sessions?path=${encodeURIComponent(d.session)}">session analysis</a>` : '<span class="muted small">no logged session</span>'}
    ${d.fighter !== "scripted" && d.fighter !== "human" ? `<a href="#training?run=${encodeURIComponent(d.fighter)}">training run ${esc(d.fighter)}</a>` : ""}</div>
    ${d.summary ? markdown(d.summary) : `<pre>${esc(JSON.stringify(d.results, null, 1))}</pre>`}</div>`;
  if (d.session) $("#ed-replay").onclick = () => go("replay", { path: d.session });
}
loaders.evals = async params => {
  EVALS = await api("/api/evals");
  noteFighters(EVALS.map(e => e.fighter));
  EVALS.sort((x, y) => (x.group === "results" ? 0 : 1) - (y.group === "results" ? 0 : 1) || y.name.localeCompare(x.name));
  const p = params.get("path");
  renderEvals(p);
  if (p) showEval(p);
};

// ------------------------------------------------------------------ training
// BC and PPO runs log different things (epochs and validation accuracy vs. env
// steps and sim clear rate), so each gets its own table and curves.
const trainEl = $("#tab-training");
trainEl.innerHTML = `
  <div class="toolbar"><h2 style="margin:0">Training runs</h2>
    <span class="seg" id="t-algo"><button data-algo="ppo">PPO</button><button data-algo="bc">BC</button></span>
    <button class="primary" id="t-train">Train BC…</button><button id="t-ppo">Train PPO…</button><button id="t-dataset">Build dataset…</button>
    <span class="muted small">Tick runs to overlay their curves and diff their configs. The fighters selected on Insights start ticked.</span></div>
  <div class="card tablewrap"><table id="t-table"></table></div>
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
function renderRuns(selected) {
  document.querySelectorAll("#t-algo button").forEach(b => b.classList.toggle("on", b.dataset.algo === ALGO));
  $("#t-datasets").hidden = ALGO !== "bc";
  $("#t-train").classList.toggle("primary", ALGO === "bc");
  $("#t-ppo").classList.toggle("primary", ALGO === "ppo");
  const rows = RUNS.filter(r => r.algo === ALGO);
  const ticked = new Set(rows.filter(r => isFocused(r.name)).map(r => r.name));
  if (!ticked.size) rows.slice(0, 3).forEach(r => ticked.add(r.name));
  if (selected) ticked.add(selected);
  const box = r => `<td><input type="checkbox" class="tsel" value="${esc(r.name)}" ${ticked.has(r.name) ? "checked" : ""}></td>`;
  const acts = r => `<td>${r.policy ? `<button class="small" data-act="rooms">Room eval</button> <button class="small" data-act="agent">Fight</button>` : ""}</td>`;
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
  if (e.target.matches("input")) { renderRunCharts(); return; }
  const tr = e.target.closest("tr[data-run]"); if (!tr) return;
  const r = RUNS.find(x => x.name === tr.dataset.run), act = e.target.closest("[data-act]")?.dataset.act;
  if (act === "rooms") runPreset("rooms", { policy: playPolicy(r) });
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
    <div class="toolbar" style="margin:0">${chip(d.name)}${arch ? `<span class="badge warn">archived: ${esc(arch.reason || "older schema")}</span>` : ""}${pol ? `<button class="primary" id="tr-rooms">Room eval with this policy</button><button id="tr-agent">Fight in game</button><span class="muted small mono">${esc(pol)}</span>` : ""}</div>
    ${d.evals.length ? `<h3>Evals with this fighter</h3><div class="tablewrap"><table><thead><tr><th>run</th><th>kind</th><th class="num">cleared</th><th class="num">hits/room</th></tr></thead><tbody>${d.evals.map(e => `<tr class="clickable" data-eval="${esc(e.path)}"><td class="mono">${esc(e.name)}</td><td>${esc(e.kind)}</td><td class="num">${e.k}/${e.n}</td><td class="num">${num(e.hpr)}</td></tr>`).join("")}</tbody></table></div>` : '<p class="muted">Not evaluated in the game yet.</p>'}
    ${markdown(d.summary)}</div>`;
  $("#t-detail").onclick = e => { const tr = e.target.closest("[data-eval]"); if (tr) go("evals", { path: tr.dataset.eval }); };
  if (pol) {
    $("#tr-rooms").onclick = () => runPreset("rooms", { policy: pol });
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

// ------------------------------------------------------------------ insights
// Everything here shows the fighters selected in the picker (shared with the
// other tabs); fetched once, re-drawn when the selection changes.
const insEl = $("#tab-insights");
insEl.innerHTML = `
  <div class="toolbar"><h2 style="margin:0">Insights</h2><span class="muted small" id="i-note"></span><button id="i-analyze">Analyze the rest</button></div>
  <div id="i-picker"></div>
  <div class="stack">
    <div class="card"><h3 style="margin-top:0">Does the policy act like the human it cloned?</h3>
      <p class="muted small" style="margin-top:0">Action frequencies on steps with an active enemy in the room, pooled over all analyzed sessions. Human = record-mode steps; scripted and policy runs = agent-controlled steps (eval setup excluded). Fighters with fewer than 200 such steps are left out. A BC policy that matches the human will have bars of similar height.</p>
      <div class="grid2"><div id="i-move"></div><div id="i-shoot"></div></div></div>
    <div class="card"><h3 style="margin-top:0">Where do hits happen?</h3>
      <p class="muted small" style="margin-top:0">Share of each fighter's hits by what the agent was doing when hit (from the logged <code>dbg.mode</code>).</p>
      <div id="i-hits"></div></div>
    <div class="card"><h3 style="margin-top:0">Room-eval results by challenge</h3>
      <p class="muted small" style="margin-top:0">Clears / attempts per challenge and fighter, pooled over runs; totals first. Stronger blue = cleared more often. Hover a cell for mean hits.</p>
      <div id="i-rooms"></div></div>
    <div class="grid2"><div id="i-progress-rooms"></div><div id="i-progress-floors"></div></div>
    <div id="i-perf"></div>
  </div>`;
picker($("#i-picker"));
let insightsBusy = false, INS = null;
onFocusChange(() => { if (INS && S.tab === "insights") renderInsights(); });
loaders.insights = async () => {
  if (insightsBusy) return;
  const d = INS = await api("/api/insights");
  noteFighters([...Object.keys(d.actions.players || {}), ...Object.keys(d.hits_by_mode), ...d.evals.map(e => e.fighter)]);
  $("#i-note").textContent = `${d.analyzed} sessions analyzed${d.missing.length ? `, ${d.missing.length} not yet` : ""}`;
  $("#i-analyze").hidden = !d.missing.length;
  $("#i-analyze").onclick = async () => {
    insightsBusy = true;
    await analyzeMissing(d.missing, $("#i-note"), async () => { insightsBusy = false; await loadSessions(); loaders.insights(); });
  };
  renderInsights();
};
// Fighters in picker order, so bars and columns keep one order everywhere.
const byFocus = names => focused().filter(n => names.includes(n));
function renderInsights() {
  const d = INS;
  const hidden = n => `<span class="muted small">${n} more not selected</span>`;
  const acts = d.actions.players || {};
  const shown = byFocus(Object.keys(acts)).filter(n => acts[n].n >= 200);
  const groups = key => shown.map(name => { const p = acts[name]; const tot = p[key].reduce((a, b) => a + b, 0) || 1; return { name, values: p[key].map(v => v / tot), n: p.n, sessions: p.sessions, raw: p[key] }; });
  const note = (g, i) => `<div class="muted">${g.raw[i]} of ${g.raw.reduce((a, b) => a + b, 0)} steps · ${g.sessions} sessions</div>`;
  groupedBars($("#i-move"), { title: "Move", categories: d.actions.move_labels || [], groups: groups("move"), note });
  groupedBars($("#i-shoot"), { title: "Shoot", categories: d.actions.shoot_labels || [], groups: groups("shoot"), note });
  const hb = d.hits_by_mode, hp = byFocus(Object.keys(hb)).filter(p => p !== "human");
  const modes = [...new Set(hp.flatMap(p => Object.keys(hb[p])))];
  const hg = hp.map(name => { const o = hb[name]; const tot = Object.values(o).reduce((a, b) => a + b, 0) || 1; return { name, values: modes.map(m => (o[m] || 0) / tot), raw: modes.map(m => o[m] || 0), tot }; });
  groupedBars($("#i-hits"), { title: "Hits by agent mode", categories: modes, groups: hg, note: (g, i) => `<div class="muted">${g.raw[i]} of ${g.tot} hits</div>` });
  // room matrix: selected fighters as columns, the totals row on top
  const seq = r => r == null ? "transparent" : `var(--seq-${Math.min(4, Math.round(r * 4))})`;
  $("#i-rooms").innerHTML = Object.entries(d.rooms).map(([suite, s]) => {
    const fs = byFocus(s.fighters), off = s.fighters.length - fs.length;
    const head = `<h4>${esc(suite)} <span class="muted small">${s.rows.length} challenges</span> ${off ? hidden(off) : ""}</h4>`;
    if (!fs.length) return head + `<div class="muted small">none of the selected fighters played this suite: ${s.fighters.map(esc).join(", ")}</div>`;
    const tot = Object.fromEntries(fs.map(f => [f, { k: 0, n: 0, hits: 0 }]));
    const body = s.rows.map(r => `<tr><td class="mono">${esc(r.id)}</td><td class="mono small">${esc(r.room || "")}</td><td>${r.boss ? "boss" : "room"}</td><td class="num">${r.depth ?? ""}</td>${fs.map(f => {
      const c = r.cells[f]; if (!c) return "<td></td>";
      tot[f].k += c.k; tot[f].n += c.n; tot[f].hits += c.hits;
      const rate = c.k / c.n;
      return `<td class="heat" style="background:${seq(rate)};color:${rate >= 0.6 ? "var(--seq-ink)" : "inherit"}" title="${esc(f)}: ${c.k}/${c.n} cleared, ${(c.hits / c.n).toFixed(1)} hits per attempt">${c.k}/${c.n}</td>`;
    }).join("")}</tr>`).join("");
    const total = `<tr class="total"><td><b>total</b></td><td></td><td></td><td></td>${fs.map(f => `<td class="num" title="${tot[f].n ? (tot[f].hits / tot[f].n).toFixed(2) : "–"} hits per attempt"><b>${tot[f].k}/${tot[f].n}</b> ${tot[f].n ? pct(tot[f].k / tot[f].n) : ""}</td>`).join("")}</tr>`;
    return head + `<div class="tablewrap" style="max-height:420px"><table><thead><tr><th>challenge</th><th>room</th><th>kind</th><th class="num">depth</th>${fs.map(f => `<th class="num">${chip(f)}</th>`).join("")}</tr></thead><tbody>${total}${body}</tbody></table></div>`;
  }).join("") || '<div class="muted">no room evals yet</div>';
  // progress
  for (const kind of ["rooms", "floors"]) {
    const evs = d.evals.filter(e => e.kind === kind && e.n && isFocused(e.fighter)).sort((a, b) => a.name.localeCompare(b.name));
    hbars($(`#i-progress-${kind}`), { title: `${kind === "rooms" ? "Room" : "Floor"} eval clear rate, oldest first`, format: v => pct(v),
      items: evs.map(e => ({ label: `${e.name} · ${e.fighter}`, value: e.k / e.n, color: colorFor(e.fighter) })) });
  }
  const stamp = p => p.split("/").pop();
  const perf = d.perf.slice().sort((a, b) => stamp(a.path).localeCompare(stamp(b.path))).slice(-30);
  hbars($("#i-perf"), { title: "Mean game fps per session, last 30 (below 27 = the game was slow; check power mode and windowed)", format: v => v.toFixed(1),
    items: perf.map(p => ({ label: p.path, value: p.fps, color: p.fps < 27 ? "var(--bad)" : "var(--s1)" })) });
}

// ------------------------------------------------------------------ queue
queue = createQueue($("#tab-queue"), { api, post, toast, policies: () => S.options.policies || [] });
loaders.queue = () => queue.show();

// ------------------------------------------------------------------ boot
(async () => {
  const [c] = await Promise.all([api("/api/commands"), initFighters(api)]);
  S.commands = c.commands; S.options = c.options; S.schema = c.schema_version;
  renderCmdList();
  await refreshJobs();
  setInterval(async () => {
    await refreshJobs();
  }, 2000);
  setInterval(async () => { try { S.options = (await api("/api/commands")).options; } catch { /* offline */ } }, 15000);
  const live = S.jobs.find(j => j.state === "running");
  if (live) openJob(live.id);
  route();
})();
