"""FastAPI app: the JSON API and the static page (ui/static/).

Bound to 127.0.0.1 only (see ui/__main__.py): it can start processes.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from bridge import schema as S
from bridge.games import PORTS
from eval import evalq
from ui import analysis, archived, catalog, groups
from ui.commands import BY_ID, COMMANDS, display
from ui.jobs import JobManager

STATIC = Path(__file__).parent / "static"
JsonBody = Annotated[dict, Body()]
SESSION_ROOTS = tuple(f"data/{k}" for k in catalog.SESSION_KINDS)
EVAL_ROOTS = ("eval/results", "eval/baselines")


def static_version() -> str:
    """Changes whenever a script or the stylesheet does."""
    digest = hashlib.sha1()
    for f in sorted(STATIC.iterdir()):
        if f.is_file():
            digest.update(f.name.encode() + f.read_bytes())
    return digest.hexdigest()[:10]


def create_app(jobs: JobManager | None = None, queue: evalq.Store | None = None) -> FastAPI:
    store = queue or evalq.Store()
    manager = jobs or JobManager(queue=store)

    @asynccontextmanager
    async def lifespan(_app):
        yield
        manager.stop_all()

    app = FastAPI(title="Isaac Agent dashboard", lifespan=lifespan)
    app.state.jobs = manager
    # The version in the path carries over to the scripts' own imports ("./charts.js"), so a
    # browser can't load a copy it stored before an update: one old script blanks the page.
    app.mount("/static/{version}", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def check_for_newer(request, call_next):
        """The page itself has no version in its address: the browser must ask for it. And an
        edit of eval/protocols.toml counts from the next request, without a restart."""
        if request.url.path.startswith("/api/") and (news := store.refresh()):
            print(news, flush=True)
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    def session_path(path: str) -> Path:
        try:
            p = catalog.resolve(path, SESSION_ROOTS)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        if not p.is_dir():
            raise HTTPException(404, f"no session {path}")
        return p

    @app.get("/")
    def index():
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace('"/static/', f'"/static/{static_version()}/'))

    # ------------------------------------------------------------ commands, jobs

    @app.get("/api/commands")
    def commands():
        return {"commands": [c.to_json() for c in COMMANDS], "schema_version": S.SCHEMA_VERSION}

    @app.get("/api/options")
    def options():
        """The choices of the forms' lists: apart, because collecting them takes seconds."""
        return catalog.options()

    @app.post("/api/preview")
    def preview(body: JsonBody):
        cmd = BY_ID.get(body.get("command", ""))
        if cmd is None:
            raise HTTPException(404, "unknown command")
        try:
            return {"display": display(cmd, body.get("values") or {}), "error": None}
        except ValueError as e:
            return {"display": None, "error": str(e)}

    @app.get("/api/jobs")
    def jobs_list():
        return manager.history()

    @app.post("/api/jobs")
    def job_start(body: JsonBody):
        try:
            job = manager.start(body.get("command", ""), body.get("values") or {})
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e)) from e
        return job.meta()

    @app.get("/api/jobs/{jid}")
    def job_get(jid: str):
        try:
            return manager.get(jid).meta()
        except KeyError:
            raise HTTPException(404, "no such job") from None

    @app.get("/api/jobs/{jid}/log", response_class=PlainTextResponse)
    def job_log(jid: str):
        try:
            return manager.log_file(jid).read_text(encoding="utf-8", errors="replace")
        except KeyError:
            raise HTTPException(404, "no log") from None

    @app.post("/api/jobs/{jid}/stdin")
    def job_stdin(jid: str, body: JsonBody):
        try:
            manager.send(jid, str(body.get("line", "")))
        except KeyError:
            raise HTTPException(404, "no such job") from None
        except (RuntimeError, OSError) as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True}

    @app.post("/api/jobs/{jid}/stop")
    def job_stop(jid: str):
        try:
            manager.stop(jid)
        except KeyError:
            raise HTTPException(404, "no such job") from None
        return {"ok": True}

    @app.websocket("/api/jobs/{jid}/stream")
    async def job_stream(ws: WebSocket, jid: str):
        await ws.accept()
        try:
            job = manager.get(jid)
        except KeyError:
            await ws.close(code=4404)
            return
        n = int(ws.query_params.get("from", 0))
        try:
            while True:
                lines, n = job.lines_since(n)
                await ws.send_text(json.dumps({"lines": lines, "next": n, "meta": job.meta()}))
                if job.state not in ("running", "stopping") and not lines:
                    break
                await asyncio.sleep(0.4)
        except (WebSocketDisconnect, RuntimeError):
            return
        await ws.close()

    # ------------------------------------------------------------ eval queue

    @app.get("/api/queue")
    def queue_get():
        return evalq.overview(store)

    @app.get("/api/queue/live")
    def queue_live():
        """The numbers so far of the jobs being played."""
        return groups.live(store)

    @app.post("/api/queue/add")
    def queue_add(body: JsonBody):
        try:
            added = store.add(str(body.get("what", "")), str(body.get("policy", "")),
                              body.get("options") or [])
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"added": [j["id"] for j in added], "uncommitted": evalq.uncommitted(store.root)}

    @app.post("/api/queue/job")
    def queue_job(body: JsonBody):
        jid, do = str(body.get("id", "")), body.get("do")
        acts = {"up": lambda: store.move(jid, -1), "down": lambda: store.move(jid, 1),
                "hold": lambda: store.edit(jid, hold=True),
                "release": lambda: store.edit(jid, hold=False),
                "remove": lambda: store.remove(jid),
                "judge": lambda: evalq.judge_again(store, jid)}
        if do not in acts:
            raise HTTPException(400, f"unknown action {do}")
        try:
            acts[do]()
        except KeyError:
            raise HTTPException(404, "no such job") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True}

    @app.post("/api/queue/game")
    def queue_game(body: JsonBody):
        """Who has the game: give (after this run), now, resume; or start the runner."""
        do, game = body.get("do"), body.get("game")
        if game not in (None, *PORTS):
            raise HTTPException(400, f"no game {game}")
        if do in ("give", "now"):
            store.give(now=do == "now", game=game)
        elif do == "resume":
            store.resume(game)
        elif do == "start":
            if not store.runner()["alive"]:
                evalq.start_runner(store.home)
        else:
            raise HTTPException(400, f"unknown action {do}")
        return {"ok": True}

    # ------------------------------------------------------------ sessions, replay

    @app.get("/api/sessions")
    def sessions():
        return {"sessions": catalog.sessions(), "schema_version": S.SCHEMA_VERSION}

    @app.get("/api/session/analysis")
    def session_analysis(path: str, refresh: bool = False):
        return analysis.analyze(session_path(path), use_cache=not refresh)

    @app.get("/api/session/replay")
    def session_replay(path: str, start: int = 0, steps: int = 3000):
        p = session_path(path)
        raw = p / "raw.jsonl.gz"
        mtime = raw.stat().st_mtime if raw.exists() else 0
        try:
            body = _replay(str(p), max(start, 0), max(min(steps, 20000), 1), mtime)
        except SystemExit as e:        # tools.replay refuses an old schema
            raise HTTPException(409, str(e)) from None
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from None
        return Response(body, media_type="application/json")

    # ------------------------------------------------------------ evals

    def answer(f, *args):
        """Runs f; what it can't do comes back as a message for the page."""
        try:
            return f(*args)
        except KeyError as e:
            raise HTTPException(404, f"not found: {e.args[0] if e.args else ''}") from e
        except (ValueError, IndexError, OSError) as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/groups")
    def groups_list():
        """Results by bot, eval and code version: the Evals page."""
        return {"groups": groups.groups(store),
                "protocols": list(store.conf["protocol"].values()),
                "analyses": {k: groups.analyses(k) for k in ("floors", "gauntlet", "rooms")}}

    @app.get("/api/group")
    def group_detail(id: str):
        return answer(groups.detail, id, store) | {"unread_mb": answer(groups.logs, [id], store)}

    @app.get("/api/group/moment")
    def group_moment(path: str, row: int):
        return answer(lambda: groups.moment(catalog.resolve(path, EVAL_ROOTS), row))

    @app.get("/api/compare")
    def compare(a: str, b: str):
        return answer(groups.compare, a, b, store) | {
            "unread_mb": answer(groups.logs, [a, b], store)}

    @app.get("/api/why")
    def why(a: str, b: str | None = None):
        return answer(groups.why, a, b, store)

    @app.get("/api/checks")
    def checks(fighter: str):
        return answer(groups.checks, fighter, store)

    @app.get("/api/rooms")
    def rooms():
        """Room suites, challenge by challenge."""
        evs = [e for e in catalog.unique_evals() if e["kind"] == "rooms"]
        return analysis.room_matrix(evs, {e["path"]: catalog.read_results(catalog.ROOT / e["path"])
                                          for e in evs})

    @app.get("/api/evals")
    def evals():
        return catalog.evals()

    @app.get("/api/eval")
    def eval_detail(path: str):
        try:
            d = catalog.resolve(path, EVAL_ROOTS)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        if not (d / "results.jsonl").exists():
            raise HTTPException(404, "no results")
        summary = d / "summary.md"
        return {**catalog.eval_entry(d), "results": catalog.read_results(d),
                "summary": summary.read_text(encoding="utf-8") if summary.exists() else ""}

    @app.post("/api/evals/compare")
    def evals_compare(body: JsonBody):
        from eval import budget, gauntlet, run_report
        from eval.aggregate import layer_note, load_run, one_suite, report
        base, vs = body.get("base") or [], body.get("vs") or []
        if not base:
            raise HTTPException(400, "pick at least one run for the first group")
        try:
            runs_a = [load_run(str(catalog.resolve(p, EVAL_ROOTS))) for p in base]
            runs_b = [load_run(str(catalog.resolve(p, EVAL_ROOTS))) for p in vs] or None
            suite = one_suite(runs_a, runs_b)
            note = layer_note(runs_a, runs_b)
        except (ValueError, OSError) as e:
            raise HTTPException(400, str(e)) from e
        cmd = "python -m eval.aggregate " + " ".join(base) + (
            " --vs " + " ".join(vs) if vs else "")
        dirs_a, dirs_b = ([catalog.resolve(p, EVAL_ROOTS) for p in g] for g in (base, vs))
        try:
            if any("gauntlet" in r for run in runs_a for r in run.results):
                text = "\n".join(gauntlet.table(gauntlet.report(dirs_a, dirs_b or None)))
                cmd = cmd.replace("eval.aggregate", "eval.gauntlet")
            elif suite is None and dirs_b:      # full runs: whose part changed
                a, b = (run_report.load_group(g).runs for g in (dirs_a, dirs_b))
                text = "\n".join(budget.table(budget.compare(a, b)))
                cmd = cmd.replace("eval.aggregate", "eval.budget")
            else:
                text = report(runs_a, runs_b)
        except SystemExit:                      # no log of these runs, or another suite version
            text = report(runs_a, runs_b)
        if note:
            text = f"{note}\n\n" + text
        if suite:
            text = f"Suite: `{suite}`\n\n" + text
        return {"report": text, "command": cmd, "suite": suite}

    # ------------------------------------------------------------ training

    @app.get("/api/runs")
    def runs():
        return catalog.runs()

    @app.get("/api/run")
    def run_detail(name: str):
        try:
            return catalog.run_detail(name)
        except (ValueError, OSError) as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/fighters")
    def fighters():
        return catalog.fighters()

    @app.get("/api/datasets")
    def datasets():
        return catalog.datasets()

    @app.get("/api/archived")
    def archived_items():
        """What tools.archive moved into _archive/ folders (the tabs' collapsed sections)."""
        return archived.archived()

    return app


@lru_cache(maxsize=6)
def _replay(path: str, start: int, steps: int, _mtime: float) -> bytes:
    from tools.replay import build
    payload = build(Path(path), start, steps)
    return json.dumps(payload, separators=(",", ":")).encode()
