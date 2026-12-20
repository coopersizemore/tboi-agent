"""FastAPI app: the JSON API and the static page (ui/static/).

Bound to 127.0.0.1 only (see ui/__main__.py): it can start processes.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from bridge import schema as S
from ui import analysis, archived, catalog
from ui.commands import BY_ID, COMMANDS, ROOT, display
from ui.jobs import JobManager

STATIC = Path(__file__).parent / "static"
JsonBody = Annotated[dict, Body()]
SESSION_ROOTS = tuple(f"data/{k}" for k in catalog.SESSION_KINDS)
EVAL_ROOTS = ("eval/results", "eval/baselines")


def create_app(jobs: JobManager | None = None) -> FastAPI:
    manager = jobs or JobManager()

    @asynccontextmanager
    async def lifespan(_app):
        yield
        manager.stop_all()

    app = FastAPI(title="Isaac Agent dashboard", lifespan=lifespan)
    app.state.jobs = manager
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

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
        return FileResponse(STATIC / "index.html")

    # ------------------------------------------------------------ commands, jobs

    @app.get("/api/commands")
    def commands():
        return {"commands": [c.to_json() for c in COMMANDS], "options": catalog.options(),
                "schema_version": S.SCHEMA_VERSION}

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
        from eval.aggregate import load_run, one_suite, report
        base, vs = body.get("base") or [], body.get("vs") or []
        if not base:
            raise HTTPException(400, "pick at least one run for the first group")
        try:
            runs_a = [load_run(str(catalog.resolve(p, EVAL_ROOTS))) for p in base]
            runs_b = [load_run(str(catalog.resolve(p, EVAL_ROOTS))) for p in vs] or None
            suite = one_suite(runs_a + (runs_b or []))
        except (ValueError, OSError) as e:
            raise HTTPException(400, str(e)) from e
        cmd = "python -m eval.aggregate " + " ".join(base) + (
            " --vs " + " ".join(vs) if vs else "")
        text = report(runs_a, runs_b)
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

    # ------------------------------------------------------------ insights

    @app.get("/api/insights")
    def insights():
        dirs = catalog.session_dirs()
        done, missing = [], []
        for d in dirs:
            a = analysis.cached(d)
            if a is None:
                missing.append(catalog.rel(d))
            else:
                a["_path"] = catalog.rel(d)
                done.append(a)
        evs = catalog.unique_evals()
        results = {e["path"]: catalog.read_results(ROOT / e["path"])
                   for e in evs if e["kind"] == "rooms"}
        return {
            "analyzed": len(done), "missing": missing,
            "actions": analysis.action_distribution(done),
            "hits_by_mode": analysis.hits_by_mode(done),
            "rooms": analysis.room_matrix(evs, results),
            "evals": evs,
            "perf": [{"path": a["_path"], "fps": a["summary"]["fps"],
                      "fps_min": a["summary"]["fps_min"], "minutes": a["summary"]["minutes"]}
                     for a in done if a["summary"].get("fps")],
        }

    return app


@lru_cache(maxsize=6)
def _replay(path: str, start: int, steps: int, _mtime: float) -> bytes:
    from tools.replay import build
    payload = build(Path(path), start, steps)
    return json.dumps(payload, separators=(",", ":")).encode()
