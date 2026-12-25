"""A page to review the bot's strategic choices blind (TASKS V7).

    python -m tools.review_page data/eval/<ts>... [--replay] [--n 100] [--out review.html]

Picks about N choices that matter (items, deals, special rooms, bombs and keys; hardly any "which
room next") from sessions with a decision log, and writes one HTML file to open in a browser. You
choose first; then it shows what the bot chose and why. Answers stay in the browser, and a button
saves them as JSON. `--replay` lets today's rules decide on the logged situations instead
(tools/decisions.py): slow, some minutes per session.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from agent.item_values import ItemValues
from agent.world import HIDDEN
from tools.decisions import read, replay

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "eval" / "catalog" / "catalog.json"
STAGES = ["", "Basement I", "Basement II", "Caves I", "Caves II", "Depths I", "Depths II",
          "Womb I", "Womb II", "Blue Womb", "Sheol / Cathedral", "Dark Room / Chest"]
ROOMS = {1: "a normal room", 2: "the shop", 3: "an error room", 4: "the treasure room",
         5: "the boss room", 6: "a miniboss room", 7: "a secret room", 8: "a super secret room",
         9: "the arcade", 10: "the curse room", 11: "the challenge room", 12: "the library",
         13: "the sacrifice room", 14: "the devil room", 15: "the angel room", 16: "a crawl space",
         17: "the boss rush", 18: "the bedroom", 19: "the dirty bedroom", 20: "the vault",
         21: "a dice room", 22: "a black market", 24: "the planetarium"}
MACHINES = {1: "slot machine", 2: "blood donation machine", 3: "fortune teller", 4: "beggar",
            5: "devil beggar", 6: "shell game", 7: "key beggar", 9: "bomb beggar",
            10: "restock machine", 13: "battery beggar", 17: "confessional"}
SMALL = {"heart": "a heart", "key": "a key", "bomb": "a bomb", "battery": "a battery",
         "pill": "a pill", "card": "a card", "trinket": "a trinket", "grab_bag": "a sack"}
COSTS = {"coins": "coin", "bombs": "bomb", "keys": "key", "containers": "heart container",
         "soul_hearts": "soul heart"}
# How many of each kind out of 100.
SHARE = {"deal": 16, "shop": 14, "pedestal": 24, "curse": 9, "sacrifice": 4, "challenge": 5,
         "special": 6, "machine": 5, "loot": 7, "secret": 4, "way": 4, "use": 2}
TITLES = {"deal": "Paying with health", "shop": "Shop", "pedestal": "Item", "use": "Active item",
          "curse": "Curse room", "sacrifice": "Sacrifice room", "challenge": "Challenge room",
          "special": "Special room", "machine": "Machine or beggar", "loot": "Bombs and keys",
          "secret": "Secret room", "way": "Where next"}

ASKED = {"curse": 10, "sacrifice": 13, "challenge": 11}
WHYS = {**{e: "of what is left to do here, this comes first in his order" for e in
           ("shop", "hearts", "room", "bedroom", "chest", "stone", "reach", "block", "tinted",
            "secret", "wall", "play", "wreck", "keeper", "machine", "deal")},
        "boss": "nothing else on this floor is worth the trip to him",
        "down": "nothing else on this floor is worth the trip to him",
        "nothing due": "none of his rules says to use it now"}


def names() -> dict[int, str]:
    items = json.loads(CATALOG.read_text(encoding="utf-8"))["items"]
    return {i["id"]: i["name"].strip("#").removesuffix("_NAME").replace("_", " ").title()
            for i in items}


class Words:
    def __init__(self) -> None:
        self.names, self.values = names(), ItemValues.load()

    def item(self, item: int | None) -> str:
        if item in (None, 0, HIDDEN):
            return "an unknown item (?)" if item != 0 else "nothing"
        return self.names.get(item, f"item {item}")

    def about(self, item: int | None) -> str:
        return self.values.items[item][2] if item in self.values.items else ""

    @staticmethod
    def hearts(half: int) -> str:
        return f"{half // 2}{'½' if half % 2 else ''}" if half != 1 else "½"

    def cost(self, o: dict) -> str:
        out = []
        for what, n in (o.get("cost") or {}).items():
            if what in ("health", "hearts"):
                out.append(f"{self.hearts(n)} heart{'s' if n > 2 else ''} of health")
            elif what == "spikes":
                out.append("a walk over spikes")
            else:
                out.append(f"{n} {COSTS.get(what, what)}{'s' if n != 1 else ''}")
        return ", ".join(out)

    def option(self, d: dict, o: dict) -> tuple[str, str]:
        """(what the button says, a note under it)."""
        a, skill = o["args"], o["skill"]
        errand, kind = a.get("errand"), d["kind"]
        far = f", {a['dist']} rooms away" if a.get("dist", 0) > 1 else ""
        if kind == "offer" and skill == "buy":
            f = d["state"]["offers"][a["offer"]]
            if f["what"] == "item":
                return f"Buy {self.item(f['id'])}", ""
            if "red" in f:
                kinds = [f"{self.hearts(f[k])} {k}" for k in ("red", "soul") if f[k]]
                return f"Buy hearts ({' and '.join(kinds)})", ""
            return f"Buy {SMALL.get(f['what'], f['what'])}", ""
        if skill == "take":
            drops = a.get("drops")
            return f"Take {self.item(a['item'])}", f"drops {self.item(drops)}" if drops else ""
        if skill in ("reroll", "spin"):
            return f"Use {self.item(a['with'])} on what is here", ""
        if skill == "use":
            what = a.get("active")
            return f"Use {self.item(what) if what else 'the card or pill'} now", ""
        if skill == "leave":
            return "Leave it" if kind == "pedestal" else "Buy nothing (more)", ""
        if skill == "hold":
            return "Keep it for later", ""
        if skill == "trapdoor":
            return "Go down to the next floor", ""
        if skill == "beam":
            return "Take the light up to the Cathedral", ""
        if skill == "finish":
            return "Walk into the big chest", ""
        if skill == "climb":
            return "Climb out", ""
        if skill == "wait":
            return "None of these / wait", ""
        if skill == "tap":
            return "Step on the sacrifice spikes", ""
        room = ROOMS.get(a.get("type"), "a room")
        if errand == "secret":
            if "boss" in a:
                return f"Bomb a wall to look for the super secret room{far}", \
                    f"map cells from there to the boss room: {a['boss']}"
            return f"Bomb a wall to look for a secret room{far}", \
                f"known rooms touching that spot: {a['touching']}"
        if errand == "hearts":
            return f"Fetch hearts left behind{far}", ""
        if errand in ("room", "bedroom"):
            return f"Go into {room}{far}", ""
        if errand == "wall":
            return f"Bomb a way into {room} from a secret room{far}", ""
        if errand in ("shop", "deal"):
            return f"Go to {room}{far}", "he has seen what is in it" if a.get("seen") else ""
        if errand == "tinted":
            return f"Bomb a tinted rock{far}", ""
        if errand == "keeper":
            return f"Bomb the shopkeeper{far}", ""
        if errand in ("play", "wreck", "machine"):
            what = MACHINES.get(a.get("machine"), "donation machine" if errand == "machine"
                                else "machine")
            return f"{'Play' if errand == 'play' else 'Bomb'} the {what}{far}", ""
        if errand == "chest":
            return f"Open a chest{far}", ""
        if errand in ("stone", "reach", "block"):
            what = {"stone": "Bomb open a stone chest", "block": "Open the key block",
                    "reach": "Bomb the way to a pickup"}[errand]
            return what + far, f"worth about {a['worth']:g} points" if "worth" in a else ""
        if a.get("type") == 5:
            return f"Go to the boss room{far}", "already beaten" if a.get("clear") else ""
        if a.get("type") in (2, 4, 24):
            return f"Go to {room}{far}", ""
        return "Explore: the next unknown room", ""

    def scene(self, d: dict) -> list[str]:
        s, out = d["state"], []
        if s.get("stage"):
            stage = int(s["stage"])
            out.append(f"Floor {stage}: {STAGES[min(stage, len(STAGES) - 1)]}")
        if "type" in s:
            out.append(f"He is in {ROOMS.get(s['type'], 'a room')}")
        if "hearts" in s:
            text = f"{self.hearts(s['hearts'])} of {s['max_hearts'] // 2} red hearts"
            if s.get("soul"):
                text += f", {self.hearts(s['soul'])} soul"
            bone = s.get("bone", s.get("health", 0) - s["hearts"] - s.get("soul", 0))
            if bone > 0:
                text += f", {bone} bone"
            out.append(text)
        elif "health" in s:
            out.append(f"{self.hearts(s['health'])} hearts in total")
        for k, one in (("coins", "coin"), ("bombs", "bomb"), ("keys", "key")):
            if k in s:
                n = s[k]
                out.append(f"99 {one}s (golden)" if n >= 99 and k != "coins"
                           else f"{n} {one}{'s' if n != 1 else ''}")
        held = s.get("held", s.get("active"))
        if held:
            out.append(f"Holds {self.item(held)}")
        return out


def kind_of(d: dict) -> str | None:
    """Which share a choice belongs to; None: not worth anyone's time."""
    s, opts, chosen = d["state"], d["options"], d["options"][d["choice"]]
    if len(opts) < 2:
        return None
    if d["kind"] == "offer":
        health = any(o["price"] < 0 and o["price"] != -1000 for o in s["offers"])
        return "deal" if health else "shop"
    if d["kind"] in ("pedestal", "use"):
        return d["kind"]
    if s["phase"] == "save" and not chosen["args"].get("errand"):
        return None                                  # still exploring: errands come later
    kinds = {o["args"].get("type") for o in opts if o["args"].get("errand") == "room"}
    errand = chosen["args"].get("errand")
    if errand in ("chest", "stone", "reach", "block", "tinted", "wall"):
        return "loot"
    if errand == "secret":
        return "secret"
    if errand in ("play", "wreck") or any(o["args"].get("errand") == "play" for o in opts):
        return "machine"
    return "special" if kinds else "way" if len(opts) > 3 else None


def same(d: dict) -> tuple:
    """Choices alike in this are asked about once."""
    s, kind = d["state"], kind_of(d)
    if d["kind"] == "offer":
        return d["run"], "offer", s["room"], s["stage"]
    if d["kind"] == "pedestal":
        return d["run"], "pedestal", s["room"], s["stage"]
    if d["kind"] == "use":
        return d["run"], "use", str(d["options"][0]["args"])
    if kind in ("loot", "machine", "secret"):
        return d["run"], kind, s["stage"], s["room"]
    return d["run"], kind, s["stage"]


def pick(lines: list[dict], n: int, seed: int = 0) -> list[dict]:
    rng, pools = random.Random(seed), {k: {} for k in SHARE}
    made = [d for d in lines if d["t"] == "decision"]
    rng.shuffle(made)
    for d in made:
        kind = kind_of(d)
        if kind is not None:
            pools[kind].setdefault(same(d), d)
        if d["kind"] == "route" and d["state"]["phase"] != "save":
            for name, t in ASKED.items():
                if any(o["args"].get("errand") == "room" and o["args"]["type"] == t
                       for o in d["options"]):
                    pools[name].setdefault((d["run"], d["state"]["stage"]), d)
    pools = {k: list(v.values()) for k, v in pools.items()}
    for name, t in ASKED.items():                    # as many he'd go into as not
        yes, no = [], []
        for d in pools[name]:
            wanted = any(o["args"].get("type") == t and o["args"].get("wanted")
                         for o in d["options"])
            (yes if wanted else no).append(d)
        half = round(SHARE[name] * n / 200)
        pools[name] = yes[:half] + no[:half + 1] + yes[half:] + no[half + 1:]
    out = {k: v[:round(SHARE[k] * n / 100)] for k, v in pools.items()}
    spare = [(k, d) for k, v in pools.items() if k in ("deal", "pedestal", "shop", "curse", "loot")
             for d in v[len(out[k]):]]
    for k, d in spare[:max(0, n - sum(map(len, out.values())))]:
        out[k].append(d)
    return [{**d, "group": k} for k, v in out.items() for d in v]


def yes_no(d: dict, words: Words) -> dict:
    """A curse, sacrifice or challenge room: would he go in at all on this floor? On the menu it
    competes with errands that come first, which would hide the answer."""
    kind = ASKED[d["group"]]
    o = next(o for o in d["options"] if o["args"].get("errand") == "room"
             and o["args"]["type"] == kind)
    around = o["args"].get("around", 0)
    scene = words.scene(d)
    if around:
        scene.append(f"Red hearts lying on this floor: {words.hearts(around)}")
    where = ROOMS[kind]
    cost = words.cost(o) if kind != 13 else "1 heart per step on the spikes"
    uses = o["args"].get("for", "")
    why = "worth its price to him now" if o["args"]["wanted"] else "not worth it to him now"
    return {"group": TITLES[d["group"]], "scene": scene, "his": 0 if o["args"]["wanted"] else 1,
            "buttons": [{"text": f"Go into {where} before leaving this floor", "note": "",
                         "cost": cost},
                        {"text": f"Leave {where} alone", "note": "", "cost": ""}],
            "why": why + (f", {uses}" if kind == 13 else ""), "values": [],
            "where": f"{d['run']}, step {d.get('step')}, decision {d['id']}"}


def card(d: dict, words: Words) -> dict:
    """One choice as the page shows it: options that read the same are one button."""
    if d["group"] in ASKED:
        return yes_no(d, words)
    buttons, his = [], 0
    for i, o in enumerate(d["options"]):
        text, note = words.option(d, o)
        key = text.split(",")[0] if d["kind"] == "route" else text
        at = next((k for k, b in enumerate(buttons) if b["key"] == key), None)
        if at is None:
            at = len(buttons)
            buttons.append({"key": key, "text": text, "note": note, "cost": words.cost(o)})
        elif i == d["choice"]:
            buttons[at] |= {"text": text, "note": note, "cost": words.cost(o)}
        if i == d["choice"]:
            his = at
    values = []                                      # his view of the items, shown afterwards
    if d["kind"] in ("offer", "pedestal"):
        for it in d["state"].get("offers") or d["state"]["items"]:
            item = it.get("id") if "what" in it else it["item"]
            if "value" in it:
                about = words.about(item)
                values.append(f"{words.item(item)}: {it['value']}{f' ({about})' if about else ''}")
    scene = words.scene(d)
    if d["kind"] == "offer":
        there = {o["args"]["offer"] for o in d["options"] if o["skill"] == "buy"}
        out = [f"{words.item(f['id']) if f['what'] == 'item' else SMALL.get(f['what'], f['what'])}"
               + (f" ({f['price']} coins)" if f["price"] > 0 else "")
               for n, f in enumerate(d["state"]["offers"]) if n not in there]
        if out:
            scene.append("Out of his reach: " + ", ".join(out))
    return {"group": TITLES[d["group"]], "scene": scene, "buttons": buttons, "his": his,
            "why": WHYS.get(d["reason"], d["reason"]), "values": values,
            "where": f"{d['run']}, step {d.get('step')}, decision {d['id']}"}


# ruff: noqa: E501
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Review his choices</title>
<style>
:root{--bg:#f6f3ee;--card:#fff;--ink:#2a2522;--dim:#766d66;--line:#ddd5cb;--mark:#a3261d;--ok:#2f6b3c}
@media(prefers-color-scheme:dark){:root{--bg:#1b1816;--card:#262220;--ink:#eee7df;--dim:#a79d94;
--line:#423b36;--mark:#e8776d;--ok:#7fc08d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:17px/1.5 system-ui,sans-serif}main{max-width:720px;margin:0 auto;padding:24px 16px 80px}
header{display:flex;justify-content:space-between;gap:12px;color:var(--dim);font-size:15px}
h1{font-size:26px;margin:18px 0 6px}ul{margin:0 0 20px;padding:0;list-style:none;color:var(--dim)}
.o{display:block;width:100%;text-align:left;font:inherit;color:inherit;background:var(--card);
border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:8px 0;cursor:pointer}
.o:hover:enabled,.o:focus-visible{border-color:var(--ink);outline:none}.o small{display:block;color:var(--dim)}
.o b{float:right;font-weight:600;color:var(--mark);margin-left:12px}.o.mine{border:2px solid var(--ink)}
.o.his{border:2px solid var(--ok)}.o:disabled{cursor:default}
#after{border-top:1px solid var(--line);margin-top:18px;padding-top:14px}
textarea{width:100%;font:inherit;padding:10px;border:1px solid var(--line);border-radius:8px;
background:var(--card);color:inherit}nav{display:flex;gap:8px;margin-top:14px;flex-wrap:wrap}
nav button{font:inherit;padding:9px 16px;border-radius:8px;border:1px solid var(--line);
background:var(--card);color:inherit;cursor:pointer}nav .go{background:var(--ink);color:var(--bg)}
</style><main><header><span id="n"></span><span id="tally"></span></header>
<h1 id="t"></h1><ul id="s"></ul><div id="b"></div><div id="after"></div>
<nav><button id="back">Back</button><button id="next" class="go">Next</button>
<button id="save">Save my answers</button></nav></main>
<script>
const Q=__DATA__,KEY="review-__ID__";let A={};try{A=JSON.parse(localStorage.getItem(KEY))||{}}catch(e){}
let i=Q.findIndex((q,k)=>!(k in A));if(i<0)i=0;const $=id=>document.getElementById(id);
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x)e.textContent=x;return e};
function keep(){try{localStorage.setItem(KEY,JSON.stringify(A))}catch(e){}}
function show(){const q=Q[i],a=A[i];$("n").textContent=`${i+1} of ${Q.length}`;
const done=Object.keys(A).length,same=Object.entries(A).filter(([k,v])=>v.pick===Q[k].his).length;
$("tally").textContent=done?`${done} answered, same as his: ${same}`:"What would you do?";
$("t").textContent=q.group;$("s").replaceChildren(...q.scene.map(x=>el("li","",x)));
$("b").replaceChildren(...q.buttons.map((o,k)=>{const b=el("button","o");
if(o.cost)b.append(el("b","",o.cost));b.append(o.text);if(o.note)b.append(el("small","",o.note));
if(a){b.disabled=true;if(k===a.pick)b.classList.add("mine");if(k===q.his)b.classList.add("his")}
b.onclick=()=>{A[i]={pick:k,note:""};keep();show()};return b}));
const f=$("after");f.replaceChildren();f.hidden=!a;if(a){
f.append(el("p","",(a.pick===q.his?"He does the same: ":"He chooses: "+q.buttons[q.his].text+". His reason: ")+q.why+"."));
if(q.values.length){f.append(el("p","","What he thinks they are worth, from 0 to 10:"));
const u=el("ul");u.append(...q.values.map(x=>el("li","",x)));f.append(u)}
const n=el("textarea");n.rows=2;n.placeholder="Why, if you disagree (optional)";n.value=a.note;
n.oninput=()=>{a.note=n.value;keep()};f.append(n);
const r=el("button","o","Change my answer");r.onclick=()=>{delete A[i];keep();show()};f.append(r)}
$("back").disabled=i===0;$("next").disabled=i===Q.length-1}
$("back").onclick=()=>{i--;show()};$("next").onclick=()=>{i++;show()};
$("save").onclick=()=>{const out=Object.entries(A).map(([k,v])=>({n:+k+1,where:Q[k].where,kind:Q[k].group,
scene:Q[k].scene,mine:Q[k].buttons[v.pick].text,his:Q[k].buttons[Q[k].his].text,his_reason:Q[k].why,
agree:v.pick===Q[k].his,note:v.note}));const u=URL.createObjectURL(new Blob([JSON.stringify(out,null,1)],
{type:"application/json"}));const l=el("a");l.href=u;l.download="review-answers.json";l.click()};
onkeydown=e=>{if(e.target.tagName==="TEXTAREA")return;const k=+e.key-1;
if(!A[i]&&k>=0&&k<Q[i].buttons.length){A[i]={pick:k,note:""};keep();show()}
else if(e.key==="ArrowRight"&&i<Q.length-1){i++;show()}else if(e.key==="ArrowLeft"&&i>0){i--;show()}};
show()</script></html>"""


def page(cards: list[dict], name: str) -> str:
    data = json.dumps(cards, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.replace("__ID__", name).replace("__DATA__", data)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sessions", nargs="+", type=Path,
                   help="session folders, or decision logs (.jsonl)")
    p.add_argument("--replay", action="store_true", help="let today's rules decide")
    p.add_argument("--n", type=int, default=100)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, default=Path("review.html"))
    args = p.parse_args(argv)
    lines = []
    for path in args.sessions:
        if path.suffix == ".jsonl":
            some = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        else:
            some = replay(path) if args.replay else read(path)
        lines += [{**d, "run": f"{path.stem} run {d.get('episode')}"} for d in some]
    words = Words()
    cards = [card(d, words) for d in pick(lines, args.n, args.seed)]
    args.out.write_text(page(cards, args.out.stem), encoding="utf-8")
    print(f"{len(cards)} choices -> {args.out}")


if __name__ == "__main__":
    main()
