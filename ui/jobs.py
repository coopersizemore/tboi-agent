"""Running commands as background jobs: live output, stdin, stop, history.

A job is one subprocess started from the registry (ui/commands.py). Its output
is kept in memory for the live view and written to data/ui/jobs/<id>.log, with
the job's metadata in <id>.json, so finished jobs stay browsable after the
dashboard restarts.

Game commands (bridge, agent, evals) all listen on the bridge port, so only one
runs at a time. Their once-a-second stats line ("updates/s ...") is kept as the
job's status instead of flooding the log, and the connection lines ("mod
connected", "STALLED", ...) set a game-state badge.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from eval import evalq
from ui import catalog
from ui.commands import BY_ID, ROOT, WSL_DISTRO, build_argv, display

JOBS_DIR = ROOT / "data" / "ui" / "jobs"
MAX_LINES = 20000           # in-memory lines per job (the log file has everything)
STATUS_EVERY = 30.0         # also keep one stats line in the log this often (seconds)


@dataclass
class Job:
    id: str
    command: str
    title: str
    display: str
    argv: list[str]
    values: dict
    game: bool
    stdin: bool
    started: float
    ended: float | None = None
    returncode: int | None = None
    state: str = "running"          # running | stopping | done | failed | stopped
    game_state: str = ""            # waiting | connected | stalled | disconnected
    status_line: str = ""
    lines: list[str] = field(default_factory=list)
    dropped: int = 0                # lines dropped from the front of `lines`
    outputs: list[dict] = field(default_factory=list)
    proc: subprocess.Popen | None = None
    _before: dict | None = None
    _last_status_logged: float = 0.0
    _log: object = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def meta(self) -> dict:
        return {k: getattr(self, k) for k in (
            "id", "command", "title", "display", "values", "game", "stdin", "started",
            "ended", "returncode", "state", "game_state", "status_line", "outputs")} | {
            "line_count": self.dropped + len(self.lines)}

    def lines_since(self, n: int) -> tuple[list[str], int]:
        """Lines with absolute index >= n, and the next index."""
        with self._lock:
            start = max(n - self.dropped, 0)
            return self.lines[start:], self.dropped + len(self.lines)

    def _add(self, line: str) -> None:
        with self._lock:
            self.lines.append(line)
            if len(self.lines) > MAX_LINES:
                cut = len(self.lines) - MAX_LINES
                del self.lines[:cut]
                self.dropped += cut
        if self._log is not None:
            self._log.write(line + "\n")
            self._log.flush()


def _game_state(line: str) -> str | None:
    if line.startswith("listening on"):
        return "waiting"
    if line.startswith("mod connected") or line.startswith("resumed after"):
        return "connected"
    if line.startswith("STALLED"):
        return "stalled"
    if line.startswith("mod disconnected"):
        return "disconnected"
    return None


class JobManager:
    def __init__(self, jobs_dir: Path = JOBS_DIR, queue: evalq.Store | None = None):
        self.dir = jobs_dir
        self.queue = queue             # the eval queue, which may have the game
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ start

    def start(self, command_id: str, values: dict) -> Job:
        cmd = BY_ID.get(command_id)
        if cmd is None:
            raise ValueError(f"unknown command {command_id}")
        if cmd.game and not (cmd.id == "catalog" and values.get("show")):
            game = str(values.get("game") or 1)
            busy = [j for j in self.jobs.values() if j.game and j.state in ("running", "stopping")
                    and str(j.values.get("game") or 1) == game]
            if busy:
                raise RuntimeError(f"'{busy[0].title}' is already using the game "
                                   f"(job {busy[0].id}); stop it first")
            q = self.queue.runner(int(game)) if self.queue and game in ("1", "2") else {}
            if q.get("state") == "playing" and q["alive"]:
                raise RuntimeError("the eval queue is using the game: ask for it back on the "
                                   "Queue page first")
        argv = build_argv(cmd, values)
        shown = display(cmd, values)
        with self._lock:
            jid = time.strftime("%Y%m%d-%H%M%S") + f"-{cmd.id}"
            while jid in self.jobs:
                jid += "x"
        job = Job(jid, cmd.id, cmd.title, shown, argv, values, cmd.game, cmd.stdin,
                  time.time(), game_state="waiting" if cmd.game else "")
        job._before = catalog.snapshot()
        self.dir.mkdir(parents=True, exist_ok=True)
        job._log = open(self.dir / f"{jid}.log", "w", encoding="utf-8")
        job._add(f"$ {shown}")
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        try:
            job.proc = subprocess.Popen(
                argv, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                bufsize=1, creationflags=flags)
        except OSError as e:
            job._add(f"failed to start: {e}")
            self._finish(job, -1)
            self.jobs[jid] = job
            return job
        self.jobs[jid] = job
        self._save(job)
        threading.Thread(target=self._pump, args=(job,), daemon=True).start()
        return job

    def _pump(self, job: Job) -> None:
        assert job.proc is not None and job.proc.stdout is not None
        for raw in job.proc.stdout:
            for line in raw.rstrip("\n").split("\r"):
                if not line.strip():
                    continue
                if line.startswith("updates/s"):
                    job.status_line = line
                    now = time.time()
                    if now - job._last_status_logged < STATUS_EVERY:
                        continue
                    job._last_status_logged = now
                gs = _game_state(line)
                if gs:
                    job.game_state = gs
                job._add(line)
        self._finish(job, job.proc.wait())

    def _finish(self, job: Job, code: int) -> None:
        job.returncode = code
        job.ended = time.time()
        if job.state == "stopping":
            job.state = "stopped"
        else:
            job.state = "done" if code == 0 else "failed"
        if job.game:
            job.game_state = ""
        try:
            job.outputs = catalog.new_outputs(job._before or {}, catalog.snapshot())
        except OSError:
            job.outputs = []
        job._add(f"[exit {code}]")
        if job._log is not None:
            job._log.close()
            job._log = None
        self._save(job)

    def _save(self, job: Job) -> None:
        (self.dir / f"{job.id}.json").write_text(json.dumps(job.meta(), indent=1),
                                                 encoding="utf-8")

    # ------------------------------------------------------------------ control

    def send(self, jid: str, line: str) -> None:
        job = self.get(jid)
        if job.proc is None or job.proc.poll() is not None or job.proc.stdin is None:
            raise RuntimeError("job is not running")
        job._add(f"> {line}")
        job.proc.stdin.write(line + "\n")
        job.proc.stdin.flush()

    def stop(self, jid: str) -> None:
        """`quit` on stdin for terminal-driven commands (so the session log is
        closed cleanly), then terminate. WSL jobs also get a pkill, since killing
        wsl.exe doesn't always stop the Linux process."""
        job = self.get(jid)
        if job.proc is None or job.proc.poll() is not None:
            return
        job.state = "stopping"
        threading.Thread(target=self._stop, args=(job,), daemon=True).start()

    def _stop(self, job: Job) -> None:
        p = job.proc
        assert p is not None
        if job.stdin:
            try:
                p.stdin.write("quit\n")
                p.stdin.flush()
                p.wait(timeout=8)
                return
            except (OSError, subprocess.TimeoutExpired, ValueError):
                pass
        cmd = BY_ID.get(job.command)
        if cmd is not None and cmd.side == "wsl" and cmd.module:
            name = job.values.get("name") or ""
            pattern = f"-m {cmd.module}" + (f" .*--name {name}" if name else "")
            subprocess.run(["wsl", "-d", WSL_DISTRO, "--", "pkill", "-f", pattern],
                           capture_output=True, timeout=15)
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()

    def stop_all(self) -> None:
        for j in list(self.jobs.values()):
            if j.state == "running":
                self.stop(j.id)

    # ------------------------------------------------------------------ queries

    def get(self, jid: str) -> Job:
        if jid not in self.jobs:
            raise KeyError(jid)
        return self.jobs[jid]

    def history(self, limit: int = 60) -> list[dict]:
        """Live jobs plus finished ones from earlier dashboard runs, newest first."""
        out = {j.id: j.meta() for j in self.jobs.values()}
        if self.dir.exists():
            for f in sorted(self.dir.glob("*.json"), reverse=True)[:limit]:
                if f.stem in out:
                    continue
                try:
                    m = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if m.get("state") in ("running", "stopping"):
                    m["state"] = "lost"      # the dashboard exited while it ran
                out[f.stem] = m
        return sorted(out.values(), key=lambda m: m["started"], reverse=True)[:limit]

    def log_file(self, jid: str) -> Path:
        path = self.dir / f"{Path(jid).name}.log"
        if not path.exists():
            raise KeyError(jid)
        return path
