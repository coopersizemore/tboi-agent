// Helpers every page uses.
import { colorFor } from "./charts.js";
import { esc } from "./md.js";

export async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || msg; } catch { /* not json */ }
    const e = new Error(msg); e.status = r.status; throw e;
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}
export const post = (url, body) => api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
let toastTimer;
export function toast(msg, error = false) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.className = "toast" + (error ? " error" : ""); t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, error ? 6000 : 2500);
}
export const pct = v => v == null ? "–" : (v * 100).toFixed(0) + "%";
export const num = (v, d = 2) => v == null ? "–" : (+v).toFixed(d);
export const signed = (v, d = 2) => v == null ? "–" : (v > 0 ? "+" : "") + (+v).toFixed(d);
export const ago = t => { const s = Date.now() / 1000 - t; return s < 60 ? `${s | 0}s ago` : s < 3600 ? `${s / 60 | 0}m ago` : s < 86400 ? `${s / 3600 | 0}h ago` : new Date(t * 1000).toLocaleString(); };
export const dur = (a, b) => { const s = ((b || Date.now() / 1000) - a) | 0; return s < 60 ? `${s}s` : s < 3600 ? `${s / 60 | 0}m ${s % 60}s` : `${s / 3600 | 0}h ${(s % 3600) / 60 | 0}m`; };
export const tile = (k, v, title = "") => `<div class="tile"${title ? ` title="${esc(title)}"` : ""}><div class="v">${esc(v)}</div><div class="k">${esc(k)}</div></div>`;
export const chip = (name, share) => `<span class="chip"><i style="background:${colorFor(name)}"></i>${esc(name)}${share != null ? ` <span class="share">${share}</span>` : ""}</span>`;
export const q = v => encodeURIComponent(v);
// A session's players, most steps first, with each one's share when there are several.
export function playerChips(players) {
  const tot = Object.values(players).reduce((a, b) => a + b, 0) || 1;
  const es = Object.entries(players).sort((a, b) => b[1] - a[1]);
  return es.map(([n, v]) => chip(n, es.length > 1 ? (v / tot < 0.01 ? "<1%" : v / tot > 0.99 ? ">99%" : pct(v / tot)) : null)).join(" ");
}
export function go(tab, params = {}) {
  const s = new URLSearchParams(params).toString(), h = "#" + tab + (s ? "?" + s : "");
  if (location.hash === h) window.dispatchEvent(new HashChangeEvent("hashchange")); else location.hash = h;
}
export const runPreset = (cmd, values) => go("run", { cmd, values: JSON.stringify(values) });

// ------------------------------------------------------------------ groups (ui/groups.py)
// One group is one bot in one eval on one version of the code.
export const EVALS = { endless: "Endless runs", gauntlet: "Gauntlet", basement: "Basement floors", deep: "Deep runs", "rooms-wide": "Room check (rooms-wide)" };
export const evalTitle = e => EVALS[e] || e;
export const MAIN = { floors: "mean stage reached", gauntlet: "rooms cleared of 8", rooms: "hits per room" };
// The name in lists and legends; the date only when the same bot is there twice.
export function groupName(g, all = []) {
  const twin = all.some(x => x.id !== g.id && x.eval === g.eval && x.fighter === g.fighter && x.layer === g.layer);
  return g.fighter + (g.layer ? " + strategy" : "") + (twin ? ` (${g.first.slice(5, 10)})` : "");
}

// A p-value, bold when it is below the usual limit.
export const pval = p => p == null ? "–" : p < 0.001 ? "<b>&lt;0.001</b>" : p < 0.05 ? `<b>${p.toFixed(3)}</b>` : p.toFixed(3);
