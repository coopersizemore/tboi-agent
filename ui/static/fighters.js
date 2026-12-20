// Fighters (who plays: human, scripted, or a training run) and the one selection
// every tab shares. The selection is saved in localStorage; charts show only the
// selected fighters, and only they get a categorical color (the palette has 8
// slots, so with 20 policies "everyone" means mostly grey bars).
import { colorFor, setColorOrder } from "./charts.js";
import { esc } from "./md.js";

const KEY = "tboi.fighters.v1";
const KINDS = [["human", "Human"], ["scripted", "Scripted"], ["ppo", "PPO"], ["bc", "BC"], ["other", "Other"]];
const MAX_COLORS = 8;
let ALL = [];                      // [{name, algo, archived, mtime}] newest run first
let focus = new Set();
const pickers = new Set();         // hosts to re-render on change
const listeners = new Set();

export async function initFighters(api) {
  try { ALL = await api("/api/fighters"); } catch { ALL = [{ name: "human", algo: "human" }, { name: "scripted", algo: "scripted" }]; }
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY) || "null"); } catch { /* bad json */ }
  focus = new Set(Array.isArray(saved) ? saved : defaults());
  applyColors();
  renderPickers();
}

// Names seen in data that no run folder knows (e.g. a deleted run): listed as "other".
export function noteFighters(names) {
  let added = false;
  for (const n of names) {
    if (n && !ALL.some(f => f.name === n)) { ALL.push({ name: n, algo: "other", archived: true, mtime: 0 }); added = true; }
  }
  if (added) renderPickers();
}

export const algoOf = name => ALL.find(f => f.name === name)?.algo || "other";
export const isFocused = name => focus.has(name);
export const focused = () => ALL.filter(f => focus.has(f.name)).map(f => f.name);
export function onFocusChange(fn) { listeners.add(fn); }

function defaults() {
  // human, scripted, the 3 newest PPO runs and the newest BC run (live ones only)
  const live = algo => ALL.filter(f => f.algo === algo && !f.archived).map(f => f.name);
  return ["human", "scripted", ...live("ppo").slice(0, 3), ...live("bc").slice(0, 1)];
}

function applyColors() {
  // human and scripted keep slots 1 and 2; the selected runs take the rest in list order
  setColorOrder(focused().filter(n => n !== "human" && n !== "scripted"));
}

function setFocus(names) {
  focus = new Set(names);
  localStorage.setItem(KEY, JSON.stringify([...focus]));
  applyColors();
  renderPickers();
  listeners.forEach(fn => fn());
}

// A filter for tables: "" any, "*" the selected fighters, or one fighter's name.
// `players` is the set of fighters of one row (a session's players, an eval's fighter).
export function matchFilter(value, players) {
  if (!value) return true;
  if (value === "*") return players.some(p => focus.has(p));
  return players.includes(value);
}
export function filterOptions(names, current) {
  const seen = ALL.filter(f => names.has(f.name)).map(f => f.name);
  return `<option value="">any fighter</option><option value="*" ${current === "*" ? "selected" : ""}>selected fighters</option>` +
    KINDS.map(([k, label]) => {
      const ns = seen.filter(n => algoOf(n) === k);
      return ns.length ? `<optgroup label="${label}">${ns.map(n => `<option ${n === current ? "selected" : ""}>${esc(n)}</option>`).join("")}</optgroup>` : "";
    }).join("");
}

// ------------------------------------------------------------------ picker
export function picker(host) {
  pickers.add(host);
  host.classList.add("picker");
  host.onclick = e => {
    const b = e.target.closest("[data-f]");
    if (b) {
      const n = b.dataset.f;
      if (e.shiftKey) setFocus([n]);                       // shift-click: only this one
      else setFocus(focus.has(n) ? [...focus].filter(x => x !== n) : [...focus, n]);
      return;
    }
    const a = e.target.closest("[data-pk]")?.dataset.pk;
    if (a === "default") setFocus(defaults());
    else if (a === "none") setFocus([]);
    else if (a?.startsWith("kind:")) {
      const k = a.slice(5), ns = ALL.filter(f => f.algo === k && !f.archived).map(f => f.name);
      const all = ns.every(n => focus.has(n));
      setFocus(all ? [...focus].filter(n => !ns.includes(n)) : [...new Set([...focus, ...ns])]);
    }
  };
  render(host);
}

function renderPickers() { pickers.forEach(h => (h.isConnected ? render(h) : pickers.delete(h))); }

function render(host) {
  const open = host.querySelector("details")?.open;
  const btn = f => {
    const on = focus.has(f.name);
    return `<button class="pk ${on ? "on" : ""}" data-f="${esc(f.name)}" title="${on ? "hide" : "show"} ${esc(f.name)} (shift-click: only this one)">` +
      `<i style="background:${on ? colorFor(f.name) : "transparent"}"></i>${esc(f.name)}</button>`;
  };
  const groups = KINDS.map(([k, label]) => {
    const live = ALL.filter(f => f.algo === k && !f.archived);
    if (!live.length) return "";
    const head = k === "human" || k === "scripted" ? ""
      : live.length > 1 ? `<button class="pk-kind" data-pk="kind:${k}" title="toggle every ${label} run">${label}</button>`
      : `<span class="pk-kind">${label}</span>`;
    return `<span class="pk-group">${head}${live.map(btn).join("")}</span>`;
  }).join("");
  const old = ALL.filter(f => f.archived);
  const oldOn = old.filter(f => focus.has(f.name)).length;
  const n = focus.size;
  host.innerHTML = `<div class="pk-row"><b class="pk-title">Fighters</b>${groups}
      <span class="pk-actions"><button class="link" data-pk="default">default</button><button class="link" data-pk="none">clear</button></span></div>
    ${old.length ? `<details ${open ? "open" : ""}><summary class="small">archived and older runs (${old.length}${oldOn ? `, ${oldOn} shown` : ""})</summary><div class="pk-row">${old.map(btn).join("")}</div></details>` : ""}
    ${n > MAX_COLORS ? `<div class="small" style="color:var(--warn)">${n} selected: only ${MAX_COLORS} get their own color, the rest are grey.</div>` : ""}`;
}
