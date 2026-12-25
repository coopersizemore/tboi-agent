// Fighters (who plays: human, scripted, or a training run) and the one selection
// that decides whose names get a color: the training runs ticked on the Training page.
// Saved in localStorage. The Evals and Compare pages color what is in their charts.
import { setColorOrder } from "./charts.js";

const KEY = "tboi.fighters.v1";
let ALL = [];                      // [{name, algo, archived, mtime}] newest run first
let focus = new Set();

export async function initFighters(api) {
  try { ALL = await api("/api/fighters"); } catch { ALL = [{ name: "human", algo: "human" }, { name: "scripted", algo: "scripted" }]; }
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY) || "null"); } catch { /* bad json */ }
  focus = new Set(Array.isArray(saved) ? saved : defaults());
  applyColors();
}

export const isFocused = name => focus.has(name);

function defaults() {
  // human, scripted, the 3 newest PPO runs and the newest BC run (live ones only)
  const live = algo => ALL.filter(f => f.algo === algo && !f.archived).map(f => f.name);
  return ["human", "scripted", ...live("ppo").slice(0, 3), ...live("bc").slice(0, 1)];
}

function applyColors() {
  // human and scripted keep slots 1 and 2
  setColorOrder([...focus].filter(n => n !== "human" && n !== "scripted"));
}

export function setFocus(names) {
  focus = new Set(names);
  localStorage.setItem(KEY, JSON.stringify([...focus]));
  applyColors();
}

