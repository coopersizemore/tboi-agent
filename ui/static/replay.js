// Replay viewer: the same two views as tools/replay_template.html (raw game
// positions and the AI's encoded view), loaded in windows of steps from
// /api/session/replay, with a full-session timeline (hits, rooms, deaths,
// levels, mode switches) from the session analysis. Click the timeline or an
// event to jump there.
import { esc } from "./md.js";

const COLORS = ["#d9d2c3", "#555", "#8b7d6b", "#a0522d", "#1a1a1a", "#b0b0c8", "#3cb043", "#c0392b", "#e6c229"];
const ARROW = { N: [0, -1], NE: [1, -1], E: [1, 0], SE: [1, 1], S: [0, 1], SW: [-1, 1], W: [-1, 0], NW: [-1, -1] };
const PX = 26, WINDOW = 3000, LEAD = 150;

export function createReplay(host, { api, toast, onReencode }) {
  host.innerHTML = `
    <div class="toolbar">
      <select id="rp-session" style="min-width:300px"></select>
      <button id="rp-load" class="primary">Load</button>
      <span id="rp-window" class="muted small"></span>
      <span class="muted small" style="margin-left:auto">space play/pause · ←/→ step · [ ] speed · click the timeline to jump</span>
    </div>
    <div id="rp-msg"></div>
    <div id="rp-main" hidden>
      <div class="timeline" id="rp-tl" title="whole session: red hits, black deaths, gray rooms, violet levels, green runs, yellow mode switches"></div>
      <div class="toolbar" style="margin-top:8px">
        <button id="rp-play">Play</button><button id="rp-prev">&lt;</button><button id="rp-next">&gt;</button>
        <span id="rp-speed" class="small muted"></span>
        <button id="rp-hitprev" class="small">◀ hit</button><button id="rp-hitnext" class="small">hit ▶</button>
      </div>
      <div class="slider-wrap"><input id="rp-slider" type="range" min="0" value="0"><div class="slider-marks" id="rp-marks"></div></div>
      <div class="row replay" style="margin-top:10px">
        <div><div class="small muted">Game (raw positions)</div><canvas id="rp-world"></canvas></div>
        <div><div class="small muted">AI view (encoded: tile window + slots)</div><canvas id="rp-ego"></canvas></div>
        <div class="grow card" style="min-width:260px"><div class="info" id="rp-info"></div></div>
      </div>
      <div class="small muted" id="rp-legend" style="margin:8px 0"></div>
      <h3>Events <span class="muted small">(whole session; click to jump)</span></h3>
      <div class="events card" id="rp-events"></div>
    </div>`;
  const $ = id => host.querySelector("#" + id);
  const world = $("rp-world"), ego = $("rp-ego"), wc = world.getContext("2d"), ec = ego.getContext("2d");
  let D = null, A = null, path = null, i = 0, playing = false, speed = 1, last = 0, active = false;

  $("rp-session").innerHTML = "<option>Loading the sessions…</option>";
  function setSessions(list, current, labels) {
    const sel = $("rp-session");
    sel.innerHTML = list.map(s => `<option value="${esc(s.path)}">${esc(labels[s.path] || s.path)}${labels[s.path] ? ` · ${esc(s.kind)}` : ""}${s.summary ? ` · ${s.summary.steps} steps` : ""}${s.stale ? " · old schema" : ""}</option>`).join("");
    if (current) sel.value = current;
  }

  async function open(p, step = null) {
    path = p;
    $("rp-session").value = p;
    $("rp-msg").innerHTML = `<div class="muted">analyzing ${esc(p)}…</div>`;
    try { A = await api(`/api/session/analysis?path=${encodeURIComponent(p)}`); }
    catch (e) { $("rp-msg").innerHTML = `<div class="badge bad">${esc(e.message)}</div>`; return; }
    await loadWindow(step == null ? 0 : Math.max(0, step - LEAD), step);
  }

  async function loadWindow(start, focus = null) {
    $("rp-msg").innerHTML = `<div class="muted">loading steps ${start}…${start + WINDOW}</div>`;
    try {
      D = await api(`/api/session/replay?path=${encodeURIComponent(path)}&start=${start}&steps=${WINDOW}`);
    } catch (e) {
      if (e.status === 409) {
        $("rp-msg").innerHTML = `<div class="card"><b>This session uses an older schema.</b> <span class="muted">${esc(e.message)}</span>
          <div style="margin-top:8px"><button class="primary" id="rp-reenc">Re-encode it</button> <span class="muted small">writes a -v copy; the original is untouched</span></div></div>`;
        $("rp-reenc").onclick = () => onReencode(path);
      } else $("rp-msg").innerHTML = `<div class="badge bad">${esc(e.message)}</div>`;
      $("rp-main").hidden = true;
      return;
    }
    $("rp-msg").innerHTML = "";
    $("rp-main").hidden = false;
    if (!D.frames.length) { $("rp-msg").innerHTML = `<div class="muted">no steps in this window</div>`; return; }
    ego.width = D.win[0] * PX; ego.height = D.win[1] * PX;
    const sl = $("rp-slider"); sl.max = D.frames.length - 1;
    i = focus == null ? 0 : Math.min(Math.max(focus - D.start, 0), D.frames.length - 1);
    $("rp-legend").innerHTML = D.channels.map((c, k) => `<span class="chip"><i style="background:${COLORS[k + 1]}"></i>${esc(c)}</span>`).join(" ")
      + ` <span class="chip"><i style="background:#2e86de"></i>player</span> <span class="chip"><i style="background:#e74c3c"></i>enemy</span>`
      + ` <span class="chip"><i style="background:#8e44ad"></i>projectile</span> <span class="chip"><i style="background:#27ae60"></i>creep/laser</span>`;
    drawTimeline(); drawMarks(); drawEvents(); draw();
  }

  function total() { return Math.max(A?.summary?.steps || 0, D ? D.start + D.frames.length : 0, 1); }

  function drawTimeline() {
    const tl = $("rp-tl"), T = total();
    const pct = s => (s / T * 100).toFixed(3) + "%";
    tl.innerHTML = `<div class="win" style="left:${pct(D.start)};width:${pct(D.frames.length)}"></div>`
      + (A?.timeline || []).map(e => `<div class="mk ${e.kind}" style="left:${pct(e.i)}"></div>`).join("")
      + `<div class="cursor" id="rp-cur"></div>`;
    $("rp-window").textContent = `steps ${D.start}–${D.start + D.frames.length - 1} of ${T}`;
  }

  function drawMarks() {
    const n = D.frames.length;
    $("rp-marks").innerHTML = (A?.hits || []).filter(h => h.i >= D.start && h.i < D.start + n)
      .map(h => `<span style="left:${((h.i - D.start) / Math.max(n - 1, 1) * 100).toFixed(2)}%" title="${esc(h.src)}"></span>`).join("");
  }

  function drawEvents() {
    const evs = A?.timeline || [];
    $("rp-events").innerHTML = evs.map((e, k) => `<div data-k="${k}" data-i="${e.i}">step ${e.i}: ${esc(e.text)}</div>`).join("") || `<div class="muted">no events</div>`;
    $("rp-events").onclick = ev => { const d = ev.target.closest("[data-i]"); if (d) jump(+d.dataset.i); };
  }

  function jump(step) {
    if (D && step >= D.start && step < D.start + D.frames.length) { i = step - D.start; draw(); return; }
    loadWindow(Math.max(0, step - LEAD), step);
  }

  $("rp-tl").onclick = ev => {
    const r = $("rp-tl").getBoundingClientRect();
    jump(Math.round((ev.clientX - r.left) / r.width * total()));
  };
  $("rp-load").onclick = () => open($("rp-session").value);
  $("rp-play").onclick = () => { playing = !playing; $("rp-play").textContent = playing ? "Pause" : "Play"; };
  $("rp-prev").onclick = () => step(-1);
  $("rp-next").onclick = () => step(1);
  $("rp-slider").oninput = () => { i = +$("rp-slider").value; draw(); };
  $("rp-hitnext").onclick = () => { const s = D.start + i; const h = (A?.hits || []).find(h => h.i > s + 1); if (h) jump(h.i); else toast("no later hit"); };
  $("rp-hitprev").onclick = () => { const s = D.start + i; const h = [...(A?.hits || [])].reverse().find(h => h.i < s - 1); if (h) jump(h.i); else toast("no earlier hit"); };

  function step(d) {
    if (!D) return;
    const s = D.start + i + d;
    if (s < 0 || s >= total()) return;
    if (i + d >= D.frames.length || i + d < 0) jump(s); else { i += d; draw(); }
  }

  document.addEventListener("keydown", e => {
    if (!active || !D || /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || "")) return;
    if (e.key === " ") { e.preventDefault(); $("rp-play").click(); }
    else if (e.key === "ArrowRight") step(1);
    else if (e.key === "ArrowLeft") step(-1);
    else if (e.key === "]") { speed = Math.min(8, speed * 2); draw(); }
    else if (e.key === "[") { speed = Math.max(0.25, speed / 2); draw(); }
  });

  function tick(t) {
    if (active && playing && D && t - last > 1000 / (15 * speed)) {
      last = t;
      if (i < D.frames.length - 1) { i++; draw(); }
      else if (D.start + D.frames.length < total()) { const s = D.start + D.frames.length; loadWindow(s, s); }
      else { playing = false; $("rp-play").textContent = "Play"; }
    }
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);

  // ---------------------------------------------------------------- drawing
  function circle(c, x, y, r, fill, stroke) { c.beginPath(); c.arc(x, y, Math.max(r, 1.5), 0, 7); if (fill) { c.fillStyle = fill; c.fill(); } if (stroke) { c.strokeStyle = stroke; c.stroke(); } }
  function arrow(c, x, y, dx, dy, len, color) { if (!dx && !dy) return; const n = Math.hypot(dx, dy); c.strokeStyle = color; c.lineWidth = 2; c.beginPath(); c.moveTo(x, y); c.lineTo(x + dx / n * len, y + dy / n * len); c.stroke(); c.lineWidth = 1; }

  function drawWorld(fr) {
    const g = D.grids[fr.g]; if (!g) { wc.clearRect(0, 0, world.width, world.height); return; }
    if (world.width !== g.w * PX) { world.width = g.w * PX; world.height = g.h * PX; }
    for (let r = 0; r < g.h; r++) for (let c = 0; c < g.w; c++) { wc.fillStyle = COLORS[g.cells[r][c]]; wc.fillRect(c * PX, r * PX, PX, PX); }
    const s = PX / D.tile, X = x => (x - g.g0[0]) * s + PX / 2, Y = y => (y - g.g0[1]) * s + PX / 2;
    fr.cr.forEach(o => circle(wc, X(o[0]), Y(o[1]), o[2] * s, "rgba(39,174,96,.35)"));
    fr.la.forEach(o => { wc.strokeStyle = "rgba(39,174,96,.8)"; wc.lineWidth = Math.max(2, o[4] * s); wc.beginPath(); wc.moveTo(X(o[0]), Y(o[1])); wc.lineTo(X(o[2]), Y(o[3])); wc.stroke(); wc.lineWidth = 1; });
    fr.pk.forEach(o => { wc.fillStyle = "#f1c40f"; wc.fillRect(X(o[0]) - 3, Y(o[1]) - 3, 6, 6); });
    (fr.bo || []).forEach(o => circle(wc, X(o[0]), Y(o[1]), 7, o[2] ? "#555" : "#111", "#f39c12"));
    fr.n.forEach(o => circle(wc, X(o[0]), Y(o[1]), o[2] * s, o[4] === 33 ? "#e67e22" : (o[3] ? "#e74c3c" : "rgba(231,76,60,.3)"), "#600"));
    fr.tr.forEach(o => circle(wc, X(o[0]), Y(o[1]), 3, "#74b9ff"));
    fr.pr.forEach(o => { circle(wc, X(o[0]), Y(o[1]), o[2] * s, "#8e44ad"); arrow(wc, X(o[0]), Y(o[1]), o[3], o[4], 10, "#8e44ad"); });
    circle(wc, X(fr.p[0]), Y(fr.p[1]), fr.p[2] * s + 2, fr.if > 0 ? "#9ecbf0" : "#2e86de", "#123");
    const mv = ARROW[D.move[fr.a[0]]], sh = ARROW[D.shoot[fr.a[1]]];
    if (mv) arrow(wc, X(fr.p[0]), Y(fr.p[1]), mv[0], mv[1], 22, "#1b4f72");
    if (sh) arrow(wc, X(fr.p[0]), Y(fr.p[1]), sh[0], sh[1], 16, "#d35400");
  }

  function drawEgo(fr) {
    const [W, H] = D.win;
    for (let r = 0; r < H; r++) for (let c = 0; c < W; c++) { ec.fillStyle = COLORS[fr.win[r][c]]; ec.fillRect(c * PX, r * PX, PX, PX); }
    const off = fr.off || [0, 0], cx = (Math.floor(W / 2) + .5 + off[0]) * PX, cy = (Math.floor(H / 2) + .5 + off[1]) * PX;
    ec.strokeStyle = "rgba(0,0,0,.15)";
    for (let c = 0; c <= W; c++) { ec.beginPath(); ec.moveTo(c * PX, 0); ec.lineTo(c * PX, H * PX); ec.stroke(); }
    for (let r = 0; r <= H; r++) { ec.beginPath(); ec.moveTo(0, r * PX); ec.lineTo(W * PX, r * PX); ec.stroke(); }
    fr.eh.forEach(h => {
      const [isC, isL, isB, dx, dy, co, si, len, rad, age, isE] = h; void isL;
      if (isE) circle(ec, cx + dx * PX, cy + dy * PX, Math.max(rad, .2) * PX, "rgba(230,126,34,.35)", "#d35400");
      else if (isB) { circle(ec, cx + dx * PX, cy + dy * PX, rad * PX, `rgba(243,156,18,${.12 + .4 * age})`, "#f39c12"); circle(ec, cx + dx * PX, cy + dy * PX, 7, "#111"); }
      else if (isC) circle(ec, cx + dx * PX, cy + dy * PX, rad * PX, "rgba(39,174,96,.35)");
      else { ec.strokeStyle = "rgba(39,174,96,.8)"; ec.lineWidth = Math.max(2, rad * 2 * PX); ec.beginPath(); ec.moveTo(cx + dx * PX, cy + dy * PX); ec.lineTo(cx + (dx + co * len) * PX, cy + (dy + si * len) * PX); ec.stroke(); ec.lineWidth = 1; }
    });
    fr.e.forEach((e, k) => { circle(ec, cx + e[0] * PX, cy + e[1] * PX, e[2] * PX, e[4] ? "rgba(231,76,60,.3)" : "#e74c3c", e[5] ? "#f1c40f" : e[3] ? "#000" : "#600"); ec.fillStyle = "#fff"; ec.font = "9px sans-serif"; ec.fillText(k, cx + e[0] * PX - 3, cy + e[1] * PX + 3); });
    fr.ep.forEach(p => { circle(ec, cx + p[0] * PX, cy + p[1] * PX, p[4] * PX, "#8e44ad"); arrow(ec, cx + p[0] * PX, cy + p[1] * PX, p[2], p[3], 10, "#8e44ad"); });
    circle(ec, cx, cy, PX * .3, "#2e86de", "#123");
  }

  function draw() {
    const fr = D.frames[i]; if (!fr) return;
    $("rp-slider").value = i;
    drawWorld(fr); drawEgo(fr);
    const s = D.start + i;
    const near = (A?.hits || []).filter(h => Math.abs(h.i - s) <= 15).map(h => `\nHIT      ${h.src} (${h.mode}, ${h.class})`).join("");
    $("rp-info").textContent =
`step     ${s}  (frame ${fr.f})
room     ${fr.room}
hearts   red ${fr.hp[0] / 2}  soul ${fr.hp[1] / 2}  black ${fr.hp[2] / 2}
iframes  ${fr.if}
action   move ${D.move[fr.a[0]]}  shoot ${D.shoot[fr.a[1]]}  (${fr.ctl ? "agent" : "human"})
raw      npcs ${fr.n.length}  proj ${fr.pr.length}  lasers ${fr.la.length}  creep ${fr.cr.length}
slots    enemies ${fr.e.length}/16  proj ${fr.ep.length}/32  hazards ${fr.eh.length}/8
lua ms   build ${fr.ms[0]}  wait ${fr.ms[1]}${near}`;
    const cur = $("rp-cur"); if (cur) cur.style.left = (s / total() * 100).toFixed(3) + "%";
    $("rp-speed").textContent = `speed ${speed}x`;
    const evs = $("rp-events");
    evs.querySelectorAll(".cur").forEach(d => d.classList.remove("cur"));
    let first = null;
    evs.querySelectorAll("[data-i]").forEach(d => { if (Math.abs(+d.dataset.i - s) < 8) { d.classList.add("cur"); first = first || d; } });
    if (first && playing) first.scrollIntoView({ block: "nearest" });
  }

  return { open, setSessions, setActive(v) { active = v; if (!v) playing = false; }, get path() { return path; } };
}
